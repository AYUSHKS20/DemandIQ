"""Dataset configuration loaded from YAML."""

from dataclasses import dataclass
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "configs" / "m5.yaml"


@dataclass(frozen=True)
class DatasetConfig:
    raw_dir: Path
    processed_dir: Path
    report_dir: Path
    files: dict[str, str]
    download_url: str
    download_sha256: str

    def raw_path(self, name: str) -> Path:
        return self.raw_dir / self.files[name]


def load_config(path: Path = DEFAULT_CONFIG) -> DatasetConfig:
    values = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return DatasetConfig(
        raw_dir=PROJECT_ROOT / values["raw_dir"],
        processed_dir=PROJECT_ROOT / values["processed_dir"],
        report_dir=PROJECT_ROOT / values["report_dir"],
        files=values["files"],
        download_url=values["download"]["url"],
        download_sha256=values["download"]["sha256"],
    )
