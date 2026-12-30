from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.competitors.schemas import CompetitorSummary
from src.reports.enums import DeliveryStatus, ReportStatus
from src.schemas import PageParams, PublicId


class ReportListParams(PageParams):
    """GET /reports: a page of the list, or of a search."""

    q: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        description=(
            'Words to find in the report text. Supports "exact phrases", '
            "`or` and `-word`."
        ),
    )

    @field_validator("q", mode="before")
    @classmethod
    def clean_query(cls, value: object) -> object:
        if isinstance(value, str):  # the database refuses NUL
            return value.replace("\x00", " ").strip()
        return value


class FeedbackCreate(BaseModel):
    """POST /reports/{id}/feedback"""

    rating: int = Field(ge=1, le=5, strict=True, description="Stars, 1 to 5")
    comment: str | None = Field(default=None, max_length=2000)

    @field_validator("comment", mode="before")
    @classmethod
    def clean_comment(cls, value: object) -> object:
        """A blank comment is no comment."""
        if not isinstance(value, str):
            return value
        # The database refuses NUL and unpaired surrogates.
        storable = value.replace("\x00", "").encode("utf-8", "ignore").decode()
        return storable.strip() or None


class FeedbackRead(BaseModel):
    """GET /reports/{id}/feedback — embedded inside ReportRead."""

    id: PublicId
    rating: int
    comment: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ResendRead(BaseModel):
    """POST /reports/{id}/resend"""

    id: PublicId
    delivery_status: DeliveryStatus

    model_config = ConfigDict(from_attributes=True)


class ReportSummary(BaseModel):
    """GET /reports (list) — no markdown content."""

    id: PublicId
    status: ReportStatus
    sources_count: int
    created_at: datetime
    delivered_at: datetime | None
    delivery_status: DeliveryStatus
    competitor: CompetitorSummary

    model_config = ConfigDict(from_attributes=True)


class ReportRead(BaseModel):
    """GET /reports/{id} — full report with markdown + embedded feedback."""

    id: PublicId
    status: ReportStatus
    sources_count: int
    content: str
    created_at: datetime
    delivered_at: datetime | None
    delivery_status: DeliveryStatus
    competitor: CompetitorSummary
    feedback: FeedbackRead | None

    model_config = ConfigDict(from_attributes=True)
