"""Query parameters and rows of the audit log routes."""

from datetime import UTC, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.audit.enums import AdminAction, UserAction
from src.schemas import PageParams, PublicId


class AuditFilters(PageParams):
    """All filters given must match. `from` and `to` bound `created_at`."""

    model_config = ConfigDict(extra="forbid")

    actor_id: UUID | None = None
    actor_email: str | None = Field(default=None, max_length=255)
    action: list[str] | None = None
    target_type: str | None = Field(default=None, max_length=50)
    target_id: UUID | None = None
    created_from: datetime | None = Field(default=None, alias="from")
    created_to: datetime | None = Field(default=None, alias="to")

    @field_validator("created_from", "created_to")
    @classmethod
    def assume_utc(cls, value: datetime | None) -> datetime | None:
        """A time given without a zone is UTC, not the server's local time."""
        if value and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


class UserAuditFilters(AuditFilters):
    action: list[UserAction] | None = None  # type: ignore[assignment]


class AdminAuditFilters(AuditFilters):
    action: list[AdminAction] | None = None  # type: ignore[assignment]


class AuditEntryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: PublicId
    actor_id: UUID | None
    actor_email: str | None
    action: str
    target_type: str | None
    target_id: UUID | None
    changed_fields: list[str]
    created_at: datetime


class AdminAuditEntryRead(AuditEntryRead):
    ip: str | None
    user_agent: str | None
