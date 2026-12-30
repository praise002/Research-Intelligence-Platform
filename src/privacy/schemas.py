"""The shapes of an export and of a deletion request."""

from datetime import datetime

from pydantic import BaseModel

from src.alerts.schemas import AlertRead
from src.competitors.schemas import CompetitorRead
from src.products.schemas import ProductRead
from src.profile.schemas import ProfileResponse
from src.reports.schemas import ReportRead
from src.research.schemas import JobStatusRead
from src.schedule.schemas import ScheduleRead


class ProfileExport(ProfileResponse):
    is_email_verified: bool
    auth_provider: str | None
    google_id: str | None
    is_active: bool
    updated_at: datetime


class AccountExport(BaseModel):
    """
    GET /profile/export: what a user's account holds, in the shapes the other
    routes show it. Internal scores and costs are in no response to users.
    """

    exported_at: datetime
    profile: ProfileExport
    schedule: ScheduleRead | None  # null if none was ever saved
    products: list[ProductRead]
    competitors: list[CompetitorRead]
    jobs: list[JobStatusRead]
    reports: list[ReportRead]  # each with its rating
    alerts: list[AlertRead]


class DeletionRead(BaseModel):
    """DELETE /profile"""

    deletion_requested_at: datetime
    erase_after: datetime  # signing in before then restores the account
