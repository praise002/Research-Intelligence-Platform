import uuid

from sqlalchemy.orm import selectinload
from sqlmodel import delete, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.competitors.models import Competitor, CompetitorSource
from src.repositories.base_repository import BaseRepository


class CompetitorRepository(BaseRepository[Competitor]):
    """Competitors, always listed per owning user."""

    def __init__(self) -> None:
        super().__init__(Competitor)

    async def get_by_id(self, id: int, session: AsyncSession) -> Competitor | None:
        """Loads sources too: lazy loading fails under async."""
        return await self._one(Competitor.id == id, session)

    async def get_by_uuid(
        self, public_id: uuid.UUID, session: AsyncSession
    ) -> Competitor | None:
        return await self._one(Competitor.uuid == public_id, session)

    async def _one(self, condition, session: AsyncSession) -> Competitor | None:
        result = await session.exec(
            select(Competitor)
            .where(condition)
            .options(
                selectinload(Competitor.competitor_sources),  # type: ignore[arg-type]
                selectinload(Competitor.product),  # type: ignore[arg-type]
            )
            .execution_options(populate_existing=True)
        )
        return result.first()

    async def lock(
        self, public_id: uuid.UUID, session: AsyncSession
    ) -> Competitor | None:
        """Held until the transaction ends, so two deliveries take turns."""
        result = await session.exec(
            select(Competitor)
            .where(Competitor.uuid == public_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return result.first()

    async def list_by_user(
        self, user_id: int, limit: int, offset: int, session: AsyncSession
    ) -> list[Competitor]:
        result = await session.exec(
            select(Competitor)
            .where(Competitor.user_id == user_id)
            .order_by(Competitor.created_at, Competitor.id)  # type: ignore[arg-type]
            .limit(limit)
            .offset(offset)
        )
        return list(result.all())

    async def list_all_with_sources(
        self, user_id: int, session: AsyncSession
    ) -> list[Competitor]:
        """Every competitor of a user, as research needs them."""
        result = await session.exec(
            select(Competitor)
            .where(Competitor.user_id == user_id)
            .order_by(Competitor.created_at, Competitor.id)  # type: ignore[arg-type]
            .options(
                selectinload(Competitor.competitor_sources),  # type: ignore[arg-type]
                selectinload(Competitor.product),  # type: ignore[arg-type]
            )
            .execution_options(populate_existing=True)
        )
        return list(result.all())

    async def count_by_user(self, user_id: int, session: AsyncSession) -> int:
        result = await session.exec(
            select(func.count())
            .select_from(Competitor)
            .where(Competitor.user_id == user_id)
        )
        return result.one()

    async def get_by_name_and_product(
        self, product_id: int, name: str, session: AsyncSession
    ) -> Competitor | None:
        result = await session.exec(
            select(Competitor).where(
                Competitor.product_id == product_id, Competitor.name == name
            )
        )
        return result.first()

    async def count_by_product(self, product_id: int, session: AsyncSession) -> int:
        result = await session.exec(
            select(func.count())
            .select_from(Competitor)
            .where(Competitor.product_id == product_id)
        )
        return result.one()


class CompetitorSourceRepository(BaseRepository[CompetitorSource]):
    """The pages discovered for each competitor."""

    def __init__(self) -> None:
        super().__init__(CompetitorSource)

    async def delete_for_competitor(
        self, competitor_id: int, session: AsyncSession
    ) -> None:
        await session.exec(
            delete(CompetitorSource).where(
                CompetitorSource.competitor_id == competitor_id  # type: ignore[arg-type]
            )
        )
        await session.flush()

    async def count_for_competitor(
        self, competitor_id: int, session: AsyncSession
    ) -> int:
        result = await session.exec(
            select(func.count())
            .select_from(CompetitorSource)
            .where(CompetitorSource.competitor_id == competitor_id)
        )
        return result.one()

    async def bulk_create(
        self, sources: list[CompetitorSource], session: AsyncSession
    ) -> None:
        session.add_all(sources)
        await session.flush()
