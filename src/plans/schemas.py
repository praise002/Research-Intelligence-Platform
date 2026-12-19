from datetime import datetime

from pydantic import BaseModel

from src.auth.enums import UserPlan


class UsageRead(BaseModel):
    """GET /profile/usage"""

    plan: UserPlan
    competitors_used: int
    competitors_allowed: int
    runs_used: int
    runs_allowed: int
    runs_remaining: int
    resets_at: datetime | None  # null until the day's first run
