"""What a superuser may see of a user, and do to their account (spec 010)."""

import uuid
from datetime import UTC, date, datetime

from sqlmodel.ext.asyncio.session import AsyncSession

from src.admin.enums import UserStatus
from src.admin.exceptions import UserStateConflict
from src.admin.mappers import to_user_detail, user_status
from src.admin.models import AdminUser
from src.admin.schemas import AdminUserDetail
from src.admin.users_repository import AdminUserRepository
from src.audit.enums import AdminAction
from src.audit.recorder import ClientInfo, record_admin_action
from src.auth.enums import UserPlan
from src.auth.models import User
from src.auth.password_service import EmailedCode, PasswordService
from src.auth.redis import RedisService
from src.auth.service import AuthService
from src.competitors.models import Competitor
from src.costs.models import MonthlyUsage
from src.custom_logging import get_logger
from src.exceptions import NotFound, RateLimitExceeded, ServiceError
from src.privacy.repository import AccountRepository
from src.providers.redis_client import RedisClient
from src.reports.models import Report
from src.research.models import Job
from src.research.pipes import daily_limit_key

log = get_logger(__name__)


class AdminUserService:
    def __init__(
        self,
        repo: AdminUserRepository | None = None,
        account_repo: AccountRepository | None = None,
        auth: AuthService | None = None,
        passwords: PasswordService | None = None,
    ) -> None:
        self.repo = repo or AdminUserRepository()
        self.account_repo = account_repo or AccountRepository()
        self.auth = auth or AuthService()
        self.passwords = passwords or PasswordService()

    async def list_users(
        self,
        search: str | None,
        status: UserStatus | None,
        limit: int,
        offset: int,
        session: AsyncSession,
    ) -> tuple[list[User], int]:
        items = await self.repo.list_users(search, status, limit, offset, session)
        total = await self.repo.count_users(search, status, session)
        return items, total

    async def get_user(
        self, user_id: uuid.UUID, session: AsyncSession
    ) -> AdminUserDetail:
        user = await self.account_repo.get_user_by_uuid(user_id, session)
        if user is None:
            raise NotFound("User not found")
        schedule = await self.account_repo.get_schedule(user.id, session)
        return to_user_detail(
            user,
            schedule_status=schedule.status if schedule else None,
            competitors=await self.repo.count_owned(Competitor, user.id, session),
            jobs=await self.repo.count_owned(Job, user.id, session),
            reports=await self.repo.count_owned(Report, user.id, session),
            model_cost_usd=await self.repo.job_cost(user.id, session),
        )

    async def disable(
        self,
        user_id: uuid.UUID,
        reason: str,
        admin: AdminUser,
        client: ClientInfo,
        redis: RedisService,
        session: AsyncSession,
    ) -> User:
        """Stops the account and its work. Nothing is deleted (R-ADM-1)."""
        user = await self._lock(user_id, session)
        if user.disabled_at:
            raise UserStateConflict("The account is already disabled")
        now = datetime.now(UTC)
        user.disabled_at = now
        user.admin_reason = reason
        user.is_active = False
        session.add(user)
        await self.account_repo.stop_work(user.id, now, session)
        await self._record(admin, AdminAction.user_disabled, client, user, session)
        await self.auth.revoke_all_tokens(str(user.uuid), redis)
        return user

    async def enable(
        self,
        user_id: uuid.UUID,
        admin: AdminUser,
        client: ClientInfo,
        redis: RedisService,
        session: AsyncSession,
    ) -> User:
        """The schedule stays paused, and a waiting deletion stays (R-ADM-3)."""
        user = await self._lock(user_id, session)
        if user_status(user) != UserStatus.disabled:
            raise UserStateConflict("The account is not disabled")
        user.disabled_at = None
        user.admin_reason = None
        user.is_active = user.deletion_requested_at is None
        session.add(user)
        # A sign-in that raced the disable must not come back to life. Before the
        # commit, so a failure here leaves the account disabled.
        await self.auth.revoke_all_tokens(str(user.uuid), redis)
        await self._record(admin, AdminAction.user_enabled, client, user, session)
        return user

    async def revoke_sessions(
        self,
        user_id: uuid.UUID,
        admin: AdminUser,
        client: ClientInfo,
        redis: RedisService,
        session: AsyncSession,
    ) -> None:
        user = await self._lock(user_id, session)
        await self.auth.revoke_all_tokens(str(user.uuid), redis)
        await self._record(
            admin, AdminAction.user_sessions_revoked, client, user, session
        )

    async def send_password_reset(
        self,
        user_id: uuid.UUID,
        admin: AdminUser,
        client: ClientInfo,
        redis: RedisService,
        session: AsyncSession,
    ) -> EmailedCode:
        """The code goes to the user's inbox; the admin never sees it (R-ADM-6)."""
        user = await self._lock(user_id, session)
        if not user.is_email_verified:
            raise UserStateConflict("The email address is not verified")
        if not user.is_active:
            raise UserStateConflict("The account is not active")
        sent = await self.passwords.reset_code_for(user, redis)
        if sent is None:
            raise RateLimitExceeded("A code was sent too recently. Try again later")
        await self._record(
            admin, AdminAction.user_password_reset_sent, client, user, session
        )
        return sent

    async def request_deletion(
        self,
        user_id: uuid.UUID,
        reason: str,
        admin: AdminUser,
        client: ClientInfo,
        redis: RedisService,
        session: AsyncSession,
    ) -> User:
        """The same 30-day deletion as the user's own request (R-ADM-5)."""
        user = await self._lock(user_id, session)
        if user.deletion_requested_at:
            raise UserStateConflict("The account is already waiting to be deleted")
        now = datetime.now(UTC)
        user.is_active = False
        user.deletion_requested_at = now
        user.admin_reason = reason
        session.add(user)
        await self.account_repo.stop_work(user.id, now, session)
        await self._record(
            admin, AdminAction.user_deletion_requested, client, user, session
        )
        await self.auth.revoke_all_tokens(str(user.uuid), redis)
        return user

    async def cancel_deletion(
        self,
        user_id: uuid.UUID,
        admin: AdminUser,
        client: ClientInfo,
        session: AsyncSession,
    ) -> User:
        """A disabled account stays disabled, with its reason (R-ADM-11)."""
        user = await self._lock(user_id, session)
        if not user.deletion_requested_at:
            raise UserStateConflict("The account is not waiting to be deleted")
        user.deletion_requested_at = None
        if not user.disabled_at:
            user.is_active = True
            user.admin_reason = None
        session.add(user)
        await self._record(
            admin, AdminAction.user_deletion_cancelled, client, user, session
        )
        return user

    async def set_plan(
        self,
        user_id: uuid.UUID,
        plan: UserPlan,
        admin: AdminUser,
        client: ClientInfo,
        session: AsyncSession,
    ) -> User:
        user = await self._lock(user_id, session)
        if user.plan == plan:
            raise UserStateConflict("The account already has this plan")
        user.plan = plan
        session.add(user)
        await self._record(
            admin, AdminAction.user_plan_changed, client, user, session, ["plan"]
        )
        return user

    async def reset_runs(
        self,
        user_id: uuid.UUID,
        admin: AdminUser,
        client: ClientInfo,
        redis: RedisClient,
        session: AsyncSession,
    ) -> None:
        user = await self._lock(user_id, session)
        if not await redis.delete(daily_limit_key(user.uuid)):
            raise ServiceError("The run count could not be reset")
        await self._record(admin, AdminAction.user_runs_reset, client, user, session)

    async def list_monthly_costs(
        self, limit: int, offset: int, session: AsyncSession
    ) -> tuple[list[MonthlyUsage], int]:
        items = await self.repo.list_months(limit, offset, session)
        return items, await self.repo.count_months(session)

    async def list_user_costs(
        self, month: date, limit: int, offset: int, session: AsyncSession
    ) -> tuple[list[dict], int]:
        """Counted by when each job was created, from the jobs still kept."""
        start = datetime(month.year, month.month, 1, tzinfo=UTC)
        end = start.replace(
            year=start.year + start.month // 12, month=start.month % 12 + 1
        )
        items = await self.repo.list_user_costs(start, end, limit, offset, session)
        return items, await self.repo.count_user_costs(start, end, session)

    async def _lock(self, user_id: uuid.UUID, session: AsyncSession) -> User:
        """Held to the commit, so account changes take turns."""
        user = await self.account_repo.lock_user_by_uuid(user_id, session)
        if user is None:
            raise NotFound("User not found")
        return user

    async def _record(
        self,
        admin: AdminUser,
        action: AdminAction,
        client: ClientInfo,
        user: User,
        session: AsyncSession,
        changed: list[str] | None = None,
    ) -> None:
        """One audit row, committed with the change (R-ADM-8)."""
        await record_admin_action(
            session, admin.id, action, client, user, changed or []
        )
        await session.commit()
        await session.refresh(user)
        log.info(action.value, admin_id=str(admin.uuid), user_id=str(user.uuid))
