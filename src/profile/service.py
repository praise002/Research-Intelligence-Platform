import uuid

from sqlmodel.ext.asyncio.session import AsyncSession

from src.audit.enums import UserAction
from src.audit.recorder import record_user_action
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
        changed = [name for name, value in data.items() if getattr(user, name) != value]
        updated = await self.repo.update(user, data, session)
        if changed:
            await record_user_action(
                session, user.id, UserAction.profile_updated, user, changed
            )
        await session.commit()
        return updated
