from datetime import datetime

from pydantic import BaseModel

from src.auth.enums import UserPlan


class UsageRead(BaseModel):
    """GET /profile/usage"""

    plan: UserPlan
    products_used: int
    products_allowed: int
    competitors_used: int
    competitors_allowed: int
    runs_used: int
    runs_allowed: int
    runs_remaining: int
    resets_at: datetime | None  # null until the day's first run
