from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.models import User
from src.auth.schemas import UserCreateOAuth
from src.repositories.base_repository import BaseRepository


class AuthRepository(BaseRepository[User]):
    """Data access for users during authentication."""

    def __init__(self) -> None:
        super().__init__(User)

    async def get_by_email(self, email: str, session: AsyncSession) -> User | None:
        result = await session.exec(select(User).where(User.email == email))
        return result.first()

    async def create_oauth(
        self, user_data: UserCreateOAuth, session: AsyncSession
    ) -> User:
        """The provider has already verified the email."""
        return await self.create(User.model_validate(user_data), session)
