import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlmodel.ext.asyncio.session import AsyncSession

from src.audit.enums import UserAction
from src.audit.recorder import record_user_action
from src.auth import sessions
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
from src.custom_logging import get_logger
from src.privacy.pipes import erase_after

log = get_logger(__name__)

GOOGLE = "google"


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
        return await self.repo.get_by_uuid(parsed, session)

    async def create_token_pair(
        self, user: User, redis: RedisService
    ) -> dict[str, str]:
        """Start a new session and issue its tokens."""
        return await sessions.open_session(sessions.USER, user.uuid, user.email, redis)

    async def refresh(
        self, token_data: dict, session: AsyncSession, redis: RedisService
    ) -> dict[str, str]:
        """
        Rotate a refresh token. The user is reloaded so a disabled account takes
        effect, and only the request that replaces the old token gets a new pair.
        """
        user = await self.get_user(token_data["user"]["user_id"], session)
        if user is None:
            raise InvalidToken()
        if not user.is_active:
            raise UserNotActive()
        return await sessions.rotate_session(
            sessions.USER, token_data, user.email, redis
        )

    async def logout(
        self, token_data: dict, session: AsyncSession, redis: RedisService
    ) -> None:
        """Ends one session: its refresh token and its access tokens."""
        user_id = token_data["user"]["user_id"]
        user = await self.get_user(user_id, session)
        if user is None:
            raise InvalidToken()
        await record_user_action(session, user.id, UserAction.logout, user)
        await redis.end_session(
            sessions.subject(sessions.USER, user_id), token_data["user"]["sid"]
        )
        await session.commit()

    async def logout_all(
        self, user: User, session: AsyncSession, redis: RedisService
    ) -> None:
        await record_user_action(session, user.id, UserAction.sessions_revoked, user)
        await self.revoke_all_tokens(str(user.uuid), redis)
        await session.commit()

    async def sign_in(
        self, user: User, session: AsyncSession, redis: RedisService
    ) -> dict[str, str]:
        """A new session, recorded only once it exists."""
        tokens = await self.create_token_pair(user, redis)
        await self.record_login(user, session)
        return tokens

    async def record_login(self, user: User, session: AsyncSession) -> None:
        await record_user_action(session, user.id, UserAction.login, user)
        await session.commit()

    async def revoke_all_tokens(self, user_id: str, redis: RedisService) -> None:
        await redis.end_all_sessions(sessions.subject(sessions.USER, user_id))

    async def is_session_active(self, token_data: dict, redis: RedisService) -> bool:
        return await redis.has_session(
            sessions.subject(sessions.USER, token_data["user"]["user_id"]),
            token_data["user"]["sid"],
        )

    async def is_refresh_current(self, token_data: dict, redis: RedisService) -> bool:
        current = await redis.current_refresh_jti(
            sessions.subject(sessions.USER, token_data["user"]["user_id"]),
            token_data["user"]["sid"],
        )
        return current == token_data["jti"]

    async def sign_in_with_google(
        self, profile: dict, session: AsyncSession, redis: RedisService
    ) -> GoogleSignInResult:
        """Sign in or register, and return a one-time code for the tokens."""
        email = (profile.get("email") or "").lower()
        # Unverified addresses could belong to someone else (R-AUTH-10).
        if (
            not email
            or not profile.get("sub")
            or profile.get("email_verified") is not True
        ):
            raise GoogleAuthenticationFailed()

        user = await self.repo.get_by_email(email, session)
        is_new = False
        # Refused before anything about the account changes (spec 010).
        if user and user.is_disabled:
            raise UserNotActive()
        if user is None:
            user, is_new = await self._register_google_user(profile, email, session)
        if user.google_id != profile["sub"]:
            user = await self._claim_unverified(user, profile["sub"], session)
        user, restored = await self.restore_if_pending(user, session)
        if not user.is_active:
            raise UserNotActive()

        tokens = await self.create_token_pair(user, redis)
        code = await redis.create_login_code({**tokens, "restored": restored})
        await self.record_login(user, session)
        return GoogleSignInResult(user=user, code=code, is_new=is_new)

    async def _claim_unverified(
        self, user: User, google_id: str, session: AsyncSession
    ) -> User:
        """
        Whoever registered this address never proved they own it, and Google
        says this person does. Their password is removed. Any other mismatch is
        refused (R-AUTH-11, R-AUTH-12).
        """
        if user.google_id or user.is_email_verified:
            raise GoogleAuthenticationFailed()
        await self.repo.update(
            user,
            {
                "google_id": google_id,
                "auth_provider": GOOGLE,
                "password_hash": None,
                "is_email_verified": True,
            },
            session,
        )
        await record_user_action(session, user.id, UserAction.registered, user)
        await session.commit()
        return user

    async def restore_if_pending(
        self, user: User, session: AsyncSession
    ) -> tuple[User, bool]:
        """Signing in ends a pending deletion; True only if this call did."""
        if not user.deletion_requested_at:
            return user, False
        user = await self.cancel_deletion(user.id, session)
        return user, user.deletion_requested_at is None

    async def cancel_deletion(self, user_id: int, session: AsyncSession) -> User:
        """Signing in within the grace period restores the account (R-OPS-7)."""
        user = await self.repo.lock(user_id, session)
        if user is None:  # erased just now
            raise GoogleAuthenticationFailed()
        if user.disabled_at:  # stays waiting to be erased (spec 010)
            return user
        requested = user.deletion_requested_at
        if requested and datetime.now(UTC) < erase_after(requested):
            await self.repo.update(
                user,
                {
                    "is_active": True,
                    "deletion_requested_at": None,
                    "admin_reason": None,
                },
                session,
            )
            await record_user_action(
                session, user.id, UserAction.account_restored, user
            )
            await session.commit()
            log.info("auth.account.restored", user_id=str(user.uuid))
        return user

    async def _register_google_user(
        self, profile: dict, email: str, session: AsyncSession
    ) -> tuple[User, bool]:
        """Returns the user, and whether this request created them."""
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
        try:
            user = await self.repo.create_oauth(data, session)
            await record_user_action(session, user.id, UserAction.registered, user)
            await session.commit()
        except IntegrityError:  # another sign-in created it first (R-IDN-1)
            await session.rollback()
            existing = await self.repo.get_by_email(email, session)
            if existing is None:
                raise GoogleAuthenticationFailed() from None
            return existing, False
        return user, True

    async def exchange_login_code(
        self, code: str, redis: RedisService
    ) -> dict[str, str | bool]:
        tokens = await redis.pop_login_code(code)
        if tokens is None:
            raise InvalidLoginCode()
        return tokens
