"""Retrain the chosen model on all history and forecast 60 days ahead.

Run after evaluate: python -m scripts.forecast
"""

import hashlib
import json
import logging

import numpy as np

from src.forecasting import evaluation as ev
from src.forecasting import intervals, models
from src.forecasting.features import POINT_FEATURES, training_rows
from src.forecasting.settings import BACKTEST_DIR, load_builder, load_settings

logger = logging.getLogger("forecast")
FINAL_DIR = BACKTEST_DIR.parent / "final"


def train_and_forecast(builder, settings: dict, name: str, cutoff: int) -> np.ndarray:
    if name in ("moving_average", "exponential_smoothing"):
        return models.finalize(getattr(models, name)(builder, cutoff), builder, cutoff)
    if name == "ensemble":
        parts = [train_and_forecast(builder, settings, part, cutoff) for part in ev.ENSEMBLE]
        return np.mean(parts, axis=0)
    if name == "lstm":
        from src.forecasting.lstm import fit_lstm, predict_lstm

        network = fit_lstm(builder, cutoff, settings["seed"])
        return models.finalize(predict_lstm(network, builder, cutoff), builder, cutoff)
    x, y = training_rows(builder, cutoff, settings["training_rows"], settings["seed"])
    if name == "lightgbm":
        model = models.fit_lightgbm(x, y, settings["lightgbm"], settings["rounds"], POINT_FEATURES)
    else:
        model = models.fit_xgboost(x, y, settings["lightgbm"], settings["rounds"])
    model.save_model(str(FINAL_DIR / f"{name}.{'txt' if name == 'lightgbm' else 'json'}"))
    logger.info("Trained %s", name)
    return models.finalize(models.predict_trees(model, builder, cutoff), builder, cutoff)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    settings = load_settings()
    evaluation = json.loads((BACKTEST_DIR.parent / "evaluation.json").read_text(encoding="utf-8"))
    builder = load_builder(settings)
    cutoff, winner = builder.panel.last_day, evaluation["winner"]
    FINAL_DIR.mkdir(parents=True, exist_ok=True)

    point = train_and_forecast(builder, settings, winner, cutoff)
    fitted = intervals.fit_quantiles(
        builder,
        cutoff,
        settings["quantile_rows"],
        settings["quantiles"],
        settings["lightgbm"],
        settings["seed"],
    )
    raw = intervals.predict_quantiles(fitted, builder, cutoff)

    # All folds are now in the past, so the test fold may help calibrate future intervals.
    offsets = [*settings["validation_offsets"], settings["test_offset"]]
    calibrated = {}
    _, codes = ev.product_index(builder)
    recent = builder.panel.sales[:, -91:].mean(axis=1)
    for key, all_stores in (("item_store", False), ("product", True)):
        folds = [
            ev.calibration_fold(builder, o, BACKTEST_DIR / f"offset_{o}", all_stores)
            for o in offsets
        ]
        learned = intervals.calibrate(folds, settings["quantiles"])
        if all_stores:
            group = ev.product_volume_group(ev.sum_over_stores(recent, codes))
            values = ev.sum_over_stores(raw, codes)
        else:
            group, values = intervals.volume_group(builder, cutoff), raw
        calibrated[key] = intervals.apply_calibration(values, group, learned)
    errors = [
        ev.aggregate_errors(builder, cutoff - o, ev.load_fold(BACKTEST_DIR / f"offset_{o}")[winner])
        for o in offsets
    ]
    bands = ev.fit_daily_bands(errors)
    np.savez(FINAL_DIR / "forecast.npz", point=point, **calibrated)
    np.savez(FINAL_DIR / "daily_bands.npz", **bands)
    digest = hashlib.sha256(point.tobytes()).hexdigest()[:8]
    trained_through = str(builder.panel.calendar["date"].iloc[cutoff].date())
    metadata = {
        "model": winner,
        "version": f"{winner}-{trained_through}-{digest}",
        "trainedThrough": trained_through,
        "forecastThrough": str(builder.panel.calendar["date"].iloc[cutoff + 60].date()),
    }
    (FINAL_DIR / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    past = builder.panel.sales[:, -60:].sum()
    print(json.dumps(metadata, indent=2))
    print(f"next 60 days {point.sum():,.0f} units, last 60 days {past:,.0f}")


if __name__ == "__main__":
    main()
