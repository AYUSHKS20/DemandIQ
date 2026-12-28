"""Read a business's CSV or Excel file as plain text cells.

Nothing is converted here. Codes such as 00123 keep their zeros, and every row keeps the row
number the user sees in their spreadsheet, so later messages can point at it.
"""

import csv
import io
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, time
from pathlib import Path
from statistics import median_low
from zipfile import ZipFile

import pandas as pd

from src.preprocessing.cleaning import DataValidationError
from src.workspace.values import to_dates, to_numbers

MAX_BYTES = 200_000_000
MAX_UNPACKED_BYTES = 2_000_000_000
HEADER_SEARCH_ROWS = 20
DELIMITERS = ",;\t|"
EXCEL = {".xlsx", ".xlsm"}


@dataclass(frozen=True)
class Table:
    frame: pd.DataFrame  # text cells; the index is the row number in the file
    header_row: int
    long_rows: list[int]  # rows with more values than the header has columns
    sheet: str | None = None
    sheets: list[str] = field(default_factory=list)  # every sheet of an Excel file
    notes: list[str] = field(default_factory=list)


def read_table(path: Path, sheet: str | None = None) -> Table:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {path}")
    if path.stat().st_size > MAX_BYTES:
        raise DataValidationError(f"The file is larger than {MAX_BYTES // 1_000_000} MB")
    suffix = path.suffix.lower()
    if suffix in EXCEL:
        return _excel_table(path, sheet)
    if suffix in {".csv", ".txt", ".tsv"}:
        if sheet:
            raise DataValidationError("Only Excel files have sheets")
        rows, notes = _csv_rows(path.read_bytes())
    elif suffix == ".xls":
        raise DataValidationError("Old .xls files are not supported. Save the file as .xlsx")
    else:
        raise DataValidationError(f"Unsupported file type '{suffix}'. Use .csv or .xlsx")
    return _to_table(rows, None, [], notes)


def _decode(data: bytes) -> tuple[str, list[str]]:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16"), []
    try:
        text = data.decode("utf-8-sig")
        notes = []
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
        notes = ["The file is not UTF-8, so it was read as Windows text. Check accented names."]
    if "\0" in text:
        raise DataValidationError("This does not look like a text file")
    return text, notes


def _delimiter(text: str) -> str:
    """The separator that splits most of the first rows into the same number of columns."""
    lines = "\n".join(text.splitlines()[:HEADER_SEARCH_ROWS])

    def score(delimiter: str) -> int:
        widths = Counter(len(row) for row in csv.reader(io.StringIO(lines), delimiter=delimiter))
        return max((n * width for width, n in widths.items() if width > 1), default=0)

    return max(DELIMITERS, key=score)


def _csv_rows(data: bytes) -> tuple[list[list[str]], list[str]]:
    text, notes = _decode(data)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=_delimiter(text))
    try:
        return [[cell.strip() for cell in row] for row in reader], notes
    except csv.Error as error:
        raise DataValidationError(f"The file could not be read: {error}") from error


def _excel_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d" if value.time() == time() else "%Y-%m-%d %H:%M:%S")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _excel_table(path: Path, sheet: str | None) -> Table:
    """One sheet. Without a choice, the first that holds a table, as cover pages do not."""
    from openpyxl import load_workbook

    try:
        # An Excel file is a zip archive, and a small one can unpack to fill the memory.
        with ZipFile(path) as archive:
            unpacked = sum(item.file_size for item in archive.infolist())
        if unpacked > MAX_UNPACKED_BYTES:
            raise DataValidationError("The Excel file is too large. Save the sheet as CSV")
        book = load_workbook(path, read_only=True, data_only=True)
    except DataValidationError:
        raise
    except Exception as error:  # openpyxl raises many types for damaged or protected files
        raise DataValidationError(
            "The Excel file could not be opened. It may be damaged or password protected"
        ) from error
    try:
        names = [item.title for item in book.worksheets]
        if sheet is not None and sheet not in names:
            raise DataValidationError(f"No sheet called '{sheet}'. Sheets: {', '.join(names)}")
        problem = None
        for name in [sheet] if sheet is not None else names:
            rows = [[_excel_text(v) for v in row] for row in book[name].iter_rows(values_only=True)]
            others = [other for other in names if other != name]
            notes = []
            if sheet is None and others:
                notes.append(f"Read the sheet '{name}'. Others: {', '.join(others)}")
            try:
                return _to_table(rows, name, names, notes)
            except DataValidationError as error:
                problem = problem or error
        raise problem
    finally:
        book.close()


def _find_header(rows: list[list[str]]) -> int:
    """The first mostly filled row that holds only words.

    Exports often start with a title or a few details, which fill fewer cells than the table.
    """
    early = [[cell for cell in row if cell] for row in rows[:HEADER_SEARCH_ROWS]]
    widths = [len(cells) for cells in early if cells]
    if not widths:
        raise DataValidationError("The file is empty")
    usual = median_low(widths)
    for position, cells in enumerate(early):
        if len(cells) > max(usual / 2, 1):
            text = pd.Series(cells, dtype="str")
            if to_numbers(text)[0].isna().all() and to_dates(text, "dmy")[0].isna().all():
                return position
    raise DataValidationError(
        "No row with column names was found. Use one row of names, such as date, product, store "
        "and units, with one row per sale below it"
    )


def _to_table(
    rows: list[list[str]], sheet: str | None, sheets: list[str], notes: list[str]
) -> Table:
    header_at = _find_header(rows)
    header = rows[header_at]
    while header and not header[-1]:
        header = header[:-1]
    names, used = [], Counter()
    for position, name in enumerate(header, start=1):
        name = " ".join(name.split()) or f"Column {position}"
        used[name] += 1
        names.append(name if used[name] == 1 else f"{name} ({used[name]})")
    if header_at:
        notes = [*notes, f"Skipped {header_at} rows above the column names"]

    width = len(names)
    cells, numbers, long_rows = [], [], []
    for number, row in enumerate(rows[header_at + 1 :], start=header_at + 2):
        if not any(row):
            continue
        if any(row[width:]):
            long_rows.append(number)
        cells.append((row + [""] * width)[:width])
        numbers.append(number)
    if not cells:
        raise DataValidationError("The file has column names but no data rows")
    frame = pd.DataFrame(cells, columns=names, index=pd.Index(numbers, name="row"), dtype="str")
    return Table(frame, header_at + 1, long_rows, sheet, sheets, notes)
