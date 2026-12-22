"""Train on data up to a past cutoff and store forecasts for the 60 days after it.

Run every fold: python -m scripts.backtest
Run one fold:   python -m scripts.backtest --offset 60
"""

import argparse
import json
import logging
import time
from concurrent.futures import ProcessPoolExecutor
from functools import partial

import numpy as np

from src.forecasting import models
from src.forecasting.features import POINT_FEATURES, training_rows
from src.forecasting.intervals import fit_quantiles, predict_quantiles
from src.forecasting.settings import BACKTEST_DIR, load_builder, load_settings

logger = logging.getLogger("backtest")
SIMULATION_DAYS = 180


def panel_rows(builder, settings: dict) -> np.ndarray:
    """A fixed random sample of long-running series, equally split over sales volume."""
    first = builder.panel.last_day - max(settings["validation_offsets"])
    rows = np.flatnonzero(builder.launch <= first - 364)
    volume = builder.panel.sales[rows, first - 363 : first + 1].mean(axis=1)
    groups = np.array_split(rows[np.argsort(volume, kind="stable")], 4)
    rng = np.random.default_rng(settings["seed"])
    return np.sort(
        np.concatenate(
            [rng.choice(g, settings["panel_series"] // 4, replace=False) for g in groups]
        )
    )


def save(folder, name: str, forecast: np.ndarray, train: float, predict: float) -> None:
    np.save(folder / f"{name}.npy", forecast)
    timing = {"train_seconds": round(train, 1), "predict_seconds": round(predict, 1)}
    (folder / f"{name}.json").write_text(json.dumps(timing), encoding="utf-8")
    logger.info("%s %s: trained %.0fs, predicted %.0fs", folder.name, name, train, predict)


def run_fold(builder, settings: dict, offset: int, quantiles_only: bool = False) -> None:
    cutoff = builder.panel.last_day - offset
    folder = BACKTEST_DIR / f"offset_{offset}"
    folder.mkdir(parents=True, exist_ok=True)
    params, seed = settings["lightgbm"], settings["seed"]
    comparing = offset != settings["tuning_offset"]

    start = time.perf_counter()
    quantile_models = fit_quantiles(
        builder, cutoff, settings["quantile_rows"], settings["quantiles"], params, seed
    )
    trained = time.perf_counter()
    raw = predict_quantiles(quantile_models, builder, cutoff)
    save(folder, "quantiles", raw, trained - start, time.perf_counter() - trained)
    if quantiles_only and offset == SIMULATION_DAYS:
        refresh_simulation_ranges(builder, quantile_models, cutoff)
    if quantiles_only or not comparing:
        return

    for name in ("moving_average", "exponential_smoothing"):
        start = time.perf_counter()
        forecast = models.finalize(getattr(models, name)(builder, cutoff), builder, cutoff)
        save(folder, name, forecast, 0, time.perf_counter() - start)

    x, y = training_rows(builder, cutoff, settings["training_rows"], seed)
    fits = {
        "lightgbm": partial(models.fit_lightgbm, names=POINT_FEATURES),
        "xgboost": models.fit_xgboost,
    }
    for name, fit in fits.items():
        start = time.perf_counter()
        model = fit(x, y, params, settings["rounds"])
        trained = time.perf_counter()
        forecast = models.finalize(models.predict_trees(model, builder, cutoff), builder, cutoff)
        save(folder, name, forecast, trained - start, time.perf_counter() - trained)
        if name == "lightgbm" and offset == SIMULATION_DAYS:
            simulation_forecasts(builder, model, quantile_models, cutoff)
    del x, y

    from src.forecasting.lstm import fit_lstm, predict_lstm

    start = time.perf_counter()
    network = fit_lstm(builder, cutoff, seed)
    trained = time.perf_counter()
    forecast = models.finalize(predict_lstm(network, builder, cutoff), builder, cutoff)
    save(folder, "lstm", forecast, trained - start, time.perf_counter() - trained)


def simulation_forecasts(builder, model, quantile_models, cutoff: int) -> None:
    """Weekly refreshed forecasts from models that never saw the simulated period."""
    start = time.perf_counter()
    points, ranges = [], []
    for origin in range(cutoff, builder.panel.last_day, 7):
        daily = models.finalize(models.predict_trees(model, builder, origin), builder, origin)
        points.append(np.cumsum(daily, axis=1)[:, [6, 13, 29, 59]])
        ranges.append(predict_quantiles(quantile_models, builder, origin)[:, :4, [0, 1, -1]])
    np.savez(
        BACKTEST_DIR / "simulation_forecasts.npz",
        point=np.stack(points),
        quantiles=np.stack(ranges),
    )
    logger.info("Simulation forecasts: %d weeks in %.0fs", len(points), time.perf_counter() - start)


def refresh_simulation_ranges(builder, quantile_models, cutoff: int) -> None:
    """Replace only the ranges after a quantile change; the point forecasts still hold."""
    path = BACKTEST_DIR / "simulation_forecasts.npz"
    points = np.load(path)["point"]
    ranges = [
        predict_quantiles(quantile_models, builder, origin)[:, :4, [0, 1, -1]]
        for origin in range(cutoff, builder.panel.last_day, 7)
    ]
    np.savez(path, point=points, quantiles=np.stack(ranges))


def run_panel(builder, settings: dict) -> None:
    """ARIMA and SARIMA need one fit per series, so they run on the sample panel only."""
    rows = panel_rows(builder, settings)
    np.save(BACKTEST_DIR / "panel_rows.npy", rows)
    with ProcessPoolExecutor(max_workers=6) as pool:
        for offset in [*settings["validation_offsets"], settings["test_offset"]]:
            cutoff = builder.panel.last_day - offset
            history = builder.panel.sales[rows, cutoff - 363 : cutoff + 1]
            for name, seasonal in (("arima", False), ("sarima", True)):
                start = time.perf_counter()
                fitted = pool.map(partial(models.arima, seasonal=seasonal), history, chunksize=5)
                forecast = np.maximum(np.stack(list(fitted)), 0).astype("float32")
                forecast[:, builder.closed[cutoff + 1 : cutoff + 61]] = 0
                # Fitting and predicting happen together, one series at a time.
                folder = BACKTEST_DIR / f"offset_{offset}"
                save(folder, name, forecast, time.perf_counter() - start, 0)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    settings = load_settings()
    every = [settings["tuning_offset"], *settings["validation_offsets"], settings["test_offset"]]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offset", type=int, choices=every)
    parser.add_argument("--panel-only", action="store_true")
    parser.add_argument("--quantiles-only", action="store_true")
    options = parser.parse_args()

    builder = load_builder(settings)
    if not options.panel_only:
        for offset in [options.offset] if options.offset else every:
            run_fold(builder, settings, offset, options.quantiles_only)
    if not options.offset and not options.quantiles_only:
        run_panel(builder, settings)


if __name__ == "__main__":
    main()
