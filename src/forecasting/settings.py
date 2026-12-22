"""Shared settings and data access for the forecasting scripts."""

import json
from pathlib import Path

import yaml

from src.forecasting.features import FeatureBuilder
from src.forecasting.panel import load_panel
from src.preprocessing.config import PROJECT_ROOT, load_config

BACKTEST_DIR = PROJECT_ROOT / "models" / "backtest"
TUNED = PROJECT_ROOT / "configs" / "lightgbm_tuned.json"


def load_settings() -> dict:
    path = PROJECT_ROOT / "configs" / "forecasting.yaml"
    settings = yaml.safe_load(path.read_text(encoding="utf-8"))
    if TUNED.exists():
        settings["lightgbm"].update(json.loads(TUNED.read_text(encoding="utf-8"))["params"])
    return settings


def load_builder(settings: dict) -> FeatureBuilder:
    config = load_config()
    prices: Path = config.raw_path("prices")
    return FeatureBuilder(load_panel(config.processed_dir, prices, settings["history_days"]))
