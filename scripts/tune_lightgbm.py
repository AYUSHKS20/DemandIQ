"""Tune LightGBM on the tuning fold only. Run: python -m scripts.tune_lightgbm"""

import json
import logging

import numpy as np
import optuna

from src.forecasting.features import POINT_FEATURES, training_rows
from src.forecasting.metrics import series_scales
from src.forecasting.models import THREADS, fit_lightgbm
from src.forecasting.settings import TUNED, load_builder, load_settings

HORIZONS = (3, 7, 12, 20, 28, 37, 46, 60)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    settings = load_settings()
    builder = load_builder(settings)
    cutoff = builder.panel.last_day - settings["tuning_offset"]
    x, y = training_rows(builder, cutoff, 300_000, settings["seed"])

    rows = np.flatnonzero(builder.launched(cutoff))
    rows = np.random.default_rng(1).choice(rows, 8000, replace=False)
    base = builder.origin_features(cutoff)[rows]
    checks = [np.hstack([base, builder.target_features(cutoff, h)[rows]]) for h in HORIZONS]
    actual = np.column_stack([builder.panel.sales[rows, cutoff + h] for h in HORIZONS])
    history = builder.panel.sales[rows, cutoff - 363 : cutoff + 1]
    scale = series_scales(history, builder.launch[rows] - (cutoff - 363))[1]

    def score(trial: optuna.Trial) -> float:
        params = {
            **settings["lightgbm"],
            "num_leaves": trial.suggest_int("num_leaves", 15, 127, log=True),
            "learning_rate": trial.suggest_float("learning_rate", 0.03, 0.12, log=True),
            "min_data_in_leaf": trial.suggest_int("min_data_in_leaf", 50, 800, log=True),
            "feature_fraction": trial.suggest_float("feature_fraction", 0.5, 1.0),
            "tweedie_variance_power": trial.suggest_float("tweedie_variance_power", 1.05, 1.5),
        }
        model = fit_lightgbm(x, y, params, settings["rounds"], POINT_FEATURES)
        forecast = np.column_stack([model.predict(c, num_threads=THREADS) for c in checks])
        return float(np.nanmean(np.sqrt(((forecast - actual) ** 2).mean(axis=1) / scale)))

    study = optuna.create_study(sampler=optuna.samplers.TPESampler(seed=settings["seed"]))
    study.enqueue_trial(
        {
            k: v
            for k, v in settings["lightgbm"].items()
            if k
            in (
                "num_leaves",
                "learning_rate",
                "min_data_in_leaf",
                "feature_fraction",
                "tweedie_variance_power",
            )
        }
    )
    study.optimize(score, n_trials=14, timeout=150)
    result = {
        "fold_offset": settings["tuning_offset"],
        "trials": len(study.trials),
        "rmsse_default": round(study.trials[0].value, 5),
        "rmsse_best": round(study.best_value, 5),
        "params": study.best_params,
    }
    TUNED.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
