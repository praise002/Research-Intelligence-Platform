"""Business logic for competitors. Page discovery lives in discovery.py."""

import uuid
from typing import NoReturn

from sqlalchemy.exc import IntegrityError
from sqlmodel.ext.asyncio.session import AsyncSession

from src.competitors.discovery import SiteDiscovery
from src.competitors.enums import SourceType
from src.competitors.exceptions import (
    CompetitorAlreadyExists,
    SourceDiscoveryFailed,
    UnsafeCompetitorUrl,
)
from src.competitors.models import (
    COMPETITOR_NAME_CONSTRAINT,
    Competitor,
    CompetitorSource,
)
from src.competitors.repository import CompetitorRepository, CompetitorSourceRepository
from src.custom_logging import get_logger
from src.exceptions import NotFound
from src.providers.safe_http import UnsafeUrlError

log = get_logger(__name__)


class CompetitorService:
    def __init__(
        self,
        competitor_repo: CompetitorRepository | None = None,
        source_repo: CompetitorSourceRepository | None = None,
        discovery: SiteDiscovery | None = None,
    ) -> None:
        self.competitor_repo = competitor_repo or CompetitorRepository()
        self.source_repo = source_repo or CompetitorSourceRepository()
        self.discovery = discovery or SiteDiscovery()

    async def list_competitors(
        self, user_id: uuid.UUID, limit: int, offset: int, session: AsyncSession
    ) -> tuple[list[Competitor], int]:
        items = await self.competitor_repo.list_by_user(user_id, limit, offset, session)
        total = await self.competitor_repo.count_by_user(user_id, session)
        return items, total

    async def get_owned(
        self, competitor_id: uuid.UUID, user_id: uuid.UUID, session: AsyncSession
    ) -> Competitor:
        """Another user's competitor is "not found", so IDs cannot be probed."""
        competitor = await self.competitor_repo.get_by_id(competitor_id, session)
        if not competitor or competitor.user_id != user_id:
            raise NotFound("Competitor not found")
        return competitor

    async def add_competitor(
        self, user_id: uuid.UUID, name: str, main_url: str, session: AsyncSession
    ) -> Competitor:
        """
        Discover the site's pages, then save the competitor and its pages in one
        transaction. Discovery comes first so no write waits on the network.
        """
        await self._ensure_public_url(main_url)
        if await self.competitor_repo.get_by_name_and_user(user_id, name, session):
            raise CompetitorAlreadyExists()

        discovered = await self.discovery.discover(main_url)
        if not discovered:
            raise SourceDiscoveryFailed()

        try:
            competitor = await self.competitor_repo.create(
                Competitor(user_id=user_id, name=name, main_url=main_url), session
            )
        except IntegrityError as exc:
            await self._raise_if_name_taken(exc, session)

        competitor_id = competitor.id
        await self.source_repo.bulk_create(
            [
                CompetitorSource(
                    competitor_id=competitor_id,
                    url=url,
                    source_type=self._to_source_type(source_type),
                )
                for url, source_type in discovered
            ],
            session,
        )
        await session.commit()
        return await self.competitor_repo.get_by_id(competitor_id, session)

    async def update_competitor(
        self, competitor: Competitor, updates: dict, session: AsyncSession
    ) -> Competitor:
        """A new main_url does not re-run discovery."""
        if "main_url" in updates:
            await self._ensure_public_url(updates["main_url"])

        competitor_id = competitor.id
        try:
            await self.competitor_repo.update(competitor, updates, session)
        except IntegrityError as exc:
            await self._raise_if_name_taken(exc, session)
        await session.commit()
        return await self.competitor_repo.get_by_id(competitor_id, session)

    async def delete_competitor(
        self, competitor: Competitor, session: AsyncSession
    ) -> None:
        """Dependent rows are removed by the cascade."""
        await self.competitor_repo.delete(competitor, session)
        await session.commit()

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
