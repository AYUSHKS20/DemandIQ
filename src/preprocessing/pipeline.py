"""Turn raw M5 files into processed Parquet tables plus a data quality report."""

import hashlib
import json
import logging
import shutil
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from src.preprocessing.cleaning import (
    SALES_KEYS,
    DataValidationError,
    check_relationships,
    clean_calendar,
    clean_prices,
    clean_sales,
    read_csv,
)
from src.preprocessing.config import DatasetConfig

logger = logging.getLogger(__name__)


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def build_store_sales(
    sales: pd.DataFrame, calendar: pd.DataFrame, prices: pd.DataFrame, store_id: str
) -> pd.DataFrame:
    """Return one row per item and day for a store, sorted by item then date.

    A missing price means Walmart published none for that week, normally because the
    item had not launched there. It stays null, with is_listed False, so that models
    can tell "not on sale" apart from "on sale, nobody bought it".
    """
    store = sales[sales["store_id"] == store_id].sort_values("item_id")
    units = store.drop(columns=SALES_KEYS).to_numpy()
    n_items, n_days = units.shape
    days = calendar.iloc[:n_days]
    weeks = days["wm_yr_wk"].to_numpy()

    price_by_week = (
        prices[prices["store_id"] == store_id]
        .pivot(index="item_id", columns="wm_yr_wk", values="sell_price")
        .reindex(index=store["item_id"], columns=weeks)
        .to_numpy()
    )
    items = store["item_id"].to_numpy(dtype=object)
    price = price_by_week.ravel()
    return pd.DataFrame(
        {
            "item_id": pd.Categorical.from_codes(np.repeat(np.arange(n_items), n_days), items),
            "date": np.tile(days["date"].to_numpy(), n_items),
            "units_sold": units.ravel(),
            "sell_price": price,
            "is_listed": ~np.isnan(price),
        }
    )


def _publish(staging: Path, target: Path) -> None:
    """Swap finished output into place, restoring the previous output on failure."""
    previous = target.with_name(target.name + ".previous")
    if previous.exists():
        shutil.rmtree(previous)
    if target.exists():
        target.rename(previous)
    try:
        staging.rename(target)
    except OSError:
        if previous.exists():
            previous.rename(target)
        raise
    if previous.exists():
        shutil.rmtree(previous)


def run_pipeline(config: DatasetConfig) -> dict:
    """Validate raw files, write processed tables and return the quality report."""
    raw_paths = {name: config.raw_path(name) for name in ("calendar", "sales", "prices")}
    logger.info("Reading and validating raw files from %s", config.raw_dir)
    raw_calendar, raw_sales, raw_prices = (read_csv(path) for path in raw_paths.values())
    checksums = {path.name: sha256(path) for path in raw_paths.values()}
    raw_rows = {"calendar": len(raw_calendar), "sales": len(raw_sales), "prices": len(raw_prices)}

    calendar, calendar_duplicates = clean_calendar(raw_calendar)
    sales, sales_duplicates = clean_sales(raw_sales)
    prices, price_duplicates = clean_prices(raw_prices)
    del raw_calendar, raw_sales, raw_prices
    check_relationships(calendar, sales, prices)

    target = config.processed_dir
    staging = target.with_name(target.name + ".staging")
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)

    products = sales[["item_id", "dept_id", "cat_id"]].drop_duplicates().sort_values("item_id")
    stores = sales[["store_id", "state_id"]].drop_duplicates().sort_values("store_id")
    calendar.to_parquet(staging / "calendar.parquet", index=False)
    products.to_parquet(staging / "products.parquet", index=False)
    stores.to_parquet(staging / "stores.parquet", index=False)

    rows = units = zero_rows = unlisted_rows = unlisted_units = 0
    for store_id in stores["store_id"]:
        frame = build_store_sales(sales, calendar, prices, store_id)
        folder = staging / "sales" / f"store_id={store_id}"
        folder.mkdir(parents=True)
        frame.to_parquet(folder / "part-0.parquet", index=False)
        rows += len(frame)
        units += int(frame["units_sold"].sum())
        zero_rows += int(frame["units_sold"].eq(0).sum())
        unlisted_rows += int((~frame["is_listed"]).sum())
        unlisted_units += int(frame.loc[~frame["is_listed"], "units_sold"].sum())
        logger.info("Store %s: %s rows", store_id, f"{len(frame):,}")

    day_columns = sales.columns[len(SALES_KEYS) :]
    raw_units = int(sales[day_columns].to_numpy().sum(dtype="int64"))
    if units != raw_units or rows != len(sales) * len(day_columns):
        raise DataValidationError("processed sales do not reconcile with the raw file")

    report = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "raw_sha256": checksums,
        "raw_rows": raw_rows,
        "exact_duplicates_removed": {
            "calendar": calendar_duplicates,
            "sales": sales_duplicates,
            "prices": price_duplicates,
        },
        "products": len(products),
        "stores": len(stores),
        "item_store_series": len(sales),
        "sales_start": str(calendar["date"].iloc[0].date()),
        "sales_end": str(calendar["date"].iloc[len(day_columns) - 1].date()),
        "calendar_end": str(calendar["date"].iloc[-1].date()),
        "processed_sales_rows": rows,
        "total_units_sold": units,
        "zero_sales_share": round(zero_rows / rows, 4),
        "rows_without_price_share": round(unlisted_rows / rows, 4),
        "units_sold_without_price": unlisted_units,
    }
    (staging / "quality_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    _publish(staging, target)

    config.report_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(target / "quality_report.json", config.report_dir / "m5_data_quality.json")
    logger.info("Processed %s rows into %s", f"{rows:,}", target)
    return report
