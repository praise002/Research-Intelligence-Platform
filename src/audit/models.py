"""
Who did what, and when. Both tables are append-only: a database trigger, added by
the migration, refuses changes. Actors and targets are not foreign keys, so a row
outlives what it names.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.dialects.postgresql import ARRAY
from sqlmodel import Field

from src.db.base import SQLModel


class _AuditEntry(SQLModel):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    actor_id: uuid.UUID | None = Field(default=None, index=True)
    # Blanked when the account is erased.
    actor_email: str | None = Field(default=None, max_length=255)
    action: str = Field(max_length=50)
    target_type: str | None = Field(default=None, max_length=50)
    target_id: uuid.UUID | None = Field(default=None)
    changed_fields: list[str] = Field(
        default_factory=list,
        sa_type=ARRAY(String),  # type: ignore[call-overload]
        sa_column_kwargs={"server_default": "{}"},
    )
    created_at: datetime | None = Field(
        default=None,
        index=True,
        sa_type=DateTime(timezone=True),  # type: ignore[call-overload]
        sa_column_kwargs={
            "server_default": func.clock_timestamp(),
            "nullable": False,
        },
    )


class AuditLog(_AuditEntry, table=True):
    """What users did."""

    __tablename__ = "audit_log"


class AdminAuditLog(_AuditEntry, table=True):
    """What admins did."""

    __tablename__ = "admin_audit_log"

    ip: str | None = Field(default=None, max_length=45)
    user_agent: str | None = Field(default=None, max_length=255)
