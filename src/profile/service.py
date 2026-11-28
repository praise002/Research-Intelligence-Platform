import uuid

from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.models import User
from src.exceptions import NotFound
from src.profile.repository import ProfileRepository
from src.profile.schemas import ProfileUpdate


class ProfileService:
    def __init__(self, repo: ProfileRepository | None = None) -> None:
        self.repo = repo or ProfileRepository()

    async def get_profile(self, user_id: uuid.UUID, session: AsyncSession) -> User:
        """Fails only if the user was deleted between authentication and here."""
        user = await self.repo.get_by_id(user_id, session)
        if not user:
            raise NotFound("Profile not found")
        return user

    async def update_profile(
        self, user: User, updates: ProfileUpdate, session: AsyncSession
    ) -> User:
        """Apply only the fields the client sent."""
        data = updates.model_dump(exclude_unset=True)
        updated = await self.repo.update(user, data, session)
        await session.commit()
        return updated
