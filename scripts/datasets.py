"""Show saved datasets and their versions. Changes nothing.

All datasets:   python -m scripts.datasets
One history:    python -m scripts.datasets "My shop"
One report:     python -m scripts.datasets "My shop" --version 2
"""

import argparse
import sys

from src.preprocessing.cleaning import DataValidationError
from src.workspace.prepare import describe
from src.workspace.store import WORKSPACE, Store


def _line(version) -> str:
    report = version.report
    state = "ready" if version.ready else "not ready"
    return (
        f"version {version.number}, {version.created_at:%Y-%m-%d %H:%M} UTC, {state}, "
        f"{report['rows']['written']:,} rows, {report['products']:,} products, "
        f"{report['from']} to {report['to']}, quality {report['quality']['score']}, "
        f"from {version.file_name}"
    )


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("name", nargs="?")
    parser.add_argument("--version", type=int)
    args = parser.parse_args(arguments)
    if not WORKSPACE.exists():
        print("No datasets saved yet")
        return 0
    store = Store(WORKSPACE)
    try:
        if args.name and args.version:
            print(describe(store.version(args.name, args.version).report))
            return 0
        found = [store.dataset(args.name)] if args.name else store.datasets()
        for dataset in found:
            print(f"{dataset.name} ({dataset.source} data)")
            for version in dataset.versions if args.name else dataset.versions[-1:]:
                print(f"  {_line(version)}")
        if not found:
            print("No datasets saved yet")
    except DataValidationError as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 1
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    # Dataset names may use any language, whatever the terminal's own encoding is.
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
