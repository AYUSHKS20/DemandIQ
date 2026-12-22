"""Sales, prices and calendar as aligned matrices: one row per series, one column per day."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

HORIZON = 60


@dataclass(frozen=True)
class Panel:
    series: pd.DataFrame  # item_id, dept_id, cat_id, store_id, state_id
    calendar: pd.DataFrame  # history plus HORIZON future days
    sales: np.ndarray  # series x history days
    price: np.ndarray  # series x (history + HORIZON) days, NaN before launch

    @property
    def last_day(self) -> int:
        return self.sales.shape[1] - 1


def extend_calendar(calendar: pd.DataFrame, days: int) -> pd.DataFrame:
    """Append days after the published calendar ends.

    SNAP days fall on the same days of every month, so they are copied from history.
    Events are left empty because none are published for the added days.
    """
    if days <= 0:
        return calendar
    last = calendar.iloc[-1]
    dates = pd.date_range(last["date"] + pd.Timedelta(days=1), periods=days)
    extra = pd.DataFrame({"date": dates})
    extra["day_number"] = np.arange(1, days + 1) + int(last["day_number"])
    extra["day_of_week"], extra["month"] = dates.day_of_week, dates.month
    extra["year"], extra["is_event"] = dates.year, False
    # Walmart weeks start on Saturday; the last published week may still be running.
    first_of_week = calendar.loc[calendar["wm_yr_wk"] == last["wm_yr_wk"], "date"].iloc[0]
    if (dates[-1] - first_of_week).days >= 7:
        raise ValueError("calendar can only be extended inside its last published week")
    extra["wm_yr_wk"] = last["wm_yr_wk"]
    for column in ("snap_CA", "snap_TX", "snap_WI"):
        by_day = calendar.groupby(calendar["date"].dt.day)[column].agg(["min", "max"])
        if (by_day["min"] != by_day["max"]).any():
            raise ValueError(f"{column} does not follow a fixed monthly pattern")
        extra[column] = by_day["max"].reindex(dates.day).to_numpy()
    return pd.concat([calendar, extra], ignore_index=True)


def load_panel(processed_dir: Path, raw_prices: Path, history_days: int) -> Panel:
    """Load the most recent history. Future prices are the published M5 weekly prices."""
    products = pd.read_parquet(processed_dir / "products.parquet").set_index("item_id")
    stores = pd.read_parquet(processed_dir / "stores.parquet")
    calendar = pd.read_parquet(processed_dir / "calendar.parquet")
    sales, price, series = [], [], []
    for store_id, state_id in stores.itertuples(index=False):
        path = processed_dir / "sales" / f"store_id={store_id}" / "part-0.parquet"
        frame = pd.read_parquet(path, columns=["item_id", "units_sold", "sell_price"])
        items = frame["item_id"].cat.categories
        shape = (len(items), -1)
        n_days = len(frame) // len(items)
        sales.append(
            frame["units_sold"].to_numpy("float32").reshape(shape)[:, -history_days:].copy()
        )
        price.append(
            frame["sell_price"].to_numpy("float32").reshape(shape)[:, -history_days:].copy()
        )
        info = products.loc[items].reset_index(names="item_id")
        series.append(info.assign(store_id=store_id, state_id=state_id))
    table = pd.concat(series, ignore_index=True)

    calendar = extend_calendar(calendar, n_days + HORIZON - len(calendar))
    start = max(n_days - history_days, 0)
    calendar = calendar.iloc[start : n_days + HORIZON].reset_index(drop=True)
    future_weeks = calendar["wm_yr_wk"].iloc[-HORIZON:].to_numpy()

    prices = pd.read_csv(raw_prices)
    prices = prices[prices["wm_yr_wk"].isin(set(future_weeks))]
    wide = prices.pivot(index=["store_id", "item_id"], columns="wm_yr_wk", values="sell_price")
    future = wide.reindex(pd.MultiIndex.from_frame(table[["store_id", "item_id"]]))
    future = future.reindex(columns=future_weeks).to_numpy("float32")
    return Panel(table, calendar, np.vstack(sales), np.hstack([np.vstack(price), future]))
