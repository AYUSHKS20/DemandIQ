"""Prediction intervals for total demand over a window, calibrated on past forecasts.

LightGBM quantile models give raw 5%, 50%, 80%, 90% and 95% estimates. Conformal calibration then
shifts each bound by the error seen on earlier folds, so the stated coverage is checked
against real outcomes. An interval describes likely demand. It is not a guaranteed bound.
"""

import numpy as np
from scipy.stats import norm

from src.forecasting.features import (
    QUANTILE_FEATURES,
    WINDOWS_AHEAD,
    FeatureBuilder,
    training_rows,
)
from src.forecasting.models import THREADS, fit_lightgbm

VOLUME_EDGES = (0.3, 1.0, 3.0)  # average units per day separating slow and fast sellers
WINDOW_DAYS = np.array([end - start + 1 for start, end in WINDOWS_AHEAD])


def _own_level(features: np.ndarray) -> np.ndarray:
    """A product's usual daily sales. Training on demand relative to it lets a few fast
    sellers and thousands of slow ones share one model without the slow ones dominating."""
    return features[:, QUANTILE_FEATURES.index("mean_91")] + 0.1


def fit_quantiles(
    builder: FeatureBuilder,
    cutoff: int,
    n_rows: int,
    quantiles: list[float],
    params: dict,
    seed: int,
) -> list:
    x, y = training_rows(builder, cutoff, n_rows, seed, kind="quantile")
    y = y / _own_level(x)
    keep = ("num_leaves", "learning_rate", "min_data_in_leaf", "feature_fraction", "lambda_l2")
    shared = {name: params[name] for name in keep}
    return [
        fit_lightgbm(x, y, {**shared, "objective": "quantile", "alpha": q}, 150, QUANTILE_FEATURES)
        for q in quantiles
    ]


def predict_quantiles(fitted: list, builder: FeatureBuilder, cutoff: int) -> np.ndarray:
    """Return total demand, series x window x quantile, never crossing or negative."""
    base = builder.origin_features(cutoff)
    result = np.empty((len(base), len(WINDOWS_AHEAD), len(fitted)), dtype="float32")
    for w, (start, end) in enumerate(WINDOWS_AHEAD):
        x = np.hstack([base, builder.window_features(cutoff, start, end)])
        for q, model in enumerate(fitted):
            rate = model.predict(x, num_threads=THREADS) * _own_level(x)
            result[:, w, q] = rate * (end - start + 1)
    result = np.sort(np.maximum(result, 0), axis=2)
    result[~builder.launched(cutoff)] = 0
    return result


def window_totals(sales: np.ndarray, cutoff: int) -> np.ndarray:
    return np.column_stack(
        [sales[:, cutoff + a : cutoff + b + 1].sum(axis=1) for a, b in WINDOWS_AHEAD]
    )


def volume_group(builder: FeatureBuilder, cutoff: int) -> np.ndarray:
    recent = builder.panel.sales[:, cutoff - 90 : cutoff + 1].mean(axis=1)
    return np.digitize(recent, VOLUME_EDGES)


MEDIAN = 1  # position of the 50% estimate; lower levels come before it, upper ones after


def _spread(raw: np.ndarray) -> np.ndarray:
    return np.sqrt(raw[..., MEDIAN] + 1)


def calibrate(folds: list[tuple[np.ndarray, np.ndarray, np.ndarray]], quantiles: list[float]):
    """Learn offsets per volume group, window and level from (raw, actual, group) folds.

    Errors are divided by the square root of expected demand, because count data varies
    more in absolute terms when volumes are larger. The median is left as predicted.
    """
    offsets = np.zeros((len(VOLUME_EDGES) + 1, len(WINDOWS_AHEAD), len(quantiles)))
    for group in range(offsets.shape[0]):
        for column, level in enumerate(quantiles):
            if column == MEDIAN:
                continue
            errors = np.concatenate(
                [((y - raw[..., column]) / _spread(raw))[g == group] for raw, y, g in folds]
            )
            n = len(errors)
            if n < 100:
                raise ValueError(f"only {n} forecasts available to calibrate volume group {group}")
            upper = column > MEDIAN
            rank = np.ceil((n + 1) * level) / n if upper else np.floor((n + 1) * level) / n
            offsets[group, :, column] = np.quantile(
                errors, np.clip(rank, 0, 1), axis=0, method="higher" if upper else "lower"
            )
    return offsets


def apply_calibration(raw: np.ndarray, group: np.ndarray, offsets: np.ndarray) -> np.ndarray:
    result = np.maximum(raw + offsets[group] * _spread(raw)[..., None], 0)
    median = result[..., MEDIAN : MEDIAN + 1]
    result[..., :MEDIAN] = np.minimum(result[..., :MEDIAN], median)
    # Each upper level is at least the one before it.
    result[..., MEDIAN:] = np.maximum.accumulate(result[..., MEDIAN:], axis=-1)
    return result


def coverage(intervals: np.ndarray, actual: np.ndarray) -> dict[str, np.ndarray]:
    lower, upper = intervals[..., 0], intervals[..., -1]
    return {
        "inside": ((actual >= lower) & (actual <= upper)).mean(axis=0),
        "below": (actual[..., None] <= intervals).mean(axis=0),
        "width": (upper - lower).mean(axis=0),
    }


def pinball_loss(estimate: np.ndarray, actual: np.ndarray, quantiles: list[float]) -> np.ndarray:
    """Standard quantile score, window x level. Lower is better."""
    gap = actual[..., None] - estimate
    levels = np.array(quantiles)
    return np.maximum(levels * gap, (levels - 1) * gap).mean(axis=0)


def historical_quantiles(past: np.ndarray, quantiles: list[float]) -> np.ndarray:
    """Baseline: normal range around the last 91 days' average, ignoring the forecast."""
    mean, std = past.mean(axis=1)[:, None, None], past.std(axis=1)[:, None, None]
    days = WINDOW_DAYS[None, :, None]
    return np.maximum(mean * days + norm.ppf(quantiles) * std * np.sqrt(days), 0)
