"""What admins see of other users' records."""

from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from src.admin.enums import ReviewReason, UserStatus
from src.auth.enums import UserPlan
from src.competitors.schemas import CompetitorSummary
from src.schedule.enums import ScheduleStatus
from src.schemas import PageParams

# Postgres refuses the null character.
NO_NUL = r"^[^\x00]*$"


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


class UserFilters(PageParams):
    search: str | None = Field(default=None, max_length=255, pattern=NO_NUL)
    status: UserStatus | None = None


class UserCostFilters(PageParams):
    month: str = Field(pattern=r"^20\d{2}-(0[1-9]|1[0-2])$", examples=["2026-12"])


class ReasonRequest(BaseModel):
    """Why an admin is acting on an account."""

    reason: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=500, pattern=NO_NUL
        ),
    ]


class PlanRequest(BaseModel):
    plan: UserPlan


class AdminUserSummary(BaseModel):
    id: UUID
    first_name: str
    last_name: str
    email: str
    plan: UserPlan
    is_email_verified: bool
    status: UserStatus
    admin_reason: str | None
    created_at: datetime
    disabled_at: datetime | None
    deletion_requested_at: datetime | None
    erase_after: datetime | None


class AdminUserDetail(AdminUserSummary):
    """GET /admin/users/{user_id}"""

    company: str | None
    sign_in_methods: list[str]
    updated_at: datetime
    schedule_status: ScheduleStatus | None
    competitors: int
    jobs: int
    reports: int
    model_cost_usd: float  # of the jobs still kept


class _UsageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    model_calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: float
    unpriced_calls: int  # not included in cost_usd
    search_calls: int
    firecrawl_credits: int


class MonthlyCostRead(_UsageRead):
    month: date  # its first day


class UserCostRead(_UsageRead):
    user_id: UUID
    email: str
