"""
The daily cleanup (R-OPS-6, R-OPS-7): removes what has expired and erases the
accounts whose grace period is over. Safe to repeat.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlmodel.ext.asyncio.session import AsyncSession

from src.audit.repository import AuditRepository
from src.auth.redis import RedisService
from src.auth.service import AuthService
from src.config import settings
from src.custom_logging import get_logger
from src.privacy.pipes import AUDIT_RETENTION_MONTHS, erase_after, months_before
from src.privacy.repository import AccountRepository, ExpiryRepository
from src.research import dedup
from src.research.pipes import daily_limit_key
from src.research.repository import QueryCacheRepository, SourceEmbeddingRepository

log = get_logger(__name__)


class RetentionService:
    """Runs outside a request, so it takes a session factory."""

    def __init__(
        self,
        account_repo: AccountRepository | None = None,
        expiry_repo: ExpiryRepository | None = None,
        cache_repo: QueryCacheRepository | None = None,
        embedding_repo: SourceEmbeddingRepository | None = None,
        audit_repo: AuditRepository | None = None,
    ) -> None:
        self.account_repo = account_repo or AccountRepository()
        self.expiry_repo = expiry_repo or ExpiryRepository()
        self.cache_repo = cache_repo or QueryCacheRepository()
        self.embedding_repo = embedding_repo or SourceEmbeddingRepository()
        self.audit_repo = audit_repo or AuditRepository()

    async def run(
        self,
        session_factory: Callable[[], AsyncSession],
        redis: RedisService,
        now: datetime | None = None,
    ) -> None:
        now = now or datetime.now(UTC)
        async with session_factory() as session:
            await self._remove_expired(now, session)
        await self._erase_accounts(now, session_factory, redis)

    async def _remove_expired(self, now: datetime, session: AsyncSession) -> None:
        removed = {
            "reports": await self.expiry_repo.delete_reports(
                months_before(now, settings.REPORT_RETENTION_MONTHS), session
            ),
            "alerts": await self.expiry_repo.delete_alerts(
                months_before(now, settings.ALERT_RETENTION_MONTHS), session
            ),
            "jobs": await self.expiry_repo.delete_finished_jobs(
                now - timedelta(days=settings.JOB_RETENTION_DAYS), session
            ),
            "audit_entries": await self.audit_repo.delete_older_than(
                months_before(now, AUDIT_RETENTION_MONTHS), session
            ),
        }
        # Short-lived rows that otherwise go only when later research runs.
        cache_age = timedelta(seconds=settings.SEMANTIC_CACHE_TTL)
        await self.cache_repo.delete_older_than(now - cache_age, session)
        await self.embedding_repo.delete_older_than(now - dedup.RETENTION, session)
        await session.commit()
        log.info("privacy.retention.removed", **removed)

    async def _erase_accounts(
        self,
        now: datetime,
        session_factory: Callable[[], AsyncSession],
        redis: RedisService,
    ) -> None:
        grace = timedelta(days=settings.ACCOUNT_DELETION_GRACE_DAYS)
        async with session_factory() as session:
            due = await self.account_repo.list_due_for_erasure(now - grace, session)
        for user_id, public_id in due:
            try:
                async with session_factory() as session:
                    await self._erase(user_id, now, redis, session)
            except Exception:  # whatever it is, the others are still erased
                log.error(
                    "privacy.erasure.failed", user_id=str(public_id), exc_info=True
                )

    async def _erase(
        self,
        user_id: int,
        now: datetime,
        redis: RedisService,
        session: AsyncSession,
    ) -> None:
        user = await self.account_repo.lock_user(user_id, session)
        # Restored since it was listed.
        if user is None or user.is_active or user.deletion_requested_at is None:
            return
        if erase_after(user.deletion_requested_at) > now:
            return
        # Redis first: if it fails, the account is tried again tomorrow.
        public_id = user.uuid
        await AuthService().revoke_all_tokens(str(public_id), redis)
        await redis.client.delete(daily_limit_key(public_id))
        await self.audit_repo.forget_user(user_id, session)
        await self.account_repo.erase(user, session)
        await session.commit()
        log.info("privacy.account.erased", user_id=str(public_id))
