"""The one place that gives SQLModel its shared, name-conventioned metadata."""

from sqlmodel import SQLModel

from src.db.db_naming import metadata

SQLModel.metadata = metadata

__all__ = ["SQLModel"]
