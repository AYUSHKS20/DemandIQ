"""Download the M5 files (about 50 MB). Run: python -m scripts.download_m5

Existing raw files are never overwritten.
"""

import logging
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from src.preprocessing.config import DatasetConfig, load_config
from src.preprocessing.pipeline import sha256

logger = logging.getLogger(__name__)


def extract(archive: Path, config: DatasetConfig) -> None:
    """Verify the archive, then extract only the configured files that are missing."""
    actual = sha256(archive)
    if actual != config.download_sha256:
        raise ValueError(f"Checksum mismatch for {archive.name}: got {actual}")
    config.raw_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as bundle:
        for name in config.files.values():
            target = config.raw_dir / name
            if target.exists():
                logger.info("Keeping existing %s", target)
                continue
            partial = target.with_name(target.name + ".partial")
            with bundle.open(name) as source, partial.open("wb") as output:
                shutil.copyfileobj(source, output)
            partial.rename(target)
            logger.info("Extracted %s", target)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    config = load_config()
    if all((config.raw_dir / name).exists() for name in config.files.values()):
        logger.info("All raw files are already in %s", config.raw_dir)
        return 0
    with tempfile.TemporaryDirectory() as folder:
        archive = Path(folder) / "m5.zip"
        logger.info("Downloading %s", config.download_url)
        try:
            with (
                urllib.request.urlopen(config.download_url, timeout=60) as response,
                archive.open("wb") as output,
            ):
                shutil.copyfileobj(response, output)
            extract(archive, config)
        except (OSError, ValueError) as error:
            logger.error("Download failed: %s", error)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
