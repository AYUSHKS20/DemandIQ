"""What the dataset endpoints return."""

from datetime import UTC, datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel


def _utc(value: datetime) -> datetime:
    """SQLite forgets the time zone. Every time is stored in UTC."""
    return value if value.tzinfo else value.replace(tzinfo=UTC)


Utc = Annotated[datetime, AfterValidator(_utc)]


class Field(BaseModel):
    key: str
    label: str
    required: bool
    column: str | None  # suggested column in the file


class Preview(BaseModel):
    file: str
    sheet: str | None
    sheets: list[str]
    header_row: int
    total_rows: int
    columns: list[str]
    row_numbers: list[int]
    rows: list[list[str]]
    fields: list[Field]
    notes: list[str]


class Version(BaseModel):
    number: int
    created_at: Utc
    file: str
    ready: bool
    rows: int
    products: int
    stores: int
    first_date: str
    last_date: str
    quality: int


class Dataset(BaseModel):
    id: int
    name: str
    source: str
    versions: list[Version]  # oldest first


class Saved(BaseModel):
    dataset: Dataset
    version: int
    created: bool  # False when the same file was already saved


class Validation(BaseModel):
    dataset_id: int
    version: int
    report: dict
