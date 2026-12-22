"""Aggregate processed sales into the small dataset behind the website overview."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

RECENT_WEEKS = 52
TOP_PRODUCTS = 8
ALL_STORES = "ALL"


def _complete_weeks(dates: pd.Series, calendar: pd.DataFrame) -> int:
    """Count full Walmart weeks (Saturday to Friday) from the first sales day."""
    n_weeks = len(dates) // 7
    codes = calendar["wm_yr_wk"].to_numpy()[: n_weeks * 7].reshape(n_weeks, 7)
    if n_weeks == 0 or (codes != codes[:, :1]).any():
        raise ValueError("sales must start on the first day of a Walmart week")
    return n_weeks


def _top_products(products: pd.DataFrame, totals: np.ndarray, category: str) -> list[dict]:
    """Rank by recent revenue. Totals rows: units, revenue, previous revenue."""
    rows = np.flatnonzero((products["cat_id"] == category).to_numpy())
    rows = rows[np.argsort(-totals[1, rows], kind="stable")][:TOP_PRODUCTS]
    return [
        {
            "item": products["item_id"].iloc[i],
            "units": int(totals[0, i]),
            "revenue": round(float(totals[1, i])),
            "previousRevenue": round(float(totals[2, i])),
        }
        for i in rows
    ]


def build_overview(processed_dir: Path) -> dict:
    calendar = pd.read_parquet(processed_dir / "calendar.parquet")
    products = pd.read_parquet(processed_dir / "products.parquet").reset_index(drop=True)
    stores = pd.read_parquet(processed_dir / "stores.parquet")
    quality = json.loads((processed_dir / "quality_report.json").read_text(encoding="utf-8"))
    categories = sorted(products["cat_id"].unique())

    weekly: dict = {}
    weekday: dict = {}
    top: dict = {}
    overall = np.zeros((3, len(products)))
    for store in stores["store_id"]:
        frame = pd.read_parquet(processed_dir / "sales" / f"store_id={store}" / "part-0.parquet")
        dates = frame["date"].iloc[: frame["date"].nunique()]
        n_weeks = _complete_weeks(dates, calendar)
        recent = min(RECENT_WEEKS, n_weeks)

        # Rows are sorted by item then date, so they reshape to item x week x day.
        items = frame["item_id"].cat.categories
        if list(items) != products["item_id"].tolist():
            raise ValueError(f"store {store} does not carry every product")
        revenue = (frame["units_sold"] * frame["sell_price"]).fillna(0)
        shape = (len(items), len(dates))
        units = frame["units_sold"].to_numpy().reshape(shape)[:, : n_weeks * 7]
        money = revenue.to_numpy().reshape(shape)[:, : n_weeks * 7]
        units = units.reshape(len(items), n_weeks, 7)
        money = money.reshape(len(items), n_weeks, 7)

        weekly[store], weekday[store], top[store] = {}, {}, {}
        first_day = dates.iloc[0].day_of_week
        for category in categories:
            chosen = (products["cat_id"] == category).to_numpy()
            weekly[store][category] = {
                "units": units[chosen].sum(axis=(0, 2)).tolist(),
                "revenue": np.rint(money[chosen].sum(axis=(0, 2))).astype(int).tolist(),
            }
            by_day = units[chosen, -recent:].sum(axis=(0, 1)) / recent
            weekday[store][category] = np.roll(by_day, first_day).round(1).tolist()

        totals = np.stack(
            [
                units[:, -recent:].sum(axis=(1, 2)),
                money[:, -recent:].sum(axis=(1, 2)),
                money[:, -2 * recent : -recent].sum(axis=(1, 2)),
            ]
        )
        overall += totals
        top[store] = {c: _top_products(products, totals, c) for c in categories}
    top[ALL_STORES] = {c: _top_products(products, overall, c) for c in categories}

    starts = dates.iloc[: n_weeks * 7 : 7]
    return {
        "weeks": starts.dt.strftime("%Y-%m-%d").tolist(),
        "lastDay": str(dates.iloc[n_weeks * 7 - 1].date()),
        "recentWeeks": recent,
        "stores": stores["store_id"].tolist(),
        "productsByCategory": {c: int((products["cat_id"] == c).sum()) for c in categories},
        "weekly": weekly,
        # Average units per day of week, Monday first, over the recent weeks.
        "weekday": weekday,
        "topProducts": top,
        "quality": {
            "rows": quality["processed_sales_rows"],
            "zeroSalesShare": quality["zero_sales_share"],
            "duplicatesRemoved": sum(quality["exact_duplicates_removed"].values()),
        },
    }
