import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Column, DateTime, Field, Relationship, func

from src.db.base import SQLModel
from src.research.enums import JobStatus, JobType

if TYPE_CHECKING:
    from src.auth.models import User
    from src.competitors.models import Competitor

EMBEDDING_DIMENSIONS = 1536  # text-embedding-3-small; changing it needs a migration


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
    # Totals over every attempt of every step (R-OPS-5).
    model_calls: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    input_tokens: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    output_tokens: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    cost_usd: float = Field(default=0, sa_column_kwargs={"server_default": "0"})
    unpriced_calls: int = Field(  # not included in cost_usd
        default=0, sa_column_kwargs={"server_default": "0"}
    )
    search_calls: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    firecrawl_credits: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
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


class JobCheckpoint(SQLModel, table=True):
    """
    Where an unfinished research job stands (R-JOB-4, 5). It exists only while
    the job is pending or running.
    """

    job_id: uuid.UUID = Field(
        foreign_key="job.id", primary_key=True, ondelete="CASCADE"
    )
    step: str  # the next step to run, a ResearchStep
    sequence: int = 0  # how many steps have finished
    state: dict = Field(sa_column=Column(JSONB, nullable=False))
    published: bool = False  # the queue holds the message for this sequence
    # A scheduled job's first message waits until then (staggered groups).
    release_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),  # type: ignore[call-overload]
    )
    attempts: int = 0  # deliveries that started this step
    # One delivery at a time runs a step; a killed one gives it up on expiry.
    lease_token: uuid.UUID | None = None
    lease_until: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),  # type: ignore[call-overload]
    )


class SourceEmbedding(SQLModel, table=True):
    """
    One source kept by a run, so near-identical ones count once (R-PIP-6).
    Only needed while the run lasts; old rows are removed by the next runs.
    """

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    run_id: uuid.UUID = Field(index=True)  # the job id; not every run has a Job
    url: str
    embedding: list[float] = Field(
        sa_column=Column(Vector(EMBEDDING_DIMENSIONS), nullable=False)
    )
    created_at: datetime | None = Field(
        default=None,
        sa_column=Column(
            DateTime(timezone=True), server_default=func.now(), nullable=False
        ),
    )


class QueryCacheEntry(SQLModel, table=True):
    """Search results kept so a similar query for the same competitor is free."""

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    scope: str = Field(index=True)  # the competitor the query was about
    params: str  # date range and result count, which must match exactly
    query: str
    embedding: list[float] = Field(
        sa_column=Column(Vector(EMBEDDING_DIMENSIONS), nullable=False)
    )
    results: list = Field(sa_column=Column(JSONB, nullable=False))
    created_at: datetime | None = Field(
        default=None,
        sa_column=Column(
            DateTime(timezone=True), server_default=func.now(), nullable=False
        ),
    )
