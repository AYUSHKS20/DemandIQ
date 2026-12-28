"""Preview, save and read business datasets."""

import json
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse

from api.schemas import datasets as schemas
from database import models
from src.preprocessing.cleaning import DataValidationError
from src.workspace.columns import FIELDS, suggest_columns
from src.workspace.prepare import Options
from src.workspace.reader import read_table
from src.workspace.store import Store

router = APIRouter(prefix="/datasets", tags=["datasets"])
PREVIEW_ROWS = 10
DOWNLOADS = {"set_aside", "changes", "gaps", "series"}


def _store(request: Request) -> Store:
    return request.app.state.store


@contextmanager
def _received(file: UploadFile) -> Iterator[Path]:
    """The uploaded file on disk, removed afterwards. Its own name is never used as a path."""
    suffix = Path(file.filename or "").suffix.lower()
    if not suffix.removeprefix(".").isalnum():
        raise DataValidationError("The file needs a name ending in .csv or .xlsx")
    with tempfile.TemporaryDirectory(prefix="demandiq-") as folder:
        path = Path(folder) / f"upload{suffix}"
        with path.open("wb") as target:
            shutil.copyfileobj(file.file, target)
        yield path


def _file_name(file: UploadFile) -> str:
    return (file.filename or "upload").replace("\\", "/").rsplit("/", 1)[-1][:255]


def _dataset(dataset: models.Dataset) -> schemas.Dataset:
    return schemas.Dataset(
        id=dataset.id,
        name=dataset.name,
        source=dataset.source,
        versions=[
            schemas.Version(
                number=version.number,
                created_at=version.created_at,
                file=version.file_name,
                ready=version.ready,
                rows=version.report["rows"]["written"],
                products=version.report["products"],
                stores=version.report["stores"],
                first_date=version.report["from"],
                last_date=version.report["to"],
                quality=version.report["quality"]["score"],
            )
            for version in dataset.versions
        ],
    )


def _find(request: Request, dataset_id: int, number: int | None = None) -> models.DatasetVersion:
    dataset = _store(request).dataset_by_id(dataset_id)
    if dataset is None:
        raise HTTPException(404, "This dataset does not exist")
    for version in reversed(dataset.versions):
        if number is None or version.number == number:
            return version
    raise HTTPException(404, f"'{dataset.name}' has no version {number}")


def _columns(text: str) -> dict[str, str]:
    try:
        columns = json.loads(text)
    except json.JSONDecodeError as error:
        raise DataValidationError("The column choices are not valid JSON") from error
    if not isinstance(columns, dict) or not all(isinstance(v, str) for v in columns.values()):
        raise DataValidationError("The column choices must map each field to a column name")
    return columns


@router.post("/preview")
def preview(file: UploadFile, sheet: Annotated[str | None, Form()] = None) -> schemas.Preview:
    """Read a file and suggest its columns. Nothing is saved."""
    with _received(file) as path:
        table = read_table(path, sheet or None)
    suggested = suggest_columns(table.frame)
    head = table.frame.head(PREVIEW_ROWS)
    return schemas.Preview(
        file=_file_name(file),
        sheet=table.sheet,
        sheets=table.sheets,
        header_row=table.header_row,
        total_rows=len(table.frame),
        columns=list(table.frame.columns),
        row_numbers=head.index.tolist(),
        rows=head.to_numpy().tolist(),
        fields=[
            schemas.Field(
                key=key, label=field.label, required=field.required, column=suggested.get(key)
            )
            for key, field in FIELDS.items()
        ],
        notes=table.notes,
    )


@router.post("/upload", status_code=201)
def upload(
    request: Request,
    response: Response,
    file: UploadFile,
    name: Annotated[str, Form()],
    source: Annotated[Literal["business", "demo", "public"] | None, Form()] = None,
    sheet: Annotated[str | None, Form()] = None,
    columns: Annotated[str, Form(description="JSON: field to column name")] = "{}",
    date_order: Annotated[Literal["auto", "dmy", "mdy"], Form()] = "auto",
    repeated_rows: Annotated[Literal["ask", "combine", "set_aside"], Form()] = "ask",
    missing_periods: Annotated[Literal["keep", "zero"], Form()] = "keep",
    outliers: Annotated[Literal["flag", "set_aside"], Form()] = "flag",
) -> schemas.Saved:
    """Clean a file and save it as a new version. The same file twice is saved once."""
    store = _store(request)
    with _received(file) as path:
        version, created = store.add(
            name,
            path,
            source=source,
            sheet=sheet or None,
            columns=_columns(columns),
            options=Options(date_order, repeated_rows, missing_periods, outliers),
            file_name=_file_name(file),
        )
    if not created:
        response.status_code = 200
    dataset = store.dataset_by_id(version.dataset_id)
    return schemas.Saved(dataset=_dataset(dataset), version=version.number, created=created)


@router.get("")
def list_datasets(request: Request) -> list[schemas.Dataset]:
    return [_dataset(dataset) for dataset in _store(request).datasets()]


@router.get("/{dataset_id}/validation")
def validation(request: Request, dataset_id: int, version: int | None = None) -> schemas.Validation:
    """The quality report of one version, the latest unless a number is given."""
    found = _find(request, dataset_id, version)
    return schemas.Validation(dataset_id=dataset_id, version=found.number, report=found.report)


@router.get("/{dataset_id}/versions/{number}/{table}.csv")
def download(request: Request, dataset_id: int, number: int, table: str) -> FileResponse:
    """The full list of rows set aside, changes, gaps or products."""
    if table not in DOWNLOADS:
        raise HTTPException(404, f"Choose one of {', '.join(sorted(DOWNLOADS))}")
    version = _find(request, dataset_id, number)
    path = _store(request).files / version.folder / f"{table}.csv"
    return FileResponse(path, media_type="text/csv", filename=f"{table}-version-{number}.csv")
