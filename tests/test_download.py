import zipfile
from dataclasses import replace

import pytest

from scripts.download_m5 import extract
from src.preprocessing.pipeline import sha256


@pytest.fixture
def archive(tmp_path):
    path = tmp_path / "m5.zip"
    with zipfile.ZipFile(path, "w") as bundle:
        for name in ("sales.csv", "calendar.csv", "prices.csv", "unrelated.csv"):
            bundle.writestr(name, "from archive")
    return path


def test_extract_takes_only_missing_configured_files(archive, config):
    original = config.raw_path("prices").read_text()
    config.raw_path("sales").unlink()
    extract(archive, replace(config, download_sha256=sha256(archive)))
    assert config.raw_path("sales").read_text() == "from archive"
    assert config.raw_path("prices").read_text() == original
    assert not (config.raw_dir / "unrelated.csv").exists()


def test_extract_rejects_unexpected_archive(archive, config):
    with pytest.raises(ValueError, match="Checksum mismatch"):
        extract(archive, replace(config, download_sha256="0" * 64))
