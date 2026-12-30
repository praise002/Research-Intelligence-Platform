"""A user's rights over their data (R-OPS-7): export it and delete it."""

from datetime import UTC, datetime

from sqlmodel.ext.asyncio.session import AsyncSession

from src.alerts.schemas import AlertRead
from src.audit.enums import UserAction
from src.audit.recorder import record_user_action
from src.auth.redis import RedisService
from src.auth.service import AuthService
from src.competitors.schemas import CompetitorRead
from src.custom_logging import get_logger
from src.exceptions import NotFound
from src.privacy.pipes import erase_after
from src.privacy.repository import AccountRepository
from src.privacy.schemas import AccountExport, DeletionRead, ProfileExport
from src.products.schemas import ProductRead
from src.reports.schemas import ReportRead
from src.research.schemas import JobStatusRead
from src.schedule.schemas import ScheduleRead

log = get_logger(__name__)


class AccountService:
    def __init__(self, repo: AccountRepository | None = None) -> None:
        self.repo = repo or AccountRepository()

    async def export(self, user_id: int, session: AsyncSession) -> AccountExport:
        user = await self.repo.get_user(user_id, session)
        if user is None:
            raise NotFound("Profile not found")
        schedule = await self.repo.get_schedule(user_id, session)
        products = await self.repo.list_products(user_id, session)
        competitors = await self.repo.list_competitors(user_id, session)
        jobs = await self.repo.list_jobs(user_id, session)
        reports = await self.repo.list_reports(user_id, session)
        alerts = await self.repo.list_alerts(user_id, session)
        data = AccountExport(
            exported_at=datetime.now(UTC),
            profile=ProfileExport.model_validate(user, from_attributes=True),
            schedule=schedule and ScheduleRead.model_validate(schedule),
            products=[ProductRead.model_validate(row) for row in products],
            competitors=[CompetitorRead.model_validate(row) for row in competitors],
            jobs=[JobStatusRead.model_validate(row) for row in jobs],
            reports=[ReportRead.model_validate(row) for row in reports],
            alerts=[AlertRead.model_validate(row) for row in alerts],
        )
        await record_user_action(session, user_id, UserAction.exported, user)
        await session.commit()
        return data

    async def request_deletion(
        self, user_id: int, redis: RedisService, session: AsyncSession
    ) -> DeletionRead:
        """
        Disables the account and stops its work at once; retention erases it
        after the grace period, unless the user signs in again first.
        """
        user = await self.repo.lock_user(user_id, session)
        if user is None:
            raise NotFound("Profile not found")
        now = datetime.now(UTC)
        user.is_active = False
        user.deletion_requested_at = now
        session.add(user)
        await self.repo.stop_work(user_id, now, session)
        await record_user_action(session, user_id, UserAction.deletion_requested, user)
        await session.commit()
        await AuthService().revoke_all_tokens(str(user.uuid), redis)
        log.info("privacy.deletion.requested", user_id=str(user.uuid))
        return DeletionRead(deletion_requested_at=now, erase_after=erase_after(now))
