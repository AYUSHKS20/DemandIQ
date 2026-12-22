import pandas as pd
import pytest

from src.preprocessing.cleaning import (
    DataValidationError,
    check_relationships,
    clean_calendar,
    clean_prices,
    clean_sales,
    read_csv,
)


def test_calendar_types_events_and_day_numbers(raw_calendar):
    clean, dropped = clean_calendar(raw_calendar.sample(frac=1, random_state=0))
    assert dropped == 0
    assert clean["day_number"].tolist() == list(range(1, 15))
    assert clean.loc[0, "date"] == pd.Timestamp("2011-01-29")
    assert clean.loc[0, "day_of_week"] == 5  # a Saturday
    assert clean["is_event"].sum() == 1 and clean.loc[8, "is_event"]
    assert clean["snap_TX"].all() and not clean["snap_CA"].any()


def test_calendar_accepts_matching_kaggle_day_column_only(raw_calendar):
    raw_calendar["d"] = [f"d_{n}" for n in range(1, 15)]
    clean_calendar(raw_calendar)
    raw_calendar["d"] = raw_calendar["d"].tolist()[::-1]
    with pytest.raises(DataValidationError, match="does not match date order"):
        clean_calendar(raw_calendar)


def test_calendar_rejects_gaps_and_bad_dates(raw_calendar):
    with pytest.raises(DataValidationError, match="not consecutive"):
        clean_calendar(raw_calendar.drop(index=3))
    raw_calendar.loc[3, "date"] = "not a date"
    with pytest.raises(DataValidationError, match="unreadable dates"):
        clean_calendar(raw_calendar)


def test_exact_duplicates_are_removed_and_counted(raw_calendar, raw_sales, raw_prices):
    for raw, clean in [
        (raw_calendar, clean_calendar),
        (raw_sales, clean_sales),
        (raw_prices, clean_prices),
    ]:
        cleaned, dropped = clean(pd.concat([raw, raw.iloc[[1]]], ignore_index=True))
        assert dropped == 1
        assert len(cleaned) == len(raw)


def test_conflicting_duplicates_are_rejected(raw_sales, raw_prices):
    conflict = raw_prices.iloc[[0]].assign(sell_price=9.9)
    with pytest.raises(DataValidationError, match="conflicting rows"):
        clean_prices(pd.concat([raw_prices, conflict], ignore_index=True))
    conflict = raw_sales.iloc[[0]].assign(d_10=999)
    with pytest.raises(DataValidationError, match="conflicting rows"):
        clean_sales(pd.concat([raw_sales, conflict], ignore_index=True))


def test_sales_accepts_kaggle_id_column(raw_sales):
    raw_sales.insert(0, "id", raw_sales["item_id"] + "_" + raw_sales["store_id"] + "_validation")
    clean, _ = clean_sales(raw_sales)
    assert "id" not in clean


@pytest.mark.parametrize("bad", [-1, 1.5, None, "abc", 1e12])
def test_sales_rejects_invalid_units(raw_sales, bad):
    raw_sales["d_4"] = raw_sales["d_4"].astype(object)
    raw_sales.loc[1, "d_4"] = bad
    with pytest.raises(DataValidationError, match="sales units"):
        clean_sales(raw_sales)


def test_sales_rejects_missing_day_or_key_column(raw_sales):
    with pytest.raises(DataValidationError, match="without gaps"):
        clean_sales(raw_sales.drop(columns="d_4"))
    with pytest.raises(DataValidationError, match="missing required columns"):
        clean_sales(raw_sales.drop(columns="store_id"))


def test_sales_rejects_item_in_two_departments(raw_sales):
    raw_sales.loc[1, "dept_id"] = "FOODS_2"
    with pytest.raises(DataValidationError, match="more than one department"):
        clean_sales(raw_sales)


@pytest.mark.parametrize("bad", [0, -2.0, float("inf"), None])
def test_prices_reject_invalid_values(raw_prices, bad):
    raw_prices.loc[0, "sell_price"] = bad
    with pytest.raises(DataValidationError, match="prices"):
        clean_prices(raw_prices)


def test_relationships_between_files(raw_calendar, raw_sales, raw_prices):
    calendar = clean_calendar(raw_calendar)[0]
    sales = clean_sales(raw_sales)[0]
    prices = clean_prices(raw_prices)[0]
    check_relationships(calendar, sales, prices)
    with pytest.raises(DataValidationError, match="only covers"):
        check_relationships(calendar.head(5), sales, prices)
    with pytest.raises(DataValidationError, match="not in calendar"):
        check_relationships(calendar, sales, prices.assign(wm_yr_wk=99999))
    with pytest.raises(DataValidationError, match="not in sales"):
        check_relationships(calendar, sales.iloc[1:], prices)
    with pytest.raises(DataValidationError, match="have no prices"):
        check_relationships(calendar, sales, prices[prices["store_id"] == "CA_1"])


def test_missing_file_explains_what_to_do(tmp_path):
    with pytest.raises(FileNotFoundError, match="scripts.download_m5"):
        read_csv(tmp_path / "absent.csv")
