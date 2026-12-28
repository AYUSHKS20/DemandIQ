"""Write example files with their expected results, to check the website's cleaning rules.

The live site cleans files in the visitor's browser, so the rules in src/workspace exist a second
time in web/lib/browser. Both must give the same answer on every file here. All values are made
up. Run again after changing a rule: python -m scripts.export_workspace_cases
"""

import base64
import io
import json
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from src.preprocessing.cleaning import DataValidationError
from src.preprocessing.config import PROJECT_ROOT
from src.workspace.prepare import Options, prepare
from src.workspace.reader import read_table
from src.workspace.readiness import load_rules
from src.workspace.store import choose_columns

OUTPUT = PROJECT_ROOT / "web" / "tests" / "workspace-cases.json"
TODAY = date(2026, 12, 1)
MAX_LISTED_SALES = 60


def _daily(days: int, units, start: date = date(2023, 1, 1), skip=lambda day: False) -> str:
    lines = ["date,sku,store,qty"]
    for i in range(days):
        day = start + timedelta(i)
        if not skip(day):
            lines.append(f"{day},A,S1,{units(i, day)}")
    return "\n".join(lines)


def _workbook() -> bytes:
    from openpyxl import Workbook

    book = Workbook()
    book.active.title = "About"
    book.active.append(["Exported by Shop & Co <north>"])
    sheet = book.create_sheet("Sales")
    sheet.append(["Sales report"])
    sheet.append([])
    sheet.append(["Bill Date", "Item Code", "Branch", "Qty", "Rate", "Promo", "Note"])
    start = datetime(2025, 1, 6)
    for i in range(70):
        when = start + timedelta(days=i, hours=10 if i % 9 == 0 else 0)
        note = ["", "a\nb", 'say "hi" & go', "दूध"][i % 4]
        sheet.append(
            [when, "00123" if i % 2 else 8901234567890, " S  1", i % 7, 12.5, i % 5 == 0, note]
        )
    sheet.append([None, "00123", "S 1", 4])
    sheet.append([start, 5.0, "s 1", "=1+1", 0.1])
    stream = io.BytesIO()
    book.save(stream)
    return stream.getvalue()


def cases() -> list[dict]:
    rng = np.random.default_rng(7)
    weekday = [1, 0.9, 0.9, 1, 1.2, 1.7, 1.4]
    noise = rng.uniform(0.9, 1.1, 1500)
    steady = _daily(90, lambda i, _: 5 + i % 3, date(2026, 1, 1))
    invoices = (
        "Invoice Date,SKU,Outlet,Quantity,Price,Promo,Closing Stock,OOS,Vendor\n"
        "2026-01-01,A,N,2,10,no,5,no,V1\n2026-01-01,A,N,3,8,yes,5,no,V1\n"
        "2026-01-01,A,N,3,8,yes,5,no,V1\n2026-01-02,A,N,0,9,,4,no,V1\n"
        "2026-01-02,A,N,0,11,,3,no,V2\n2026-01-04,A,N,1,,,,,\n2026-01-05,B,N,1,7,no,2,yes,V3\n"
    )
    list_of = [
        ("clean daily sales", "a.csv", steady, {}),
        ("ids that look like numbers", "a.csv",
         "date,sku,qty\n2026-01-01,007,1\n2026-01-02,7,2", {}),
        (
            "every kind of bad row",
            "a.csv",
            "date,sku,qty,store\n,A,1,S\n2026-02-30,A,1,S\n2027-01-01,A,1,S\n1980-01-01,A,1,S\n"
            "2026-01-01,,1,S\n2026-01-01,A,,S\n2026-01-01,A,five,S\n2026-01-01,A,-2,S\n"
            "2026-01-01,A,1,S,extra\n2026-01-02,A,1.5,S\n2026-01-03,A,2,\n9999-12-31,A,1,S\n"
            "2026-01-05,A,e5,S\n\n2026-01-06,A,(3),S\n2026-01-07,A,\"1,234\",S\n",
            {},
        ),
        ("spellings", "a.csv", "date,sku,store,qty\n2026-01-01,ab-1,X  1,1\n2026-01-02,AB-1,x 1,1\n"
         "2026-01-03,AB-1,X 1,1\n2026-01-03,ab1,X 1,1\n2026-01-04,दूध,X 1,2\n", {}),
        ("dates that prove day first", "a.csv", "date;sku;qty\n13/01/2026;A;1\n02/02/2026;A;2", {}),
        ("month first with a time", "a.csv",
         "date,sku,qty\n04/13/2026 10:30,A,1\n03/04/2026 9:05 PM,A,2", {}),
        ("unclear dates", "a.csv", "date,sku,qty\n03/04/2026 10:30,A,1", {}),
        ("both date orders", "a.csv", "date,sku,qty\n13/04/2026,A,1\n04/13/2026,A,1", {}),
        ("chosen date order", "a.csv", "date,sku,qty\n03/04/2026,A,1", {"date_order": "mdy"}),
        ("mixed date styles", "a.tsv",
         "date\tsku\tqty\n2026-01-01\tA\t1\n2 Jan 2026\tA\t2\n3-Sept-26\tA\t2\n14/01/2026\tA\t2",
         {}),
        ("hindi digits", "a.csv", 'date,sku,qty\n२०२६-०१-०१,दूध,१२\n2026-01-03,दूध,"₹ १,२३४.५"', {}),
        ("title above the names", "a.csv",
         "My shop\nMade on 5 May\n\ndate|sku|qty|qty|\n2026-01-01|A|1|9|\n2026-01-02|A|2||x", {}),
        ("quotes", "a.csv",
         'date,sku,qty,note\r\n2026-01-01,"A ""big"", red",1,5" pipe\r\n'
         '2026-01-02,"two\nlines",2,"x"y"\r\n', {}),
        ("no names", "a.csv", "2026-01-01,A,1\n2026-01-02,A,2", {}),
        ("empty file", "a.csv", "\n\n", {}),
        ("names only", "a.csv", "date,sku,qty\n", {}),
        ("nothing usable", "a.csv", "date,sku,qty\n2026-01-01,A,\n2026-01-02,A,\n,A,1", {}),
        ("rows that clash", "a.csv", invoices, {}),
        ("clashing rows set aside", "a.csv", invoices, {"repeated_rows": "set_aside"}),
        ("clashing rows added up", "a.csv", invoices, {"repeated_rows": "combine"}),
        ("added up and filled", "a.csv", invoices,
         {"repeated_rows": "combine", "missing_periods": "zero"}),
        ("only exact copies", "a.csv", steady + "\n2026-01-05,A,S1,6\n2026-01-05,A,S1,6", {}),
        ("filled gaps skip rows set aside", "a.csv",
         "date,sku,store,qty\n2026-01-01,A,S,1\n2026-01-03,A,S,x\n2026-01-06,A,S,1\n"
         "2026-01-02,B,S,1\n2026-01-08,B,T,1\n2026-01-09,C,S,1", {"missing_periods": "zero"}),
        ("optional columns", "a.csv",
         "date,sku,qty,unit price,discount %,stock on hand,stock out,supplier,po date,grn date\n"
         "2026-01-01,A,1,Rs. 10,5%,5,yes, V  1 ,2025-12-20,2025-12-25\n"
         "2026-01-02,A,1,0,0,-1,no,n/a,2025-12-20,2025-12-10\n"
         "2026-01-03,A,1,abc,maybe,x,2,V1,soon,\n2026-01-04,A,1,100,yes,1,,V1,,2026-01-01\n"
         "2026-01-05,A,1,10,,1,,V1,,\n2026-01-06,A,1,$11 ,,1,,V1,,\n", {}),
        ("outliers flagged", "a.csv",
         _daily(40, lambda i, _: 500 if i in (7, 21) else 4 + i % 4, date(2026, 1, 1)), {}),
        ("outliers set aside", "a.csv",
         _daily(40, lambda i, _: 500 if i in (7, 21) else 4 + i % 4, date(2026, 1, 1)),
         {"outliers": "set_aside"}),
        ("weekly totals", "a.csv",
         "\n".join(["week,sku,qty,date"] + [f"{i},A,{i % 5},{date(2025, 1, 5) + timedelta(7 * i)}"
                                            for i in range(60) if i not in (10, 11, 30)]),
         {"missing_periods": "zero"}),
        ("month starts", "a.csv",
         "\n".join(["date,sku,qty"] + [f"{2020 + i // 12}-{i % 12 + 1:02}-01,A,"
                                       f"{100 + (60 if i % 12 == 10 else 0) + i % 3}"
                                       for i in range(60) if i != 13]), {}),
        ("month ends", "a.csv",
         "date,sku,qty\n2025-01-31,A,1\n2025-02-28,A,2\n2025-04-30,A,3\n2025-07-31,A,4",
         {"missing_periods": "zero"}),
        ("one weekday inside daily sales", "a.csv",
         steady + "\n" + "\n".join(f"{date(2026, 1, 4) + timedelta(7 * i)},W,S1,9"
                                   for i in range(8)), {}),
        ("weekly season with gaps", "a.csv",
         _daily(200, lambda i, day: round(40 * weekday[day.weekday()] * noise[i]),
                skip=lambda day: day.day in (3, 17)), {}),
        ("no season", "a.csv", _daily(200, lambda i, _: round(400 * noise[i])), {}),
        ("yearly season with growth", "a.csv",
         _daily(1470, lambda i, day: round((40 + i / 60) * (1.6 if day.month in (10, 11) else 1)
                                           * weekday[day.weekday()] * noise[i])), {}),
        ("windows text", "a.csv", "date,sku,qty\n2026-01-01,Café,1".encode("cp1252"), {}),
        ("utf-16 text", "a.txt", "date\tsku\tqty\n2026-01-01\tCafé\t1".encode("utf-16"), {}),
        ("excel", "a.xlsx", _workbook(), {"_sheet": "Sales", "repeated_rows": "set_aside"}),
        ("excel with a cover page", "a.xlsx", _workbook(), {"repeated_rows": "set_aside"}),
        ("damaged excel", "a.xlsx", b"PK nonsense", {}),
        ("old excel", "a.xls", b"x", {}),
        ("columns chosen by hand", "a.csv",
         "when,what,sales,qty\n2026-01-01,A,3,1\n2026-01-02,A,4,1",
         {"_columns": {"product": "what", "units": "sales", "price": "qty"}}),
    ]  # fmt: skip
    result = []
    for name, file, content, choices in list_of:
        content = content.encode() if isinstance(content, str) else content
        choices = dict(choices)
        sheet, columns = choices.pop("_sheet", None), choices.pop("_columns", {})
        result.append(case(name, file, content, sheet, columns, choices))
    return result


def _plain(frame: pd.DataFrame) -> list[list]:
    """Rows as JSON values. Dates become text and unknown values become null."""
    frame = frame.copy()
    for column in frame.columns:
        if pd.api.types.is_datetime64_any_dtype(frame[column]):
            frame[column] = frame[column].dt.strftime("%Y-%m-%d")
    rows = frame.astype(object).where(frame.notna(), None).to_numpy().tolist()
    return [[v.item() if isinstance(v, np.generic) else v for v in row] for row in rows]


def case(name, file, content, sheet, columns, options) -> dict:
    result = {
        "name": name, "file": file, "content": base64.b64encode(content).decode(), "sheet": sheet,
        "columns": columns, "options": {**Options().__dict__, **options},
    }  # fmt: skip
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / file
        path.write_bytes(content)
        try:
            table = read_table(path, sheet)
            prepared = prepare(table, choose_columns(table, columns), Options(**options), TODAY)
        except DataValidationError as error:
            return {**result, "error": str(error), "option": getattr(error, "option", "")}
    listed = len(prepared.sales) <= MAX_LISTED_SALES
    return {
        **result,
        "header_row": table.header_row,
        "sheets": table.sheets,
        "report": prepared.report,
        "sales_columns": list(prepared.sales.columns),
        "sales": _plain(prepared.sales) if listed else None,
        "units": float(prepared.sales["units"].sum()),
        "set_aside": _plain(prepared.set_aside.reset_index()),
        "changes": _plain(prepared.changes),
        "gaps": _plain(prepared.gaps),
        "series": _plain(prepared.series),
    }


def build(items: list[dict] | None = None) -> str:
    content = {"today": str(TODAY), "rules": load_rules(), "cases": items or cases()}
    return json.dumps(content, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"


if __name__ == "__main__":
    OUTPUT.write_text(build(), encoding="utf-8", newline="\n")
    print(f"Wrote {len(cases())} cases to {OUTPUT}")
