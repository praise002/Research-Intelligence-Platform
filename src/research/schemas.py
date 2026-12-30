from datetime import UTC, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator

from src.competitors.schemas import CompetitorSummary
from src.research.enums import JobStatus, JobType
from src.schemas import PageParams, PublicCompetitorId, PublicId, PublicUserId


class ResearchTriggerCreate(BaseModel):
    """POST /research/trigger — on-demand report for one competitor."""

    competitor_id: UUID


class ResearchTriggerResponse(BaseModel):
    """The job created by POST /research/trigger."""

    job_id: UUID
    status: JobStatus


class JobStatusRead(BaseModel):
    """A user's view of their own job."""

    id: PublicId
    competitor_id: PublicCompetitorId
    job_type: JobType
    status: JobStatus
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class JobFilterParams(PageParams):
    """
    Query parameters for GET /admin/logs. The filters are optional and all of
    them must match. The dates bound `created_at` and are inclusive.
    """

    status: JobStatus | None = None
    job_type: JobType | None = None
    competitor_id: UUID | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None

    @field_validator("date_from", "date_to")
    @classmethod
    def assume_utc(cls, value: datetime | None) -> datetime | None:
        """A time given without a zone is UTC, not the server's local time."""
        if value and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


class JobRead(BaseModel):
    """GET /admin/logs — admin only."""

    id: PublicId
    job_type: JobType
    status: JobStatus
    queue_message_id: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    competitor: CompetitorSummary
    user_id: PublicUserId
    model_calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: float
    unpriced_calls: int  # not included in cost_usd
    search_calls: int
    firecrawl_credits: int

    model_config = ConfigDict(from_attributes=True)
