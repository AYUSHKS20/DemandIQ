import pandas as pd
import pytest

from src.analytics.overview import build_overview
from src.preprocessing.pipeline import run_pipeline


def test_overview_matches_hand_calculated_totals(config):
    run_pipeline(config)
    result = build_overview(config.processed_dir)

    # Ten sales days hold one complete Saturday-to-Friday week; the rest is left out.
    assert result["weeks"] == ["2011-01-29"]
    assert result["lastDay"] == "2011-02-04"
    # CA_1 in week one: only FOODS_1_001 was on sale, selling 101..107 units at 2.00.
    assert result["weekly"]["CA_1"]["FOODS"] == {"units": [728], "revenue": [1456]}
    # TX_1: 201..207 units at 3.00 plus 301..307 units at 5.00.
    assert result["weekly"]["TX_1"]["FOODS"] == {"units": [3556], "revenue": [14924]}
    # Monday first: day 3 was a Monday, day 1 a Saturday, day 2 a Sunday.
    assert result["weekday"]["CA_1"]["FOODS"] == [103, 104, 105, 106, 107, 101, 102]


def test_top_products_rank_by_revenue(config):
    run_pipeline(config)
    top = build_overview(config.processed_dir)["topProducts"]
    assert [row["item"] for row in top["ALL"]["FOODS"]] == ["FOODS_1_002", "FOODS_1_001"]
    assert top["ALL"]["FOODS"][1]["revenue"] == 1456 + 3 * 1428
    assert top["ALL"]["FOODS"][1]["previousRevenue"] == 0


def test_overview_rejects_misaligned_weeks(config):
    run_pipeline(config)
    path = config.processed_dir / "calendar.parquet"
    calendar = pd.read_parquet(path)
    calendar.loc[3:, "wm_yr_wk"] = 11102
    calendar.to_parquet(path, index=False)
    with pytest.raises(ValueError, match="first day of a Walmart week"):
        build_overview(config.processed_dir)
