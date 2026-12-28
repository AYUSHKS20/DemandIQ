"""Find how often sales are recorded and which periods have no record."""

import numpy as np
import pandas as pd

SERIES = ["product", "store"]


def find_frequency(dates: pd.Series) -> str:
    """'daily', 'weekly', 'month_start' or 'month_end', from the dates that occur."""
    unique = pd.Series(dates.unique())
    if len(unique) >= 3:
        if (unique.dt.day == 1).all():
            return "month_start"
        if unique.dt.is_month_end.all():
            return "month_end"
        if unique.dt.day_of_week.nunique() == 1:
            return "weekly"
    return "daily"


def to_period(dates: pd.Series, frequency: str) -> pd.Series:
    """Number periods so that neighbours differ by one."""
    if frequency.startswith("month"):
        return dates.dt.year * 12 + dates.dt.month - 1
    days = (dates - pd.Timestamp("1970-01-01")).dt.days
    # Every weekly date falls on the same weekday, so whole weeks keep them apart.
    return days if frequency == "daily" else days // 7


def to_date(periods: np.ndarray, frequency: str, weekly_offset: int = 0) -> pd.DatetimeIndex:
    periods = np.asarray(periods, dtype="int64")
    if frequency.startswith("month"):
        months = (periods - 1970 * 12).astype("datetime64[M]")
        starts = pd.DatetimeIndex(months.astype("datetime64[ns]"))
        return starts if frequency == "month_start" else starts + pd.offsets.MonthEnd(0)
    days = periods if frequency == "daily" else periods * 7 + weekly_offset
    return pd.DatetimeIndex(days.astype("datetime64[D]").astype("datetime64[ns]"))


def weekly_offset(dates: pd.Series) -> int:
    return int((dates.iloc[0] - pd.Timestamp("1970-01-01")).days % 7)


def find_gaps(sales: pd.DataFrame, frequency: str) -> tuple[pd.DataFrame, int]:
    """Runs of periods without a record, and how many periods should exist in total.

    A series runs from its own first record to the last record of its store. Time before the
    first record is not a gap, because the product may not have been on sale yet.
    """
    keys = sales[SERIES].assign(period=to_period(sales["date"], frequency))
    keys = keys.drop_duplicates().sort_values([*SERIES, "period"], ignore_index=True)
    store_end = keys.groupby("store")["period"].transform("max")
    first = keys.groupby(SERIES)["period"].transform("min")
    last_row = ~keys.duplicated(SERIES, keep="last")
    expected = int((store_end - first + 1)[last_row].sum())
    following = keys.groupby(SERIES)["period"].shift(-1).fillna(store_end + 1).astype("int64")
    gaps = keys.assign(start=keys["period"] + 1, periods=following - keys["period"] - 1)
    gaps = gaps.loc[gaps["periods"] > 0, [*SERIES, "start", "periods"]].reset_index(drop=True)
    return gaps, expected
