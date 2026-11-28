import uuid
from dataclasses import dataclass

from pydantic import ValidationError
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.config import auth_settings
from src.auth.exceptions import (
    GoogleAuthenticationFailed,
    InvalidLoginCode,
    InvalidToken,
    UserNotActive,
)
from src.auth.models import User
from src.auth.redis import RedisService
from src.auth.repository import AuthRepository
from src.auth.schemas import UserCreateOAuth
from src.auth.security import create_access_token, create_refresh_token, decode_token
from src.custom_logging import get_logger

log = get_logger(__name__)

GOOGLE = "google"
SECONDS_PER_DAY = 86_400


@dataclass(frozen=True)
class GoogleSignInResult:
    user: User
    code: str
    is_new: bool


class AuthService:
    """Sign-in and token rules. Returns domain objects, never HTTP responses."""

    def __init__(self, repo: AuthRepository | None = None) -> None:
        self.repo = repo or AuthRepository()

    async def get_user(self, user_id: str, session: AsyncSession) -> User | None:
        try:
            parsed = uuid.UUID(user_id)
        except ValueError:
            return None
        return await self.repo.get_by_id(parsed, session)

    async def create_token_pair(
        self, user: User, redis: RedisService
    ) -> dict[str, str]:
        """Issue tokens and register the refresh token's ID as an active session."""
        claims = {"email": user.email, "user_id": str(user.id), "role": user.role.value}
        refresh_token = create_refresh_token(claims)
        payload = decode_token(refresh_token)
        if not payload:
            raise InvalidToken()

        await redis.add_jti_to_user_sessions(
            user_id=claims["user_id"],
            jti=payload["jti"],
            expiry_seconds=auth_settings.REFRESH_TOKEN_EXPIRY * SECONDS_PER_DAY,
        )
        return {"access": create_access_token(claims), "refresh": refresh_token}

    async def refresh(
        self, token_data: dict, session: AsyncSession, redis: RedisService
    ) -> dict[str, str]:
        """
        Rotate a refresh token. The user is reloaded so a disabled account or a
        changed role takes effect, and only the request that removes the old
        token ID gets a new pair.
        """
        user_id = token_data["user"]["user_id"]
        user = await self.get_user(user_id, session)
        if user is None:
            raise InvalidToken()
        if not user.is_active:
            raise UserNotActive()
        if not await redis.remove_jti_from_user_sessions(user_id, token_data["jti"]):
            raise InvalidToken()
        return await self.create_token_pair(user, redis)

    async def revoke_token(self, user_id: str, jti: str, redis: RedisService) -> None:
        await redis.remove_jti_from_user_sessions(user_id=user_id, jti=jti)

    async def revoke_all_tokens(self, user_id: str, redis: RedisService) -> None:
        await redis.delete_all_user_sessions(user_id=user_id)

    async def is_token_valid(self, user_id: str, jti: str, redis: RedisService) -> bool:
        return await redis.is_jti_in_user_sessions(user_id=user_id, jti=jti)

    async def sign_in_with_google(
        self, profile: dict, session: AsyncSession, redis: RedisService
    ) -> GoogleSignInResult:
        """Sign in or register, and return a one-time code for the tokens."""
        email = (profile.get("email") or "").lower()
        if not email or not profile.get("sub"):
            raise GoogleAuthenticationFailed()

        user = await self.repo.get_by_email(email, session)
        is_new = user is None
        if user is None:
            user = await self._register_google_user(profile, email, session)
        elif user.auth_provider != GOOGLE:
            raise GoogleAuthenticationFailed()
        if not user.is_active:
            raise UserNotActive()

        tokens = await self.create_token_pair(user, redis)
        code = await redis.create_login_code(tokens)
        return GoogleSignInResult(user=user, code=code, is_new=is_new)

    async def _register_google_user(
        self, profile: dict, email: str, session: AsyncSession
    ) -> User:
        first_name = (
            profile.get("given_name") or profile.get("name") or email.split("@")[0]
        )
        try:
            data = UserCreateOAuth(
                first_name=first_name,
                last_name=profile.get("family_name") or "",
                email=email,
                google_id=profile["sub"],
                auth_provider=GOOGLE,
            )
        except ValidationError as exc:
            log.warning("auth.google.profile_rejected", errors=exc.error_count())
            raise GoogleAuthenticationFailed() from exc
        user = await self.repo.create_oauth(data, session)
        await session.commit()
        return user

    async def exchange_login_code(
        self, code: str, redis: RedisService
    ) -> dict[str, str]:
        tokens = await redis.pop_login_code(code)
        if tokens is None:
            raise InvalidLoginCode()
        return tokens
