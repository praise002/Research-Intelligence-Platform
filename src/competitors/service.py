"""
Business logic for competitors. Pages are found by a queued job (R-JOB-7); how
they are found is in discovery.py.
"""

import uuid
from collections.abc import Callable
from typing import NoReturn

from sqlalchemy.exc import IntegrityError
from sqlmodel.ext.asyncio.session import AsyncSession

from src.audit.enums import UserAction
from src.audit.recorder import record_user_action
from src.auth.repository import AuthRepository
from src.competitors.discovery import SiteDiscovery
from src.competitors.enums import DiscoveryStatus, SourceType
from src.competitors.exceptions import (
    CompetitorAlreadyExists,
    CompetitorLimitReached,
    SourceDiscoveryFailed,
    UnsafeCompetitorUrl,
)
from src.competitors.models import (
    COMPETITOR_NAME_CONSTRAINT,
    Competitor,
    CompetitorSource,
)
from src.competitors.repository import CompetitorRepository, CompetitorSourceRepository
from src.config import settings
from src.custom_logging import get_logger
from src.exceptions import NotFound, ServiceError
from src.jobs.enums import JobTask
from src.jobs.exceptions import JobStepFailed
from src.jobs.queue import JobQueue
from src.plans.pipes import limits_for
from src.providers.safe_http import UnsafeUrlError

log = get_logger(__name__)


class CompetitorService:
    def __init__(
        self,
        competitor_repo: CompetitorRepository | None = None,
        source_repo: CompetitorSourceRepository | None = None,
        discovery: SiteDiscovery | None = None,
        user_repo: AuthRepository | None = None,
    ) -> None:
        self.competitor_repo = competitor_repo or CompetitorRepository()
        self.source_repo = source_repo or CompetitorSourceRepository()
        self.discovery = discovery or SiteDiscovery()
        self.user_repo = user_repo or AuthRepository()

    async def list_competitors(
        self, user_id: int, limit: int, offset: int, session: AsyncSession
    ) -> tuple[list[Competitor], int]:
        items = await self.competitor_repo.list_by_user(user_id, limit, offset, session)
        total = await self.competitor_repo.count_by_user(user_id, session)
        return items, total

    async def get_owned(
        self, competitor_id: uuid.UUID, user_id: int, session: AsyncSession
    ) -> Competitor:
        """Another user's competitor is "not found", so IDs cannot be probed."""
        competitor = await self.competitor_repo.get_by_uuid(competitor_id, session)
        if not competitor or competitor.user_id != user_id:
            raise NotFound("Competitor not found")
        return competitor

    async def add_competitor(
        self,
        user_id: int,
        name: str,
        main_url: str,
        queue: JobQueue,
        session: AsyncSession,
    ) -> Competitor:
        """
        Save the competitor and queue the search for its pages. If it cannot be
        queued, the competitor is kept and its discovery marked failed.
        """
        await self._ensure_public_url(main_url)
        if await self.competitor_repo.get_by_name_and_user(user_id, name, session):
            raise CompetitorAlreadyExists()
        await self._ensure_room(user_id, session)

        try:
            competitor = await self.competitor_repo.create(
                Competitor(user_id=user_id, name=name, main_url=main_url), session
            )
        except IntegrityError as exc:
            await self._raise_if_name_taken(exc, session)
        competitor_id, public_id = competitor.id, competitor.uuid
        await record_user_action(
            session, user_id, UserAction.competitor_created, competitor
        )
        await session.commit()

        try:
            await queue.publish(
                JobTask.discovery,
                {"competitor_id": str(public_id)},
                dedup_id=f"discovery-{public_id}",
            )
        except ServiceError:
            await self.competitor_repo.update(
                competitor, {"discovery_status": DiscoveryStatus.failed}, session
            )
            await session.commit()
        return await self.competitor_repo.get_by_id(competitor_id, session)

    async def run_discovery(
        self, competitor_id: uuid.UUID, session_factory: Callable[[], AsyncSession]
    ) -> None:
        """
        One queued delivery. Returns when none other is needed; raises
        JobStepFailed to be delivered again. Pages are saved once, however many
        deliveries search for them.
        """
        async with session_factory() as session:
            competitor = await self.competitor_repo.lock(competitor_id, session)
            if competitor is None or competitor.discovery_status in (
                DiscoveryStatus.ready,
                DiscoveryStatus.failed,
            ):
                return
            if competitor.discovery_attempts >= settings.JOB_STEP_ATTEMPTS:
                await self._finish_discovery(
                    competitor, DiscoveryStatus.failed, session
                )
                return
            competitor_pk = competitor.id
            attempt = competitor.discovery_attempts + 1
            main_url = competitor.main_url
            await self.competitor_repo.update(
                competitor,
                {
                    "discovery_status": DiscoveryStatus.discovering,
                    "discovery_attempts": attempt,
                },
                session,
            )
            await session.commit()

        try:
            discovered = await self.discovery.discover(main_url)
            if not discovered:
                raise SourceDiscoveryFailed()
            async with session_factory() as session:
                await self._save_pages(
                    competitor_id, competitor_pk, discovered, session
                )
        except Exception as exc:  # whatever went wrong, the attempt is spent
            final = attempt >= settings.JOB_STEP_ATTEMPTS
            log.warning(
                "competitor.discovery.failed",
                competitor_id=str(competitor_id),
                attempt=attempt,
                final=final,
                error=str(exc),
                exc_info=True,
            )
            if not final:
                raise JobStepFailed() from exc
            async with session_factory() as session:
                competitor = await self.competitor_repo.lock(competitor_id, session)
                if competitor and competitor.discovery_status != DiscoveryStatus.ready:
                    await self._finish_discovery(
                        competitor, DiscoveryStatus.failed, session
                    )

    async def _save_pages(
        self,
        competitor_id: uuid.UUID,
        competitor_pk: int,
        discovered: list[tuple[str, str]],
        session: AsyncSession,
    ) -> None:
        competitor = await self.competitor_repo.lock(competitor_id, session)
        if competitor is None or competitor.discovery_status == DiscoveryStatus.ready:
            return
        await self.source_repo.bulk_create(
            [
                CompetitorSource(
                    competitor_id=competitor_pk,
                    url=url,
                    source_type=self._to_source_type(source_type),
                )
                for url, source_type in discovered
            ],
            session,
        )
        await self._finish_discovery(competitor, DiscoveryStatus.ready, session)

    async def _finish_discovery(
        self, competitor: Competitor, status: DiscoveryStatus, session: AsyncSession
    ) -> None:
        await self.competitor_repo.update(
            competitor, {"discovery_status": status}, session
        )
        await session.commit()

    async def update_competitor(
        self, competitor: Competitor, updates: dict, session: AsyncSession
    ) -> Competitor:
        """A new main_url does not re-run discovery."""
        if "main_url" in updates:
            await self._ensure_public_url(updates["main_url"])

        competitor_id = competitor.id
        changed = [
            name
            for name, value in updates.items()
            if getattr(competitor, name) != value
        ]
        try:
            await self.competitor_repo.update(competitor, updates, session)
        except IntegrityError as exc:
            await self._raise_if_name_taken(exc, session)
        if changed:
            await record_user_action(
                session,
                competitor.user_id,
                UserAction.competitor_updated,
                competitor,
                changed,
            )
        await session.commit()
        return await self.competitor_repo.get_by_id(competitor_id, session)

    async def delete_competitor(
        self, competitor: Competitor, session: AsyncSession
    ) -> None:
        """Dependent rows are removed by the cascade."""
        await record_user_action(
            session, competitor.user_id, UserAction.competitor_deleted, competitor
        )
        await self.competitor_repo.delete(competitor, session)
        await session.commit()

    async def _ensure_room(self, user_id: int, session: AsyncSession) -> None:
        """
        The user's row stays locked until the competitor is committed, so two
        requests cannot both take the last place (R-LIM-1).
        """
        user = await self.user_repo.lock(user_id, session)
        if user is None:
            raise NotFound("User not found")
        allowed = limits_for(user.plan).competitors
        if await self.competitor_repo.count_by_user(user_id, session) >= allowed:
            raise CompetitorLimitReached(
                f"Your plan allows {allowed} competitors. Delete one to add another"
            )

    async def _ensure_public_url(self, url: str) -> None:
        try:
            await self.discovery.ensure_safe(url)
        except UnsafeUrlError as exc:
            log.warning("competitor.url_rejected", reason=str(exc))
            raise UnsafeCompetitorUrl() from exc

    async def _raise_if_name_taken(
        self, exc: IntegrityError, session: AsyncSession
    ) -> NoReturn:
        """The database constraint decides when two requests pass the check together."""
        await session.rollback()
        if COMPETITOR_NAME_CONSTRAINT in str(exc.orig):
            raise CompetitorAlreadyExists() from exc
        raise exc

    def _to_source_type(self, value: str) -> SourceType:
        try:
            return SourceType(value)
        except ValueError:
            log.warning("competitor.discovery.unknown_source_type", source_type=value)
            return SourceType.website
