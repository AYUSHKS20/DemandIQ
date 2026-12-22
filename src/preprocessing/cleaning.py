"""Read, validate and clean the three raw M5 files.

Policy: repairs that cannot change meaning (exact duplicate rows, text to typed
values) are applied and counted. Anything ambiguous raises DataValidationError,
because a silently "fixed" sales history would corrupt every later forecast.
"""

import re
from pathlib import Path

import numpy as np
import pandas as pd
from pyarrow import csv

SALES_KEYS = ["item_id", "dept_id", "cat_id", "store_id", "state_id"]
PRICE_KEYS = ["store_id", "item_id", "wm_yr_wk"]
EVENT_COLUMNS = ["event_name_1", "event_type_1", "event_name_2", "event_type_2"]
SNAP_COLUMNS = ["snap_CA", "snap_TX", "snap_WI"]
CALENDAR_COLUMNS = ["date", "wm_yr_wk", *EVENT_COLUMNS, *SNAP_COLUMNS]
DAY_COLUMN = re.compile(r"d_[1-9]\d*")


class DataValidationError(ValueError):
    """The raw data breaks an assumption the platform depends on."""


def read_csv(path: Path) -> pd.DataFrame:
    if not path.is_file():
        raise FileNotFoundError(
            f"Missing raw file: {path}. Run 'python -m scripts.download_m5' first."
        )
    options = csv.ConvertOptions(null_values=["", "NA", "NaN"], strings_can_be_null=True)
    # Sales rows hold ~2,000 columns, so allow blocks large enough for wide files.
    table = csv.read_csv(
        path, read_options=csv.ReadOptions(block_size=16 << 20), convert_options=options
    )
    return table.to_pandas()


def _require_columns(df: pd.DataFrame, columns: list[str], name: str) -> None:
    missing = [c for c in columns if c not in df.columns]
    if missing:
        raise DataValidationError(f"{name}: missing required columns {missing}")
    if df.empty:
        raise DataValidationError(f"{name}: file has no rows")


def _require_no_nulls(df: pd.DataFrame, columns: list[str], name: str) -> None:
    nulls = df[columns].isna().sum()
    if nulls.any():
        raise DataValidationError(f"{name}: missing values in {nulls[nulls > 0].to_dict()}")


def _drop_exact_duplicates(
    df: pd.DataFrame, keys: list[str], name: str
) -> tuple[pd.DataFrame, int]:
    """Drop identical repeated rows; refuse rows that share a key but disagree."""
    repeated = df.duplicated(keys, keep=False)
    if not repeated.any():
        return df, 0
    # Compare whole rows only where keys repeat: far cheaper on wide files.
    extra = df[repeated].duplicated(keep="first")
    cleaned = df.drop(index=extra.index[extra])
    if cleaned.duplicated(keys).any():
        example = cleaned.loc[cleaned.duplicated(keys), keys].iloc[0].to_dict()
        raise DataValidationError(f"{name}: conflicting rows for the same key, e.g. {example}")
    return cleaned.reset_index(drop=True), int(extra.sum())


def _to_whole_numbers(values: pd.DataFrame, dtype: type, name: str) -> np.ndarray:
    try:
        numbers = values.to_numpy(dtype="float64")
    except (TypeError, ValueError) as error:
        raise DataValidationError(f"{name}: non-numeric values found") from error
    limit = np.iinfo(dtype).max
    valid = np.isfinite(numbers) & (numbers >= 0) & (numbers <= limit) & (numbers % 1 == 0)
    if not valid.all():
        raise DataValidationError(
            f"{name}: {int((~valid).sum())} values are missing, negative, fractional or too large"
        )
    return numbers.astype(dtype)


def clean_calendar(raw: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    _require_columns(raw, CALENDAR_COLUMNS, "calendar")
    df, dropped = _drop_exact_duplicates(raw, ["date"], "calendar")
    _require_no_nulls(df, ["date", "wm_yr_wk", *SNAP_COLUMNS], "calendar")

    df = df.assign(date=pd.to_datetime(df["date"], format="%Y-%m-%d", errors="coerce"))
    _require_no_nulls(df, ["date"], "calendar (unreadable dates)")
    df = df.sort_values("date").reset_index(drop=True)
    if not df["date"].diff().dropna().eq(pd.Timedelta(days=1)).all():
        raise DataValidationError("calendar: dates are not consecutive")

    # d_1 is the first calendar day. Some copies omit the 'd' column; verify it if present.
    day_number = np.arange(1, len(df) + 1, dtype="int16")
    if "d" in df.columns and not (df["d"] == [f"d_{n}" for n in day_number]).all():
        raise DataValidationError("calendar: 'd' column does not match date order")

    snap = _to_whole_numbers(df[SNAP_COLUMNS], np.int8, "calendar SNAP flags")
    if (snap > 1).any():
        raise DataValidationError("calendar: SNAP flags must be 0 or 1")

    clean = pd.DataFrame({"date": df["date"], "day_number": day_number})
    clean["wm_yr_wk"] = df["wm_yr_wk"].astype("int32")
    # Derived from the date itself, so they cannot disagree with it. Monday is 0.
    clean["day_of_week"] = df["date"].dt.day_of_week.astype("int8")
    clean["month"] = df["date"].dt.month.astype("int8")
    clean["year"] = df["date"].dt.year.astype("int16")
    for column in EVENT_COLUMNS:
        clean[column] = df[column].astype("string")
    clean["is_event"] = df[["event_name_1", "event_name_2"]].notna().any(axis=1)
    for position, column in enumerate(SNAP_COLUMNS):
        clean[column] = snap[:, position].astype(bool)
    return clean, dropped


def clean_sales(raw: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Validate wide sales: one row per item and store, one column per day."""
    _require_columns(raw, SALES_KEYS, "sales")
    days = [c for c in raw.columns if DAY_COLUMN.fullmatch(c)]
    unexpected = set(raw.columns) - set(SALES_KEYS) - set(days) - {"id"}
    if unexpected:
        raise DataValidationError(f"sales: unexpected columns {sorted(unexpected)}")
    if not days or days != [f"d_{n}" for n in range(1, len(days) + 1)]:
        raise DataValidationError("sales: day columns must run d_1, d_2, ... without gaps")

    df, dropped = _drop_exact_duplicates(raw, ["item_id", "store_id"], "sales")
    _require_no_nulls(df, SALES_KEYS, "sales")
    if (df.groupby("item_id")[["dept_id", "cat_id"]].nunique() > 1).any(axis=None):
        raise DataValidationError("sales: an item maps to more than one department or category")
    if (df.groupby("store_id")["state_id"].nunique() > 1).any():
        raise DataValidationError("sales: a store maps to more than one state")

    units = pd.DataFrame(
        _to_whole_numbers(df[days], np.int32, "sales units"), columns=days, index=df.index
    )
    return pd.concat([df[SALES_KEYS].astype("string"), units], axis=1), dropped


def clean_prices(raw: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    _require_columns(raw, [*PRICE_KEYS, "sell_price"], "prices")
    df, dropped = _drop_exact_duplicates(raw, PRICE_KEYS, "prices")
    _require_no_nulls(df, [*PRICE_KEYS, "sell_price"], "prices")
    price = pd.to_numeric(df["sell_price"], errors="coerce")
    if not (np.isfinite(price) & (price > 0)).all():
        raise DataValidationError("prices: sell_price must be a positive number")
    clean = df[PRICE_KEYS].astype({"store_id": "string", "item_id": "string", "wm_yr_wk": "int32"})
    clean["sell_price"] = price.astype("float64")
    return clean, dropped


def check_relationships(calendar: pd.DataFrame, sales: pd.DataFrame, prices: pd.DataFrame) -> None:
    """Confirm that the three files describe the same days, products and stores."""
    sales_days = sales.shape[1] - len(SALES_KEYS)
    if sales_days > len(calendar):
        raise DataValidationError(
            f"sales has {sales_days} days but calendar only covers {len(calendar)}"
        )
    unknown_weeks = set(prices["wm_yr_wk"].unique()) - set(calendar["wm_yr_wk"].unique())
    if unknown_weeks:
        raise DataValidationError(f"prices: {len(unknown_weeks)} weeks are not in calendar")
    sold = pd.MultiIndex.from_frame(sales[["store_id", "item_id"]])
    priced = pd.MultiIndex.from_frame(prices[["store_id", "item_id"]].drop_duplicates())
    if len(priced.difference(sold)):
        raise DataValidationError("prices: contains item-store pairs that are not in sales")
    if len(sold.difference(priced)):
        raise DataValidationError("sales: contains item-store pairs that have no prices")
