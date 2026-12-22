"""Forecast accuracy measures that stay valid for sparse, zero-heavy demand."""

import numpy as np


def series_scales(history: np.ndarray, launch: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per-series error of naive forecasts on past data: the MASE and RMSSE denominators.

    Days before launch are ignored. A series with no variation gets NaN and is left out
    of the scaled averages instead of causing a division by zero.
    """
    days = np.arange(history.shape[1])
    weekly = np.abs(history[:, 7:] - history[:, :-7])
    daily = (history[:, 1:] - history[:, :-1]) ** 2
    weekly_scale = _masked_mean(weekly, days[:-7] >= launch[:, None])
    daily_scale = _masked_mean(daily, days[:-1] >= launch[:, None])
    return weekly_scale, daily_scale


def _masked_mean(values: np.ndarray, mask: np.ndarray) -> np.ndarray:
    count = mask.sum(axis=1)
    total = np.where(mask, values, 0).sum(axis=1)
    mean = np.divide(total, count, out=np.full(len(values), np.nan), where=count > 0)
    return np.where(mean > 0, mean, np.nan)


def ratio(numerator: float, denominator: float) -> float | None:
    return float(numerator / denominator) if denominator > 0 else None


def accuracy(
    actual: np.ndarray, forecast: np.ndarray, scales: tuple[np.ndarray, np.ndarray]
) -> dict[str, float | None]:
    if not np.isfinite(forecast).all():
        raise ValueError("forecast contains missing or infinite values")
    error = forecast.astype("float64") - actual
    absolute, squared = np.abs(error), error**2
    weekly_scale, daily_scale = scales
    mase = absolute.mean(axis=1) / weekly_scale
    rmsse = np.sqrt(squared.mean(axis=1) / daily_scale)
    return {
        "mae": float(absolute.mean()),
        "rmse": float(np.sqrt(squared.mean())),
        "wape": ratio(absolute.sum(), actual.sum()),
        "mase": float(np.nanmean(mase)) if np.isfinite(mase).any() else None,
        "rmsse": float(np.nanmean(rmsse)) if np.isfinite(rmsse).any() else None,
        "bias": ratio(error.sum(), actual.sum()),
    }
