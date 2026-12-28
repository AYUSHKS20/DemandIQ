"""Saved datasets. Every prepared file becomes a new version, and versions never change.

The database holds what is known about a version. The files sit in a folder of their own: the
original as received, the cleaned sales and the full report.
"""

import shutil
from pathlib import Path
from threading import Lock
from uuid import uuid4

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from database.models import Base, Dataset, DatasetVersion, create_engine
from src.preprocessing.cleaning import DataValidationError
from src.preprocessing.config import PROJECT_ROOT
from src.preprocessing.pipeline import sha256
from src.workspace.columns import suggest_columns
from src.workspace.prepare import RULES_VERSION, Options, prepare, write_results
from src.workspace.reader import Table, read_table
from src.workspace.readiness import READY

WORKSPACE = PROJECT_ROOT / "data" / "workspace"
SOURCES = {
    "business": "Real records from a business",
    "demo": "Simulated records for demonstration",
    "public": "Public research data",
}


def choose_columns(table: Table, chosen: dict[str, str]) -> dict[str, str]:
    """The user's choices win over suggestions. An empty choice leaves a field out."""
    taken = set(chosen.values())
    suggested = suggest_columns(table.frame)
    mapping = {k: c for k, c in suggested.items() if k not in chosen and c not in taken}
    return {**mapping, **{key: column for key, column in chosen.items() if column}}


class Store:
    def __init__(self, root: Path = WORKSPACE, url: str | None = None):
        self.files = Path(root) / "files"
        self.files.mkdir(parents=True, exist_ok=True)
        path = (Path(root) / "demandiq.db").resolve().as_posix()
        self._saving = Lock()
        self.engine = create_engine(url or f"sqlite:///{path}")
        Base.metadata.create_all(self.engine)  # adds missing tables, never alters existing ones

    def close(self) -> None:
        self.engine.dispose()

    def datasets(self) -> list[Dataset]:
        query = select(Dataset).options(selectinload(Dataset.versions)).order_by(Dataset.name_key)
        with Session(self.engine, expire_on_commit=False) as session:
            return list(session.scalars(query))

    def dataset_by_id(self, dataset_id: int) -> Dataset | None:
        query = select(Dataset).options(selectinload(Dataset.versions))
        with Session(self.engine, expire_on_commit=False) as session:
            return session.scalar(query.where(Dataset.id == dataset_id))

    def dataset(self, name: str) -> Dataset:
        with Session(self.engine, expire_on_commit=False) as session:
            found = self._find(session, name)
            if found is None:
                raise DataValidationError(f"No dataset is called '{name}'")
            return found

    def version(self, name: str, number: int | None = None) -> DatasetVersion:
        """One version, the latest unless a number is given."""
        versions = self.dataset(name).versions
        for version in versions:
            if version.number == (number or versions[-1].number):
                return version
        raise DataValidationError(f"'{name}' has no version {number}")

    def add(
        self,
        name: str,
        path: Path,
        source: str | None = None,
        sheet: str | None = None,
        columns: dict[str, str] | None = None,
        options: Options | None = None,
        file_name: str | None = None,
    ) -> tuple[DatasetVersion, bool]:
        """Prepare a file and save it. Returns the version, and False if it already existed."""
        name = " ".join(name.split())
        if not 1 <= len(name) <= 100:
            raise DataValidationError("A dataset name needs 1 to 100 characters")
        path = Path(path)
        if not path.is_file():
            raise FileNotFoundError(f"File not found: {path}")
        # One at a time, so that a double click cannot save the same file twice.
        with self._saving, Session(self.engine, expire_on_commit=False) as session:
            dataset = self._find(session, name)
            source = self._source(dataset, name, source)
            folder = self.files / uuid4().hex
            folder.mkdir()
            try:
                # Work on the copy, so the saved original is exactly what was cleaned.
                original = folder / f"original{path.suffix.lower()}"
                shutil.copyfile(path, original)
                table = read_table(original, sheet)
                mapping = choose_columns(table, columns or {})
                prepared = prepare(table, mapping, options)
                details = {
                    "file": file_name or path.name,
                    "sheet": table.sheet,
                    "sha256": sha256(original),
                    "label": source,
                }
                latest = dataset.versions[-1] if dataset and dataset.versions else None
                if latest and _same(latest.report, details, prepared.report):
                    shutil.rmtree(folder)
                    return latest, False
                report = write_results(prepared, folder, details)
                if dataset is None:
                    dataset = Dataset(name=name, name_key=name.casefold(), source=source)
                    session.add(dataset)
                version = DatasetVersion(
                    dataset=dataset,
                    number=latest.number + 1 if latest else 1,
                    folder=folder.name,
                    file_name=details["file"],
                    file_sha256=details["sha256"],
                    ready=report["readiness"]["ready"],
                    report=report,
                )
                session.add(version)
                session.commit()
            except BaseException:
                # Only the folder made above. Without its database row nobody could find it.
                shutil.rmtree(folder, ignore_errors=True)
                raise
            return version, True

    def sales(self, version: DatasetVersion) -> pd.DataFrame:
        return pd.read_parquet(self.files / version.folder / "sales.parquet")

    def training_sales(self, version: DatasetVersion) -> pd.DataFrame:
        """Sales of the products that can be forecast. Models must load their data here."""
        if not version.ready:
            failed = [
                check["detail"]
                for check in version.report["readiness"]["checks"]
                if check["status"] == "fail"
            ]
            raise DataValidationError(f"Not ready for forecasting: {'; '.join(failed)}")
        series = pd.read_csv(
            self.files / version.folder / "series.csv",
            encoding="utf-8-sig",
            dtype={"product": str, "store": str},
            keep_default_na=False,
        )
        ready = series.loc[series["status"] == READY, ["product", "store"]]
        return self.sales(version).merge(ready, on=["product", "store"], validate="many_to_one")

    @staticmethod
    def _find(session: Session, name: str) -> Dataset | None:
        key = " ".join(name.split()).casefold()
        query = select(Dataset).options(selectinload(Dataset.versions))
        return session.scalar(query.where(Dataset.name_key == key))

    @staticmethod
    def _source(dataset: Dataset | None, name: str, source: str | None) -> str:
        if source is not None and source not in SOURCES:
            raise DataValidationError(f"Source must be one of {', '.join(SOURCES)}")
        if dataset is None:
            if source is None:
                raise DataValidationError(
                    f"'{name}' is new. Say where it comes from: {', '.join(SOURCES)}"
                )
            return source
        if source not in (None, dataset.source):
            # Mixing real and simulated records under one name would hide which is which.
            raise DataValidationError(
                f"'{dataset.name}' is labelled {dataset.source}. Use another name for {source} data"
            )
        return dataset.source


def _same(saved: dict, details: dict, report: dict) -> bool:
    """Same file, read in the same way with the same rules."""
    return (
        saved["source"]["sha256"] == details["sha256"]
        and saved["source"]["sheet"] == details["sheet"]
        and saved["rules_version"] == RULES_VERSION
        and all(saved[key] == report[key] for key in ("columns", "options"))
    )
