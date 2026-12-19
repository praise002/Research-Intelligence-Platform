"""
Keys (spec 012): rows are joined and filtered on an integer `id` that never
leaves the database. Everything outside sees the `uuid`.
"""

from uuid import UUID, uuid4

from sqlalchemy import BigInteger, select
from sqlalchemy.orm import column_property
from sqlmodel import Field

from src.db.base import SQLModel


class Keyed(SQLModel):
    """For a table whose records are named outside the database."""

    id: int | None = Field(
        default=None,
        primary_key=True,
        sa_type=BigInteger,  # type: ignore[call-overload]
    )
    uuid: UUID = Field(
        default_factory=uuid4, unique=True, sa_column_kwargs={"default": uuid4}
    )


def public_id_of(parent: type, child: type, foreign_key: str) -> column_property:
    """A read-only attribute holding the uuid of the row a foreign key names."""
    # Core columns: touching mapped attributes would set the mappers up too early.
    parents = parent.__table__  # type: ignore[attr-defined]
    column = child.__table__.c[foreign_key]  # type: ignore[attr-defined]
    return column_property(
        select(parents.c.uuid)
        .where(parents.c.id == column)
        .correlate_except(parents)
        .scalar_subquery()
    )
