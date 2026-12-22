import json

import pandas as pd
import pytest

from src.preprocessing.cleaning import DataValidationError
from src.preprocessing.pipeline import run_pipeline, sha256


def load_sales(config):
    return pd.read_parquet(config.processed_dir / "sales").astype({"item_id": str, "store_id": str})


def test_every_value_lands_on_the_right_item_store_and_date(
    config, raw_calendar, raw_sales, raw_prices
):
    run_pipeline(config)
    processed = load_sales(config).set_index(["store_id", "item_id", "date"])
    prices = raw_prices.set_index(["store_id", "item_id", "wm_yr_wk"])["sell_price"]

    checked = 0
    for _, row in raw_sales.iterrows():
        for position in range(10):
            day = raw_calendar.iloc[position]
            result = processed.loc[(row["store_id"], row["item_id"], pd.Timestamp(day["date"]))]
            assert result["units_sold"] == row[f"d_{position + 1}"]
            expected = prices.get((row["store_id"], row["item_id"], day["wm_yr_wk"]))
            assert result["is_listed"] == (expected is not None)
            if expected is None:
                assert pd.isna(result["sell_price"])
            else:
                assert result["sell_price"] == expected
            checked += 1
    assert checked == len(processed) == 40


def test_report_matches_the_data(config, raw_sales):
    report = run_pipeline(config)
    units = raw_sales.filter(regex=r"^d_\d+$").to_numpy().sum()
    assert report["total_units_sold"] == units
    assert report["processed_sales_rows"] == 40
    assert report["rows_without_price_share"] == round(7 / 40, 4)
    assert report["units_sold_without_price"] == 0
    assert (report["sales_start"], report["sales_end"]) == ("2011-01-29", "2011-02-07")
    assert report == json.loads((config.report_dir / "m5_data_quality.json").read_text())


def test_rerun_is_repeatable_and_leaves_raw_files_untouched(config):
    before = {path.name: sha256(path) for path in config.raw_dir.iterdir()}
    run_pipeline(config)
    first = load_sales(config)
    run_pipeline(config)
    pd.testing.assert_frame_equal(first, load_sales(config))
    assert before == {path.name: sha256(path) for path in config.raw_dir.iterdir()}
    assert [path.name for path in config.processed_dir.parent.iterdir()] == ["m5"]


def test_failed_run_keeps_previous_output(config, raw_prices):
    run_pipeline(config)
    first = load_sales(config)
    raw_prices.assign(sell_price=-1).to_csv(config.raw_path("prices"), index=False)
    with pytest.raises(DataValidationError):
        run_pipeline(config)
    pd.testing.assert_frame_equal(first, load_sales(config))
