"""Compare backtested models, choose one on validation folds and test its intervals."""

import json
from pathlib import Path

import numpy as np

from src.forecasting import intervals
from src.forecasting.features import WINDOWS_AHEAD, FeatureBuilder
from src.forecasting.metrics import accuracy, series_scales
from src.forecasting.panel import HORIZON

ALL_SERIES_MODELS = ["moving_average", "exponential_smoothing", "lightgbm", "xgboost", "lstm"]
PANEL_MODELS = ["arima", "sarima"]
ENSEMBLE = ["lightgbm", "xgboost", "lstm"]  # simple average, so no weights to overfit
ALL = "ALL"


def load_fold(folder: Path) -> dict[str, np.ndarray]:
    fold = {name: np.load(folder / f"{name}.npy") for name in ALL_SERIES_MODELS}
    fold["ensemble"] = np.mean([fold[name] for name in ENSEMBLE], axis=0)
    return fold


def load_timing(folder: Path) -> dict[str, dict[str, float]]:
    names = ALL_SERIES_MODELS + PANEL_MODELS
    timing = {n: json.loads((folder / f"{n}.json").read_text(encoding="utf-8")) for n in names}
    timing["ensemble"] = {
        key: round(sum(timing[n][key] for n in ENSEMBLE), 1) for key in timing["lightgbm"]
    }
    return timing


def score_fold(
    builder: FeatureBuilder,
    cutoff: int,
    fold: dict[str, np.ndarray],
    rows: np.ndarray,
    horizons: list[int],
) -> dict[str, dict[int, dict]]:
    """Accuracy per model for the first 7, 14, 30 and 60 days. `rows` selects the series."""
    history = builder.panel.sales[rows, cutoff - 363 : cutoff + 1]
    scales = series_scales(history, builder.launch[rows] - (cutoff - 363))
    actual = builder.panel.sales[rows, cutoff + 1 : cutoff + 1 + HORIZON]
    return {
        name: {h: accuracy(actual[:, :h], forecast[:, :h], scales) for h in horizons}
        for name, forecast in fold.items()
    }


def average(folds: list[dict]) -> dict:
    """Average every metric over folds, keeping the model and horizon structure."""
    first = folds[0]
    if isinstance(first, dict):
        return {key: average([fold[key] for fold in folds]) for key in first}
    known = [value for value in folds if value is not None]
    return float(np.mean(known)) if known else None


def choose_model(validation: dict[str, dict[int, dict]]) -> str:
    """Lowest validation RMSSE over 60 days.

    RMSSE rewards correct average demand. On sparse sales, MAE and WAPE favour forecasts
    that are too low, which would leave shelves empty.
    """
    return min(validation, key=lambda name: validation[name][HORIZON]["rmsse"])


def aggregate_groups(builder: FeatureBuilder) -> list[tuple[str, str, str, np.ndarray]]:
    """Every (level, store, category, members) combination, from the total downwards."""
    stores = builder.panel.series["store_id"].to_numpy()
    categories = builder.panel.series["cat_id"].to_numpy()
    groups = []
    for store in [ALL, *np.unique(stores)]:
        for category in [ALL, *np.unique(categories)]:
            members = np.ones(len(stores), dtype=bool)
            if store != ALL:
                members &= stores == store
            if category != ALL:
                members &= categories == category
            level = {(True, True): "total", (False, True): "store", (True, False): "category"}
            name = level.get((store == ALL, category == ALL), "store_category")
            groups.append((name, store, category, members))
    return groups


def aggregate_errors(
    builder: FeatureBuilder, cutoff: int, forecast: np.ndarray
) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Daily (actual, forecast) sums per level. Item forecasts are added up, so levels agree."""
    actual = builder.panel.sales[:, cutoff + 1 : cutoff + 1 + HORIZON]
    result: dict[str, list] = {}
    for level, _, _, members in aggregate_groups(builder):
        pair = (actual[members].sum(axis=0), forecast[members].sum(axis=0))
        result.setdefault(level, []).append(pair)
    return {k: tuple(np.stack(side) for side in zip(*v, strict=True)) for k, v in result.items()}


HORIZON_BUCKETS = [slice(0, 7), slice(7, 14), slice(14, 30), slice(30, 60)]


def fit_daily_bands(
    errors: list[dict[str, tuple[np.ndarray, np.ndarray]]],
) -> dict[str, np.ndarray]:
    """90% bands for daily store and category totals, as multiples of the forecast.

    Taken from actual / forecast ratios in past folds, per level and distance ahead.
    """
    bands = {}
    for level in errors[0]:
        rows = []
        for bucket in HORIZON_BUCKETS:
            ratios = []
            for fold in errors:
                actual, forecast = (side[:, bucket] for side in fold[level])
                open_days = forecast > 0
                ratios.append(actual[open_days] / forecast[open_days])
            rows.append(np.quantile(np.concatenate(ratios), [0.05, 0.95]))
        bands[level] = np.array(rows)
    return bands


def expand_bands(band: np.ndarray, forecast: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    factors = np.empty((HORIZON, 2))
    for bucket, row in zip(HORIZON_BUCKETS, band, strict=True):
        factors[bucket] = row
    return forecast * factors[:, 0], forecast * factors[:, 1]


def daily_band_coverage(bands: dict, errors: dict) -> dict[str, float]:
    result = {}
    for level, (actual, forecast) in errors.items():
        lower, upper = expand_bands(bands[level], forecast)
        open_days = forecast > 0
        result[level] = float(((actual >= lower) & (actual <= upper))[open_days].mean())
    return result


def product_index(builder: FeatureBuilder) -> tuple[np.ndarray, np.ndarray]:
    """Unique products and, for every item-store series, the position of its product."""
    return np.unique(builder.panel.series["item_id"].to_numpy(dtype=str), return_inverse=True)


def sum_over_stores(values: np.ndarray, codes: np.ndarray) -> np.ndarray:
    total = np.zeros((codes.max() + 1, *values.shape[1:]), dtype="float64")
    np.add.at(total, codes, values)
    return total


def calibration_fold(builder: FeatureBuilder, offset: int, folder: Path, all_stores: bool):
    cutoff = builder.panel.last_day - offset
    raw = np.load(folder / "quantiles.npy")
    actual = intervals.window_totals(builder.panel.sales, cutoff)
    if all_stores:
        _, codes = product_index(builder)
        raw, actual = sum_over_stores(raw, codes), sum_over_stores(actual, codes)
        recent = builder.panel.sales[:, cutoff - 90 : cutoff + 1].mean(axis=1)
        return raw, actual, product_volume_group(sum_over_stores(recent, codes))
    keep = builder.launched(cutoff)
    return raw[keep], actual[keep], intervals.volume_group(builder, cutoff)[keep]


def product_volume_group(daily: np.ndarray) -> np.ndarray:
    return np.digitize(daily, np.array(intervals.VOLUME_EDGES) * 10)


def interval_report(
    calibration: list, test: tuple, quantiles: list[float], baseline: np.ndarray
) -> list[dict]:
    """Coverage on the untouched test fold, before and after calibration."""
    raw, actual, group = test
    offsets = intervals.calibrate(calibration, quantiles)
    before = intervals.coverage(raw, actual)
    adjusted = intervals.apply_calibration(raw, group, offsets)
    after = intervals.coverage(adjusted, actual)
    loss = intervals.pinball_loss(adjusted, actual, quantiles)
    baseline_loss = intervals.pinball_loss(baseline, actual, quantiles)
    # Averages can hide a poor range for the few fastest sellers, so report each group.
    by_volume = [
        intervals.coverage(adjusted[group == g], actual[group == g])["inside"]
        for g in range(len(intervals.VOLUME_EDGES) + 1)
    ]
    return [
        {
            "start": start,
            "end": end,
            "uncalibrated": float(before["inside"][w]),
            "coverage": float(after["inside"][w]),
            "below": dict(zip(map(str, quantiles), after["below"][w].tolist(), strict=True)),
            "pinball": float(loss[w].mean()),
            "baselinePinball": float(baseline_loss[w].mean()),
            "averageWidth": float(after["width"][w]),
            "byVolume": [float(inside[w]) for inside in by_volume],
        }
        for w, (start, end) in enumerate(WINDOWS_AHEAD)
    ]
