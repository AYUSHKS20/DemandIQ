"""Turn text cells into dates, numbers and yes/no values.

Each function returns the converted values plus a mask of cells that hold something it cannot
read. Empty cells are never an error here, and never become zero.
"""

import re
import unicodedata

import numpy as np
import pandas as pd

from src.workspace.errors import ChoiceNeeded

BLANKS = {"", "-", "--", "na", "n/a", "#n/a", "nan", "null", "none", "nil"}
YES = {"yes", "y", "true", "t"}
NO = {"no", "n", "false", "f"}
CURRENCY = re.compile(r"^(?:₹|\$|€|£|rs\.?|inr|usd)\s*|\s*(?:/-|₹|€|inr|usd)$", re.IGNORECASE)
# Commas may group digits as 1,234,567 or, in India, 12,34,567. "12,5" is refused.
NUMBER = re.compile(
    r"(?!e)[+-]?(?=\.?\d)(?:\d+|\d{1,3}(?:,\d{2,3})*,\d{3})?(?:\.\d*)?(?:e[+-]?\d+)?", re.I
)
ISO = r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$"
NUMERIC = r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})$"
NAMED = r"^(\d{1,2})[-/. ]?([A-Za-z]{3,9})[-/., ]*(\d{4}|\d{2})$"
YEARS = (1700, 2200)
TIME = r"[T ]\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:\s*[AaPp][Mm])?Z?$"
MONTHS = {
    name: number
    for number, names in enumerate(
        "jan january,feb february,mar march,apr april,may,jun june,jul july,aug august,"
        "sep sept september,oct october,nov november,dec december".split(","),
        start=1,
    )
    for name in names.split()
}


# Hindi, Bengali, Arabic and other digits, as ordinary ones.
DIGITS = {
    code: str(unicodedata.digit(chr(code)))
    for code in range(0x0660, 0xFF1A)
    if unicodedata.category(chr(code)) == "Nd"
}


def is_blank(cells: pd.Series) -> pd.Series:
    return cells.str.lower().isin(BLANKS)


def _number(text: str) -> float:
    text = text.translate(DIGITS)
    negative = text.startswith("(") and text.endswith(")")
    text = CURRENCY.sub("", text[1:-1] if negative else text).strip()
    if not re.search(r"\d", text) or not NUMBER.fullmatch(text):
        return np.nan
    value = float(text.replace(",", ""))
    if not np.isfinite(value):
        return np.nan
    return -value if negative else value


def to_numbers(cells: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Accepts currency signs, grouped digits and (5) for minus five."""
    known = {text: _number(text) for text in cells.unique()}
    numbers = cells.map(known).astype("float64")
    return numbers, numbers.isna() & ~is_blank(cells)


def to_flags(cells: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Yes/no words, or numbers where anything above zero means yes."""
    text = cells.str.lower()
    numbers, _ = to_numbers(cells.str.removesuffix("%"))
    flags = pd.Series(pd.NA, index=cells.index, dtype="boolean")
    flags[text.isin(YES) | (numbers > 0)] = True
    flags[text.isin(NO) | (numbers == 0)] = False
    return flags, flags.isna() & ~is_blank(cells)


def _year(text: pd.Series) -> pd.Series:
    year = pd.to_numeric(text)
    return year.where(text.str.len() != 2, year + 2000)


def _date_text(unique: pd.Series) -> pd.Series:
    """Dates with ordinary digits and without a time such as 10:30."""
    return unique.str.translate(DIGITS).str.replace(TIME, "", regex=True).str.strip()


def date_order(cells: pd.Series) -> str | None:
    """'dmy' or 'mdy' when the dates prove it, None when no date needs deciding.

    03/04/2026 is 3 April in India and 4 March in the USA. A wrong guess would silently move
    sales between months, so a file that does not settle it must be answered by the user.
    """
    text = _date_text(pd.Series(cells.unique(), dtype="str"))
    parts = text.str.extract(NUMERIC).dropna()
    if parts.empty:
        return None
    first, second = pd.to_numeric(parts[0]), pd.to_numeric(parts[1])
    day_first, month_first = int((first > 12).sum()), int((second > 12).sum())
    if day_first and not month_first:
        return "dmy"
    if month_first and not day_first:
        return "mdy"
    example = "/".join(parts.iloc[0])
    reason = "both orders appear" if day_first else "nothing in the file settles it"
    raise ChoiceNeeded(
        f"Dates such as {example} could be day first or month first ({reason}). "
        "Choose the date order: dmy or mdy",
        option="date_order",
        choices=["dmy", "mdy"],
    )


def to_dates(cells: pd.Series, order: str | None) -> tuple[pd.Series, pd.Series]:
    """Dates without times. `order` applies to dates such as 03/04/2026."""
    unique = pd.Series(cells.unique(), dtype="str")
    text = _date_text(unique)
    iso, numeric, named = (text.str.extract(pattern) for pattern in (ISO, NUMERIC, NAMED))
    day, month = (0, 1) if order != "mdy" else (1, 0)
    parts = pd.DataFrame(
        {
            "year": pd.to_numeric(iso[0]).fillna(_year(numeric[2])).fillna(_year(named[2])),
            "month": pd.to_numeric(iso[1])
            .fillna(pd.to_numeric(numeric[month]))
            .fillna(named[1].str.lower().map(MONTHS).astype("float64")),
            "day": pd.to_numeric(iso[2])
            .fillna(pd.to_numeric(numeric[day]))
            .fillna(pd.to_numeric(named[0])),
        }
    )
    # Exports use dates such as 9999-12-31 for "never". pandas cannot store them.
    parts = parts.where(parts["year"].between(*YEARS))
    parsed = pd.to_datetime(parts, errors="coerce")
    dates = cells.map(dict(zip(unique, parsed, strict=True))).astype("datetime64[ns]")
    return dates, dates.isna() & ~is_blank(cells)


def date_styles(cells: pd.Series) -> int:
    """How many different ways of writing dates a column uses."""
    text = _date_text(pd.Series(cells.unique(), dtype="str"))
    return sum(bool(text.str.match(pattern).any()) for pattern in (ISO, NUMERIC, NAMED))
