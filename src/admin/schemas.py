"""What admins see of other users' records."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from src.admin.enums import ReviewReason
from src.competitors.schemas import CompetitorSummary


class ReviewReportSummary(BaseModel):
    """GET /admin/reports/review: why a report is listed, without its text."""

    id: UUID
    job_id: UUID | None  # finds the run in the logs and in LangSmith
    user_id: UUID
    competitor: CompetitorSummary
    reasons: list[ReviewReason]
    rating: int | None
    comment: str | None
    sources_count: int
    created_at: datetime


class ReviewReportRead(ReviewReportSummary):
    """GET /admin/reports/review/{report_id}"""

    content: str
