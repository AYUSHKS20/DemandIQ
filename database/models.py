"""Database tables. SQLite on a developer's PC, PostgreSQL once the API is hosted."""

from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, Engine, ForeignKey, String, UniqueConstraint, event
from sqlalchemy import create_engine as _create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Dataset(Base):
    """A business's data under one name. Its content lives in versions."""

    __tablename__ = "datasets"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    # Lower-case name, so that "Shop" and "shop" cannot become two datasets.
    name_key: Mapped[str] = mapped_column(String(200), unique=True)
    source: Mapped[str] = mapped_column(String(20))  # business, demo or public
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    versions: Mapped[list["DatasetVersion"]] = relationship(
        back_populates="dataset", order_by="DatasetVersion.number"
    )


class DatasetVersion(Base):
    """One prepared file. Never changed after it is saved."""

    __tablename__ = "dataset_versions"
    __table_args__ = (UniqueConstraint("dataset_id", "number"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey("datasets.id"), index=True)
    number: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    folder: Mapped[str] = mapped_column(String(64), unique=True)
    file_name: Mapped[str] = mapped_column(String(255))
    file_sha256: Mapped[str] = mapped_column(String(64))
    ready: Mapped[bool]
    report: Mapped[dict] = mapped_column(JSON)
    # Loaded together, because a version is used after its database session has closed.
    dataset: Mapped[Dataset] = relationship(back_populates="versions", lazy="joined")


def create_engine(url: str) -> Engine:
    engine = _create_engine(url)
    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def _enforce_links(connection, _record):
            connection.execute("PRAGMA foreign_keys=ON")

    return engine
