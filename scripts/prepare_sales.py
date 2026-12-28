"""Check and clean a sales file, and save it as a new version of a dataset.

Preview:  python -m scripts.prepare_sales sales.xlsx --preview
Save:     python -m scripts.prepare_sales sales.xlsx --name "My shop" --source business

The original file is never changed. See saved datasets with: python -m scripts.datasets
"""

import argparse
import sys
from pathlib import Path

from src.preprocessing.cleaning import DataValidationError
from src.workspace.columns import FIELDS
from src.workspace.prepare import Options, describe
from src.workspace.reader import Table, read_table
from src.workspace.store import SOURCES, WORKSPACE, Store, choose_columns


def parse_mapping(items: list[str]) -> dict[str, str]:
    mapping = {}
    for item in items:
        key, separator, column = item.partition("=")
        if not separator:
            raise DataValidationError(f"Write a mapping as field=column, not '{item}'")
        if key.strip() not in FIELDS:
            raise DataValidationError(f"Unknown field '{key}'. Choose from {', '.join(FIELDS)}")
        mapping[key.strip()] = column.strip()
    return mapping


def show_preview(table: Table, mapping: dict[str, str]) -> None:
    print(f"{len(table.frame):,} rows. Column names are in row {table.header_row}.")
    for note in table.notes:
        print(f"Note: {note}")
    print("\nColumns:")
    for key, field in FIELDS.items():
        missing = "NOT FOUND, please choose" if field.required else "not in the file"
        print(f"  {key:14} {field.label:24} {mapping.get(key, missing)}")
    unused = [column for column in table.frame.columns if column not in mapping.values()]
    print(f"\nNot used: {', '.join(unused) or 'none'}\n")
    print(table.frame.head(5).to_string())
    print('\nNothing was saved. Correct a column with --map field="Column name".')


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("file", type=Path)
    parser.add_argument("--name", help="dataset to save under; a known name gets a new version")
    parser.add_argument("--source", choices=list(SOURCES), help="needed for a new dataset")
    parser.add_argument("--sheet", help="Excel sheet, the first one if left out")
    parser.add_argument("--map", action="append", default=[], metavar="FIELD=COLUMN")
    parser.add_argument("--preview", action="store_true", help="show columns and save nothing")
    parser.add_argument("--dates", choices=["auto", "dmy", "mdy"], default="auto")
    parser.add_argument("--repeated-rows", choices=["ask", "combine", "set_aside"], default="ask")
    parser.add_argument(
        "--missing", choices=["keep", "zero"], default="keep",
        help="zero only if a missing row in this file means that nothing was sold",
    )  # fmt: skip
    parser.add_argument("--outliers", choices=["flag", "set_aside"], default="flag")
    args = parser.parse_args(arguments)
    store = None
    try:
        columns = parse_mapping(args.map)
        if args.preview:
            table = read_table(args.file, args.sheet)
            show_preview(table, choose_columns(table, columns))
            return 0
        options = Options(args.dates, args.repeated_rows, args.missing, args.outliers)
        store = Store(WORKSPACE)
        version, created = store.add(
            args.name or args.file.stem, args.file, args.source, args.sheet, columns, options
        )
    except (OSError, DataValidationError) as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 1
    finally:
        if store:
            store.close()
    print(describe(version.report))
    words = "Saved as" if created else "Nothing new. This file is already saved as"
    print(f"{words} '{version.dataset.name}', version {version.number}")
    print(f"Files: {store.files / version.folder}")
    return 0


if __name__ == "__main__":
    # Product names may use any language, whatever the terminal's own encoding is.
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
