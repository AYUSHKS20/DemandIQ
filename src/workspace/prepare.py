"""Check and clean a business's sales file, and record everything that was done to it.

Rules:
- The original file is only read. Results are written elsewhere.
- A row that cannot be used is set aside with its reason, never dropped silently.
- A missing record is not zero sales. Gaps are listed, and filled only when the user says that
  no row means no sale. Filled rows are marked, so they are never mistaken for real records.
- Unusual but possible values are flagged, not changed.
- When the file allows two readings that give different numbers, the user has to choose.
"""

import json
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from src.preprocessing.cleaning import DataValidationError
from src.workspace import values
from src.workspace.columns import FIELDS, check_mapping
from src.workspace.errors import ChoiceNeeded
from src.workspace.periods import (
    SERIES,
    find_frequency,
    find_gaps,
    to_date,
    to_period,
    weekly_offset,
)
from src.workspace.reader import Table
from src.workspace.readiness import assess, assess_series, find_seasons

# Raise this when a rule changes, so that the same file is prepared again as a new version.
RULES_VERSION = 2
KEY = ["date", "product", "store"]
EXACT_COPY = "Exact copy of an earlier row"
EARLIEST = pd.Timestamp("1990-01-01")
SINGLE_STORE = "MAIN"
MAX_ROWS = 20_000_000
MIN_SALES_FOR_OUTLIERS = 20
EXAMPLES = 3


@dataclass(frozen=True)
class Options:
    date_order: str = "auto"  # auto, dmy or mdy
    repeated_rows: str = "ask"  # ask, combine or set_aside
    missing_periods: str = "keep"  # keep or zero
    outliers: str = "flag"  # flag or set_aside

    def __post_init__(self):
        allowed = {
            "date_order": ("auto", "dmy", "mdy"),
            "repeated_rows": ("ask", "combine", "set_aside"),
            "missing_periods": ("keep", "zero"),
            "outliers": ("flag", "set_aside"),
        }
        for name, choices in allowed.items():
            if getattr(self, name) not in choices:
                raise DataValidationError(f"{name} must be one of {', '.join(choices)}")


@dataclass(frozen=True)
class Prepared:
    sales: pd.DataFrame
    set_aside: pd.DataFrame  # original cells, with row number and reason
    changes: pd.DataFrame  # row, field, before, after, reason
    gaps: pd.DataFrame  # product, store, from, to, periods
    series: pd.DataFrame  # product, store, history, recorded, units, status
    report: dict


class _Log:
    """Collects what happened to each row while the file is cleaned."""

    def __init__(self, index: pd.Index):
        self.reasons = pd.Series(pd.NA, index=index, dtype="str")
        self.changes: list[pd.DataFrame] = []
        self.steps: list[str] = []
        self.warnings: list[dict] = []

    @property
    def usable(self) -> pd.Series:
        return self.reasons.isna()

    def set_aside(self, mask: pd.Series, reason: str) -> None:
        self.reasons[mask & self.usable] = reason

    def change(self, before: pd.Series, after: pd.Series, name: str, reason: str) -> None:
        if len(before):
            self.changes.append(
                pd.DataFrame(
                    {"row": before.index, "field": name, "before": before.to_numpy(),
                     "after": after.to_numpy(), "reason": reason}
                )
            )  # fmt: skip

    def warn(self, message: str, rows: pd.Index | None = None, examples: list | None = None):
        if rows is not None:
            if not len(rows):
                return
            examples = [f"row {row}" for row in rows[:EXAMPLES]]
        count = None if rows is None else len(rows)
        self.warnings.append({"message": message, "rows": count, "examples": examples or []})


def prepare(
    table: Table, mapping: dict[str, str], options: Options | None = None, today: date | None = None
) -> Prepared:
    options = options or Options()
    today = pd.Timestamp(today or date.today())
    raw = table.frame
    check_mapping(mapping, list(raw.columns))
    log = _Log(raw.index)
    log.steps += table.notes
    log.set_aside(
        pd.Series(raw.index.isin(table.long_rows), index=raw.index),
        "More values than columns. A comma inside a value may need quotes",
    )

    sales = _read_dates(raw, mapping, options, today, log)
    for key in ("product", "store"):
        sales[key] = _read_ids(raw, mapping, key, log)
    sales["units"] = _read_units(raw[mapping["units"]], log)
    _read_optional(raw, mapping, sales, log)
    recorded = sales.loc[sales["date"].notna(), KEY].dropna()  # includes rows set aside later

    _set_aside_copies(raw, sales, options, log)
    _check_outliers(sales, options, log)
    sales = sales[log.usable]
    if sales.empty:
        first = log.reasons.value_counts().index[0]
        raise DataValidationError(f"No usable rows. Most common problem: {first}")
    usable = len(sales)
    _check_consistency(raw, mapping, sales, log)

    touched = {row for part in log.changes for row in part["row"]}
    touched |= set(sales.index[sales["is_outlier"]])
    clean_rows = usable - len(touched & set(sales.index))

    if options.repeated_rows == "combine":
        sales = _combine(sales, log)
    frequency = find_frequency(sales["date"])
    gaps, expected = find_gaps(sales, frequency)
    missing = int(gaps["periods"].sum())
    observed_from, observed_to = sales["date"].min(), sales["date"].max()
    offset = weekly_offset(sales["date"])
    _check_history(sales, frequency, observed_from, observed_to, log)
    sales["units_source"] = "observed"
    if options.missing_periods == "zero" and missing:
        sales = _fill_zeros(sales, gaps, recorded, frequency, offset, log)

    order = [*KEY, "units", "units_source"]
    sales = sales[order + [c for c in sales.columns if c not in order]]
    sales = sales.sort_values(["store", "product", "date"], ignore_index=True)
    gaps = pd.DataFrame(
        {
            **{key: gaps[key] for key in SERIES},
            "from": to_date(gaps["start"], frequency, offset),
            "to": to_date(gaps["start"] + gaps["periods"] - 1, frequency, offset),
            "periods": gaps["periods"],
        }
    )
    set_aside = raw[~log.usable]
    set_aside.insert(0, "reason", log.reasons[~log.usable])
    columns = ["row", "field", "before", "after", "reason"]
    changes = pd.concat(log.changes) if log.changes else pd.DataFrame(columns=columns)
    changes = changes.sort_values("row", kind="stable", ignore_index=True)

    series = assess_series(sales, frequency)
    copies = int((log.reasons == EXACT_COPY).sum())
    parts = {
        "usable_rows": usable / len(raw),
        "periods_recorded": (expected - missing) / expected,
        "rows_without_warnings": clean_rows / usable,
    }
    report = {
        "rules_version": RULES_VERSION,
        "columns": mapping,
        "options": asdict(options),
        "rows": {"read": len(raw), "usable": usable, "set_aside": len(raw) - usable,
                 "written": len(sales)},
        "products": int(sales["product"].nunique()),
        "stores": int(sales["store"].nunique()),
        "from": str(observed_from.date()),
        "to": str(observed_to.date()),
        "frequency": frequency,
        "periods": {"expected": expected, "recorded": expected - missing, "missing": missing},
        "problems": _summary(log.reasons.dropna(), "reason"),
        "changes": _summary(changes.set_index("row")["reason"], "reason"),
        "steps": log.steps,
        "warnings": log.warnings,
        "readiness": assess(series, usable, len(raw) - copies, frequency),
        "seasonality": find_seasons(sales, frequency),
        # Rounded down, so 100 always means that nothing at all was found.
        "quality": {"score": int(np.floor(100 * np.mean(list(parts.values())) + 1e-9)),
                    **{name: round(float(share), 4) for name, share in parts.items()}},
    }  # fmt: skip
    return Prepared(sales, set_aside, changes, gaps, series, report)


def _summary(reasons: pd.Series, name: str) -> list[dict]:
    return [
        {name: reason, "rows": len(part), "examples": [int(row) for row in part.index[:EXAMPLES]]}
        for reason, part in sorted(reasons.groupby(reasons), key=lambda item: -len(item[1]))
    ]


def _read_dates(raw, mapping, options, today, log) -> pd.DataFrame:
    keys = [key for key, field in FIELDS.items() if field.kind == "date" and key in mapping]
    order = None if options.date_order == "auto" else options.date_order
    if order is None:
        order = values.date_order(pd.concat([raw[mapping[key]] for key in keys]))
    if order:
        words = {"dmy": "day first", "mdy": "month first"}
        log.steps.append(f"Read dates such as 03/04/2026 as {words[order]}")
    result = pd.DataFrame(index=raw.index)
    for key in keys:
        cells = raw[mapping[key]]
        result[key], unreadable = values.to_dates(cells, order)
        if key != "date":
            _blank(result, key, unreadable, cells, "Not a real date, so left empty", log)
        if values.date_styles(cells) > 1:
            log.warn(
                f"'{mapping[key]}' mixes several ways of writing dates. Excel can swap day and "
                "month when it converts only some of them, so check a few rows"
            )
    log.set_aside(values.is_blank(raw[mapping["date"]]), "Date is empty")
    log.set_aside(result["date"].isna(), "Date is not a real date")
    log.set_aside(result["date"] > today, "Date is in the future")
    log.set_aside(result["date"] < EARLIEST, f"Date is before {EARLIEST.year}")
    return result


def _read_ids(raw, mapping, key, log) -> pd.Series:
    """Tidy spaces and join spellings that differ only in capital letters."""
    if key not in mapping:
        log.steps.append(f"The file has no store column, so all sales belong to '{SINGLE_STORE}'")
        return pd.Series(SINGLE_STORE, index=raw.index, dtype="str")
    cells = raw[mapping[key]]
    blank = values.is_blank(cells)
    log.set_aside(blank, f"{FIELDS[key].label} is empty")
    tidy = cells.str.replace(r"\s+", " ", regex=True).str.strip()
    spellings = tidy[~blank].value_counts(sort=False).rename_axis("spelling").reset_index()
    spellings["same"] = spellings["spelling"].str.casefold()
    best = spellings.sort_values("count", ascending=False, kind="stable").drop_duplicates("same")
    preferred = dict(zip(best["same"], best["spelling"], strict=True))
    result = tidy.str.casefold().map(preferred).astype("str").where(~blank)
    changed = ~blank & (result != cells)
    log.change(cells[changed], result[changed], key, "Same ID written in different ways")

    bare = best["spelling"].str.casefold().str.replace(r"[\W_]+", "", regex=True)
    alike = best.loc[bare.duplicated(keep=False) & (bare != ""), "spelling"]
    if len(alike):
        log.warn(
            f"{len(alike)} {key} IDs differ from another only in punctuation. They were kept apart",
            examples=sorted(alike)[:EXAMPLES],
        )
    return result


def _read_units(cells: pd.Series, log: _Log) -> pd.Series:
    units, unreadable = values.to_numbers(cells)
    label = FIELDS["units"].label
    log.set_aside(values.is_blank(cells), f"{label} is empty, which is not the same as zero")
    log.set_aside(unreadable, f"{label} is not a number")
    log.set_aside(units < 0, f"{label} is negative. Record returns separately")
    parts = units[log.usable]
    log.warn("Units are not whole numbers", parts.index[parts % 1 != 0])
    return units


def _blank(sales, key, mask, cells, reason, log) -> None:
    """Empty a value that cannot be right but does not make the sale itself unusable."""
    mask = mask & log.usable
    log.change(cells[mask], pd.Series("", index=cells.index[mask]), key, reason)
    sales.loc[mask, key] = pd.NA if sales[key].dtype == "boolean" else None


def _read_optional(raw, mapping, sales, log) -> None:
    readers = {"number": values.to_numbers, "flag": values.to_flags}
    for key, field in FIELDS.items():
        if key not in mapping or field.required or key == "store" or field.kind == "date":
            continue
        cells = raw[mapping[key]]
        if field.kind == "text":
            sales[key] = _tidy_text(cells)
            continue
        sales[key], unreadable = readers[field.kind](cells)
        words = "a number" if field.kind == "number" else "a yes or no"
        _blank(sales, key, unreadable, cells, f"{field.label} is not {words}, so left empty", log)
    if "price" in sales:
        reason = "Price is not above zero, so left empty"
        _blank(sales, "price", sales["price"] <= 0, raw[mapping["price"]], reason, log)
    if "on_hand" in sales:
        reason = "Stock is negative, so left empty"
        _blank(sales, "on_hand", sales["on_hand"] < 0, raw[mapping["on_hand"]], reason, log)
    if {"order_date", "delivery_date"} <= set(sales.columns):
        early = sales["delivery_date"] < sales["order_date"]
        reason = "Delivered before it was ordered, so left empty"
        _blank(sales, "delivery_date", early, raw[mapping["delivery_date"]], reason, log)


def _tidy_text(cells: pd.Series) -> pd.Series:
    return cells.str.replace(r"\s+", " ", regex=True).where(~values.is_blank(cells))


def _set_aside_copies(raw, sales, options, log) -> None:
    rows = sales[log.usable]
    repeated = rows.duplicated(KEY, keep=False)
    if not repeated.any():
        return
    copies = raw.loc[rows.index[repeated]].duplicated()
    if options.repeated_rows == "combine":
        # Two equal rows can be two real sales, so they are added but pointed out.
        message = "Rows identical to an earlier row were added as separate sales"
        log.warn(message, copies.index[copies])
        return
    log.set_aside(
        pd.Series(raw.index.isin(copies.index[copies]), index=raw.index),
        EXACT_COPY,
    )
    rows = sales[log.usable]
    clash = rows.duplicated(KEY, keep=False)
    if not clash.any():
        return
    if options.repeated_rows == "ask":
        numbers = ", ".join(str(row) for row in rows.index[clash][:EXAMPLES])
        raise ChoiceNeeded(
            f"{int(clash.sum())} rows share a date, product and store with a different row (for "
            f"example rows {numbers}). Choose repeated rows: 'combine' if each row is a separate "
            "sale, or 'set_aside' if there should be only one",
            option="repeated_rows",
            choices=["combine", "set_aside"],
        )
    log.set_aside(
        clash.reindex(raw.index, fill_value=False),
        "Several different rows for the same date, product and store",
    )


def _check_outliers(sales, options, log) -> None:
    """Flag sales far above a product's own usual level.

    Days without sales are ignored, because most products sell on few days. The limit is the
    usual box plot rule at three times the spread, and at least three times the median.
    """
    sales["is_outlier"] = False
    sold = sales.loc[log.usable & (sales["units"] > 0), [*SERIES, "units"]]
    groups = sold.groupby(SERIES)["units"]
    stats = groups.quantile([0.25, 0.5, 0.75]).unstack()
    if stats.empty:
        return
    limit = np.maximum(
        stats[0.75] + 3 * np.maximum(stats[0.75] - stats[0.25], 1), 3 * stats[0.5]
    ).where(groups.size() >= MIN_SALES_FOR_OUTLIERS)
    limits = sold[SERIES].join(limit.rename("limit"), on=SERIES)["limit"]
    unusual = sold.index[sold["units"] > limits]
    if options.outliers == "set_aside":
        log.set_aside(
            pd.Series(sales.index.isin(unusual), index=sales.index),
            "Units far above this product's usual sales",
        )
        return
    sales.loc[unusual, "is_outlier"] = True
    log.warn("Units far above this product's usual sales. Kept and flagged", unusual)


def _check_consistency(raw, mapping, sales, log) -> None:
    if "price" in sales:
        usual = sales.groupby("product")["price"].transform("median")
        far = (sales["price"] > 5 * usual) | (sales["price"] < usual / 5)
        log.warn("Price is over 5 times above or below the product's usual", sales.index[far])
        if "promotion" in sales:
            promoted = sales["promotion"].fillna(False).astype(bool)
            normal = sales["price"].where(~promoted).groupby(sales["product"]).transform("median")
            odd = promoted & (sales["price"] > normal)
            log.warn("Promotion price is above the product's normal price", sales.index[odd])
    if {"stockout", "on_hand"} <= set(sales.columns):
        odd = sales["stockout"].fillna(False).astype(bool) & (sales["on_hand"] > 0)
        log.warn("Marked out of stock but stock on hand is above zero", sales.index[odd])


def _combine(sales: pd.DataFrame, log: _Log) -> pd.DataFrame:
    """Add up rows that are separate sales of one product on one day."""
    before = len(sales)
    sales = sales.assign(source_rows=1)
    groups = sales.groupby(KEY, sort=False)
    result = groups.agg(
        units=("units", "sum"), is_outlier=("is_outlier", "any"), source_rows=("source_rows", "sum")
    )
    if "price" in sales:
        # Average price paid per unit. Rows without units or price carry no weight.
        weight = sales["units"].where(sales["price"].notna(), 0)
        paid = (sales["price"].fillna(0) * weight).groupby([sales[key] for key in KEY]).sum()
        weight = weight.groupby([sales[key] for key in KEY]).sum()
        average = (paid / weight.where(weight > 0)).reindex(result.index)
        result["price"] = average.fillna(groups["price"].mean())
    if "promotion" in sales:
        result["promotion"] = groups["promotion"].max()
    others = [c for c in sales.columns if c not in {*KEY, *result.columns}]
    for column in others:
        # A day has one stock level or supplier. When rows disagree, none can be trusted.
        result[column] = groups[column].first().where(groups[column].nunique() <= 1)
        differing = int((groups[column].nunique() > 1).sum())
        if differing:
            log.warn(
                f"{column} differed between combined rows and was left empty {differing} times"
            )
    log.steps.append(f"Added up {before} rows into {len(result)} by date, product and store")
    return result.reset_index()


def _check_history(sales, frequency, first, last, log) -> None:
    days = (last - first).days + 1
    if days < 364:
        log.warn(f"Only {days} days of history. A full year is needed to learn the seasons")
    if frequency == "daily":
        weekday = sales["date"].dt.day_of_week
        groups = weekday.groupby([sales[key] for key in SERIES])
        weekly = (groups.nunique() == 1) & (groups.size() >= 5)
        if weekly.any():
            log.warn(
                f"{int(weekly.sum())} products are recorded on one weekday only. Check whether "
                "weekly totals are mixed with daily sales"
            )


def _fill_zeros(sales, gaps, recorded, frequency, offset, log) -> pd.DataFrame:
    total = int(gaps["periods"].sum())
    if len(sales) + total > MAX_ROWS:
        raise DataValidationError(f"Filling {total:,} gaps would make the dataset too large")
    repeat = gaps.index.repeat(gaps["periods"])
    filled = gaps.loc[repeat, [*SERIES, "start"]]
    period = filled["start"] + filled.groupby(level=0).cumcount()
    filled = filled[SERIES].assign(period=period).reset_index(drop=True)
    # A row that was set aside is an unknown amount, not a day without sales.
    known = recorded[SERIES].assign(period=to_period(recorded["date"], frequency))
    filled = filled.merge(known.drop_duplicates(), how="left", indicator=True)
    filled = filled[filled["_merge"] == "left_only"]
    skipped = total - len(filled)
    zeros = filled[SERIES].assign(
        date=to_date(filled["period"], frequency, offset),
        units=0.0,
        units_source="assumed_zero",
        is_outlier=False,
    )
    if "source_rows" in sales:
        zeros["source_rows"] = 0
    log.steps.append(
        f"Added {len(zeros)} rows with zero units, as you said a missing row means no sale"
        + (f". Left {skipped} gaps open, because their rows were set aside" if skipped else "")
    )
    if zeros.empty:
        return sales
    return pd.concat([sales, zeros.reindex(columns=sales.columns).astype(sales.dtypes)])


def describe(report: dict) -> str:
    """The report in plain language."""
    rows, periods, quality = report["rows"], report["periods"], report["quality"]
    name = {"daily": "days", "weekly": "weeks"}.get(report["frequency"], "months")

    def listed(items: list[dict], key: str) -> list[str]:
        return [
            f"- {item[key]}: {item['rows']:,} rows, for example "
            f"{', '.join(str(row) for row in item['examples'])}"
            for item in items
        ]

    warnings = []
    for item in report["warnings"]:
        count = f" ({item['rows']:,} rows)" if item["rows"] else ""
        examples = f". For example {', '.join(item['examples'])}" if item["examples"] else ""
        warnings.append(f"- {item['message']}{count}{examples}")
    lines = [
        "# Data quality report",
        "",
        f"File: {report['source']['file']}. Source label: {report['source']['label']}"
        if "source" in report
        else "",
        f"Usable rows: {rows['usable']:,} of {rows['read']:,}",
        f"Products: {report['products']:,}. Stores: {report['stores']:,}",
        f"Sales from {report['from']} to {report['to']}",
        f"Missing {name}: {periods['missing']:,} of {periods['expected']:,}, counted per product "
        "and store. No record does not prove that nothing was sold",
        "",
        f"## Quality score: {quality['score']} of 100",
        "",
        "The plain average of three shares:",
        f"- Usable rows: {quality['usable_rows']:.1%}",
        f"- Periods with a record: {quality['periods_recorded']:.1%}",
        f"- Usable rows without a correction or outlier: {quality['rows_without_warnings']:.1%}",
    ]
    readiness = report["readiness"]
    lines += ["", f"## Ready for forecasting: {'yes' if readiness['ready'] else 'NO'}", ""]
    lines += [f"- {c['status'].upper()}: {c['name']}. {c['detail']}" for c in readiness["checks"]]
    lines += ["", "## Seasonality", ""]
    for key, words in (("weekly", "Within the week"), ("yearly", "Within the year")):
        season = report["seasonality"][key]
        line = f"- {words}: {season['status']}"
        if "highest" in season:
            line += (
                f". Highest on average: {season['highest']} ({season['highest_vs_average']:+.0%}), "
                f"lowest: {season['lowest']} ({season['lowest_vs_average']:+.0%})"
            )
        lines.append(line)
    sections = {
        "Columns used": [
            f"- {FIELDS[key].label}: {column}" for key, column in report["columns"].items()
        ],
        "Rows set aside": listed(report["problems"], "reason"),
        "Values corrected": listed(report["changes"], "reason"),
        "What was done": [f"- {step}" for step in report["steps"]],
        "Please check": warnings,
    }
    for title, items in sections.items():
        lines += ["", f"## {title}", "", *(items or ["None"])]
    return "\n".join(lines) + "\n"


def write_results(prepared: Prepared, folder: Path, source: dict) -> dict:
    """Write the cleaned data, the report and the full record of what was done."""
    report = {"source": source, **prepared.report}
    prepared.sales.to_parquet(folder / "sales.parquet", index=False)
    # The byte order mark lets Excel open names with accents or Hindi correctly.
    prepared.set_aside.to_csv(folder / "set_aside.csv", encoding="utf-8-sig")
    for name in ("changes", "gaps", "series"):
        table = getattr(prepared, name)
        table.to_csv(folder / f"{name}.csv", index=False, encoding="utf-8-sig")
    text = json.dumps(report, indent=2, ensure_ascii=False)
    (folder / "report.json").write_text(text, encoding="utf-8")
    (folder / "report.md").write_text(describe(report), encoding="utf-8")
    return report
