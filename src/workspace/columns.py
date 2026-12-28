"""Work out which column of a business's file holds what.

A suggestion needs a known name and values that fit it. Anything less certain is left for the
user to map, because a wrong column would spoil every later number.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass

import pandas as pd

from src.preprocessing.cleaning import DataValidationError
from src.workspace import values

SAMPLE_ROWS = 2000


@dataclass(frozen=True)
class Field:
    label: str
    names: tuple[str, ...]  # best match first
    kind: str  # date, number, flag or text
    required: bool = False


# Left out on purpose: "sales" and "amount" may be money or units, and MRP is a printed
# maximum price, not the price paid. The user has to map those.
FIELDS = {
    "date": Field(
        "Date",
        ("date", "sale date", "sales date", "invoice date", "bill date", "transaction date", "day"),
        "date",
        required=True,
    ),
    "product": Field(
        "Product ID or SKU",
        ("sku", "sku id", "sku code", "product id", "product code", "item id", "item code",
         "material code", "article code", "product", "item", "product name", "item name"),
        "text",
        required=True,
    ),
    "store": Field(
        "Store or location",
        ("store id", "store code", "store", "location id", "location", "outlet id", "outlet",
         "branch id", "branch", "warehouse", "depot", "shop", "store name", "branch name"),
        "text",
    ),
    "units": Field(
        "Units sold",
        ("units sold", "units", "quantity sold", "qty sold", "quantity", "qty", "sales qty",
         "sales quantity", "sold qty", "sold quantity"),
        "number",
        required=True,
    ),
    "price": Field(
        "Selling price per unit",
        ("selling price", "sell price", "sale price", "unit price", "price", "rate"),
        "number",
    ),
    "promotion": Field(
        "Discount or promotion",
        ("promotion", "promo", "on promotion", "is promotion", "discount", "discount percent",
         "discount pct", "scheme"),
        "flag",
    ),
    "on_hand": Field(
        "Stock on hand",
        ("on hand", "stock on hand", "inventory on hand", "closing stock", "current stock",
         "stock", "inventory", "stock qty"),
        "number",
    ),
    "stockout": Field("Out of stock", ("stockout", "stock out", "out of stock", "oos"), "flag"),
    "supplier": Field(
        "Supplier",
        ("supplier id", "supplier code", "supplier", "vendor id", "vendor code", "vendor",
         "supplier name", "vendor name"),
        "text",
    ),
    "order_date": Field(
        "Purchase order date",
        ("purchase order date", "po date", "order date", "purchase date"),
        "date",
    ),
    "delivery_date": Field(
        "Delivery date",
        ("delivery date", "delivered on", "received date", "receipt date", "grn date"),
        "date",
    ),
}  # fmt: skip


def _plain(name: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", name.lower().replace("%", " percent ")).split())


def _fits(cells: pd.Series, kind: str) -> bool:
    """At least half of the filled cells can be read as this kind of value."""
    filled = cells[~values.is_blank(cells)]
    if filled.empty or kind == "text":
        return not filled.empty
    readers: dict[str, Callable] = {
        "date": lambda c: (
            values.to_dates(c, "dmy")[0].notna() | values.to_dates(c, "mdy")[0].notna()
        ),
        "number": lambda c: values.to_numbers(c)[0].notna(),
        "flag": lambda c: values.to_flags(c)[0].notna(),
    }
    return bool(readers[kind](filled).mean() >= 0.5)


def suggest_columns(frame: pd.DataFrame) -> dict[str, str]:
    """Suggested mapping from DemandIQ field to column name in the file."""
    sample = frame.head(SAMPLE_ROWS)
    by_name: dict[str, str] = {}
    for column in frame.columns:
        by_name.setdefault(_plain(column), column)
    mapping: dict[str, str] = {}
    for key, field in FIELDS.items():
        for name in field.names:
            column = by_name.get(name)
            if column and column not in mapping.values() and _fits(sample[column], field.kind):
                mapping[key] = column
                break
    if "date" not in mapping:
        free = [c for c in frame.columns if c not in mapping.values()]
        dated = [c for c in free if _fits(sample[c], "date")]
        if len(dated) == 1:
            mapping["date"] = dated[0]
    return mapping


def check_mapping(mapping: dict[str, str], columns: list[str]) -> None:
    unknown = [key for key in mapping if key not in FIELDS]
    if unknown:
        raise DataValidationError(f"Unknown fields: {unknown}. Choose from {list(FIELDS)}")
    absent = [name for name in mapping.values() if name not in columns]
    if absent:
        raise DataValidationError(f"Columns not in the file: {absent}. Found: {list(columns)}")
    if len(set(mapping.values())) < len(mapping):
        raise DataValidationError("Two fields point at the same column")
    missing = [
        f"{key} ({f.label})" for key, f in FIELDS.items() if f.required and key not in mapping
    ]
    if missing:
        raise DataValidationError(
            f"No column chosen for: {', '.join(missing)}. Columns in the file: {list(columns)}"
        )
