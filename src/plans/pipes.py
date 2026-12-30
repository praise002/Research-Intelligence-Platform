"""What each plan allows (spec 011)."""

from dataclasses import dataclass

from src.auth.enums import UserPlan
from src.config import settings


@dataclass(frozen=True)
class PlanLimits:
    products: int
    competitors: int
    runs_per_day: int


def limits_for(plan: UserPlan) -> PlanLimits:
    if plan == UserPlan.paid:
        return PlanLimits(
            settings.PAID_PRODUCTS,
            settings.PAID_COMPETITORS,
            settings.PAID_RUNS_PER_DAY,
        )
    return PlanLimits(
        settings.FREE_PRODUCTS, settings.FREE_COMPETITORS, settings.FREE_RUNS_PER_DAY
    )
