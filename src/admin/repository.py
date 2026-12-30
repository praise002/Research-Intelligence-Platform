import uuid

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.admin.models import AdminUser
from src.repositories.base_repository import BaseRepository


class AdminRepository(BaseRepository[AdminUser]):
    def __init__(self) -> None:
        super().__init__(AdminUser)

    async def get_by_email(self, email: str, session: AsyncSession) -> AdminUser | None:
        result = await session.exec(select(AdminUser).where(AdminUser.email == email))
        return result.first()

    async def lock_active_superuser_ids(self, session: AsyncSession) -> list[uuid.UUID]:
        """Held until the transaction ends, so two deactivations cannot both pass."""
        result = await session.exec(
            select(AdminUser.id)
            .where(AdminUser.is_superuser, AdminUser.is_active)
            .with_for_update()
        )
        return list(result.all())
