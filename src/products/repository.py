import uuid

from sqlmodel import func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.products.models import Product
from src.repositories.base_repository import BaseRepository


class ProductRepository(BaseRepository[Product]):
    """Products, always listed per owning user."""

    def __init__(self) -> None:
        super().__init__(Product)

    async def lock(self, public_id: uuid.UUID, session: AsyncSession) -> Product | None:
        """Held until the transaction ends, so adding and deleting take turns."""
        result = await session.exec(
            select(Product)
            .where(Product.uuid == public_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return result.first()

    async def list_by_user(
        self, user_id: int, limit: int, offset: int, session: AsyncSession
    ) -> list[Product]:
        result = await session.exec(
            select(Product)
            .where(Product.user_id == user_id)
            .order_by(Product.created_at, Product.id)  # type: ignore[arg-type]
            .limit(limit)
            .offset(offset)
        )
        return list(result.all())

    async def count_by_user(self, user_id: int, session: AsyncSession) -> int:
        result = await session.exec(
            select(func.count()).select_from(Product).where(Product.user_id == user_id)
        )
        return result.one()

    async def get_by_name_and_user(
        self, user_id: int, name: str, session: AsyncSession
    ) -> Product | None:
        result = await session.exec(
            select(Product).where(Product.user_id == user_id, Product.name == name)
        )
        return result.first()
