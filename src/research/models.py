import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlmodel import Column, DateTime, Field, Relationship, func

from src.db.base import SQLModel
from src.research.enums import JobStatus, JobType

if TYPE_CHECKING:
    from src.auth.models import User
    from src.competitors.models import Competitor


class Job(SQLModel, table=True):
    """
    A single research run for one competitor — scheduled, on-demand,
    or an alert scan. id is the correlation ID used across LangSmith,
    Sentry, and Structlog for tracing (see docs/EVALUATION.md).
    """

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)

    user_id: uuid.UUID = Field(foreign_key="user.id", index=True, ondelete="CASCADE")
    user: Optional["User"] = Relationship(back_populates="jobs")

    competitor_id: uuid.UUID = Field(
        foreign_key="competitor.id", index=True, ondelete="CASCADE"
    )
    competitor: Optional["Competitor"] = Relationship(back_populates="jobs")

    job_type: JobType = Field(default=JobType.scheduled)
    status: JobStatus = Field(
        default=JobStatus.pending
    )  # "pending" | "running" | "completed" | "failed"
    queue_message_id: str | None = None  # QStash message that runs this job
    started_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),  # type: ignore[call-overload]
    )
    completed_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),  # type: ignore[call-overload]
    )
    created_at: datetime | None = Field(
        default=None,
        sa_column=Column(
            DateTime(timezone=True),
            server_default=func.now(),
            nullable=False,
        ),
    )
