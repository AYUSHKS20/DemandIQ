"""Validate and process the raw M5 files. Run: python -m scripts.ingest_m5"""

import json
import logging
import sys

from src.preprocessing.cleaning import DataValidationError
from src.preprocessing.config import load_config
from src.preprocessing.pipeline import run_pipeline


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        report = run_pipeline(load_config())
    except (FileNotFoundError, DataValidationError) as error:
        logging.error("%s", error)
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
