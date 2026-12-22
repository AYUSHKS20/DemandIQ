"""A tiny dataset in the real M5 file layout. Values are made up for testing only."""

import pandas as pd
import pytest

from src.preprocessing.config import DatasetConfig

DAYS = 10


@pytest.fixture
def raw_calendar():
    dates = pd.date_range("2011-01-29", periods=DAYS + 4)
    frame = pd.DataFrame(
        {
            "date": dates.strftime("%Y-%m-%d"),
            "wm_yr_wk": [11101] * 7 + [11102] * 7,
            "event_name_1": None,
            "event_type_1": None,
            "event_name_2": None,
            "event_type_2": None,
            "snap_CA": 0,
            "snap_TX": 1,
            "snap_WI": 0,
        }
    )
    frame.loc[8, ["event_name_1", "event_type_1"]] = ["SuperBowl", "Sporting"]
    return frame


@pytest.fixture
def raw_sales():
    keys = [
        ("FOODS_1_002", "FOODS_1", "FOODS", "CA_1", "CA"),
        ("FOODS_1_001", "FOODS_1", "FOODS", "CA_1", "CA"),
        ("FOODS_1_001", "FOODS_1", "FOODS", "TX_1", "TX"),
        ("FOODS_1_002", "FOODS_1", "FOODS", "TX_1", "TX"),
    ]
    frame = pd.DataFrame(keys, columns=["item_id", "dept_id", "cat_id", "store_id", "state_id"])
    for day in range(1, DAYS + 1):
        frame[f"d_{day}"] = [100 * row + day for row in range(len(keys))]
    # FOODS_1_002 has no price in CA_1 during the first week, so it had not launched.
    frame.loc[0, [f"d_{day}" for day in range(1, 8)]] = 0
    return frame


@pytest.fixture
def raw_prices():
    rows = [
        ("CA_1", "FOODS_1_001", 11101, 2.0),
        ("CA_1", "FOODS_1_001", 11102, 2.5),
        ("CA_1", "FOODS_1_002", 11102, 4.0),
        ("TX_1", "FOODS_1_001", 11101, 3.0),
        ("TX_1", "FOODS_1_001", 11102, 3.0),
        ("TX_1", "FOODS_1_002", 11101, 5.0),
        ("TX_1", "FOODS_1_002", 11102, 5.0),
    ]
    return pd.DataFrame(rows, columns=["store_id", "item_id", "wm_yr_wk", "sell_price"])


@pytest.fixture
def config(tmp_path, raw_calendar, raw_sales, raw_prices):
    config = DatasetConfig(
        raw_dir=tmp_path / "raw",
        processed_dir=tmp_path / "processed" / "m5",
        report_dir=tmp_path / "reports",
        files={"sales": "sales.csv", "calendar": "calendar.csv", "prices": "prices.csv"},
        download_url="",
        download_sha256="",
    )
    config.raw_dir.mkdir()
    raw_calendar.to_csv(config.raw_path("calendar"), index=False, na_rep="NA")
    raw_sales.to_csv(config.raw_path("sales"), index=False)
    raw_prices.to_csv(config.raw_path("prices"), index=False)
    return config
