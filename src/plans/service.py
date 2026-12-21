"""What a user has used of their plan."""

from datetime import UTC, datetime, timedelta

from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.models import User
from src.competitors.repository import CompetitorRepository
from src.plans.pipes import limits_for
from src.plans.schemas import UsageRead
from src.products.repository import ProductRepository
from src.providers.redis_client import RedisClient
from src.research.pipes import daily_limit_key


class PlanService:
    def __init__(
        self,
        competitor_repo: CompetitorRepository | None = None,
        product_repo: ProductRepository | None = None,
    ) -> None:
        self.competitor_repo = competitor_repo or CompetitorRepository()
        self.product_repo = product_repo or ProductRepository()

    async def usage(
        self, user: User, redis: RedisClient, session: AsyncSession
    ) -> UsageRead:
        limits = limits_for(user.plan)
        # Raises if Redis is down: a full allowance is never made up (R-LIM-5).
        count, seconds = await redis.counter(daily_limit_key(user.uuid))
        used = max(count, 0)
        return UsageRead(
            plan=user.plan,
            products_used=await self.product_repo.count_by_user(user.id, session),
            products_allowed=limits.products,
            competitors_used=await self.competitor_repo.count_by_user(user.id, session),
            competitors_allowed=limits.competitors,
            runs_used=used,
            runs_allowed=limits.runs_per_day,
            runs_remaining=max(limits.runs_per_day - used, 0),
            resets_at=datetime.now(UTC) + timedelta(seconds=seconds)
            if seconds > 0
            else None,
        )
