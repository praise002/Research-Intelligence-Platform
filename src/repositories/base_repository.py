import uuid
from typing import Generic, TypeVar

from sqlmodel import SQLModel, select
from sqlmodel.ext.asyncio.session import AsyncSession

ModelType = TypeVar("ModelType", bound=SQLModel)


class BaseRepository(Generic[ModelType]):
    """
    Data access shared by repositories. Methods flush and never commit: the
    service owns the transaction. `session` is always the last parameter.
    """

    def __init__(self, model: type[ModelType]) -> None:
        self.model = model

    async def create(self, obj: ModelType, session: AsyncSession) -> ModelType:
        """Insert a row and return it with database defaults filled in."""
        session.add(obj)
        await session.flush()
        await session.refresh(obj)
        return obj

    async def get_by_id(self, id: int, session: AsyncSession) -> ModelType | None:
        result = await session.exec(
            select(self.model).where(self.model.id == id)  # type: ignore[attr-defined]
        )
        return result.first()

    async def get_by_uuid(
        self, public_id: uuid.UUID, session: AsyncSession
    ) -> ModelType | None:
        result = await session.exec(
            select(self.model).where(self.model.uuid == public_id)  # type: ignore[attr-defined]
        )
        return result.first()

    async def update(
        self, obj: ModelType, updates: dict, session: AsyncSession
    ) -> ModelType:
        for field, value in updates.items():
            setattr(obj, field, value)
        session.add(obj)
        await session.flush()
        await session.refresh(obj)
        return obj

    async def delete(self, obj: ModelType, session: AsyncSession) -> None:
        await session.delete(obj)
        await session.flush()
