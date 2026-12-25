"""Registration, password sign-in, reset and change."""

from dataclasses import dataclass

from sqlalchemy.exc import IntegrityError
from sqlmodel.ext.asyncio.session import AsyncSession

from src.audit.enums import UserAction
from src.audit.recorder import record_user_action
from src.auth import passwords
from src.auth.exceptions import (
    AccountNotVerified,
    CurrentPasswordIncorrect,
    InvalidCode,
    InvalidCredentials,
    InvalidToken,
    UserAlreadyExists,
    UserNotActive,
)
from src.auth.models import User
from src.auth.redis import RedisService
from src.auth.repository import AuthRepository
from src.auth.schemas import RegisterRequest, VerifyEmailRequest
from src.auth.service import AuthService
from src.custom_logging import get_logger

log = get_logger(__name__)

VERIFY = "verify_email"
RESET = "password_reset"


@dataclass(frozen=True)
class EmailedCode:
    """A code the caller must email."""

    email: str
    name: str
    code: str


class PasswordService:
    def __init__(
        self, auth: AuthService | None = None, repo: AuthRepository | None = None
    ) -> None:
        self.auth = auth or AuthService()
        self.repo = repo or AuthRepository()

    async def register(
        self, data: RegisterRequest, session: AsyncSession, redis: RedisService
    ) -> EmailedCode | None:
        """
        An unverified address may be registered again, and the latest details
        win. They are saved only when a new code is sent, so a code always
        belongs to the password that was entered with it.
        """
        user = await self.repo.get_by_email(data.email, session)
        if user and (user.is_email_verified or user.google_id or user.is_disabled):
            raise UserAlreadyExists()
        # Hashed every time, so a skipped send does not answer faster.
        details = {
            "first_name": data.first_name,
            "last_name": data.last_name,
            "password_hash": await passwords.hash_async(data.password),
        }
        if not await redis.acquire_code_send(data.email):
            if user is None:
                await self._save_new(data.email, details, session)
            return None
        if user is None:
            await self._save_new(data.email, details, session)
        else:
            await self.repo.update(user, details, session)
            await session.commit()
        code = await redis.create_code(VERIFY, data.email)
        return EmailedCode(data.email, data.first_name, code)

    async def _save_new(self, email: str, details: dict, session: AsyncSession) -> None:
        try:
            await self.repo.create(User(email=email, **details), session)
            await session.commit()
        except IntegrityError:  # registered by a request at the same moment
            await session.rollback()
            raise UserAlreadyExists() from None

    async def resend_code(
        self, email: str, session: AsyncSession, redis: RedisService
    ) -> EmailedCode | None:
        """Silent for unknown, verified and throttled addresses (R-AUTH-8)."""
        user = await self.repo.get_by_email(email, session)
        if user is None or user.is_email_verified or user.is_disabled:
            return None
        return await self._new_code(VERIFY, user, redis)

    async def forgot(
        self, email: str, session: AsyncSession, redis: RedisService
    ) -> EmailedCode | None:
        user = await self.repo.get_by_email(email, session)
        if user is None or not user.is_email_verified or user.is_disabled:
            return None
        return await self._new_code(RESET, user, redis)

    async def reset_code_for(
        self, user: User, redis: RedisService
    ) -> EmailedCode | None:
        """For an admin to send (spec 010). None within the send limit."""
        return await self._new_code(RESET, user, redis)

    async def _new_code(
        self, purpose: str, user: User, redis: RedisService
    ) -> EmailedCode | None:
        if not await redis.acquire_code_send(user.email):
            return None
        code = await redis.create_code(purpose, user.email)
        return EmailedCode(user.email, user.first_name, code)

    async def verify_email(
        self, data: VerifyEmailRequest, session: AsyncSession, redis: RedisService
    ) -> tuple[User, dict[str, str | bool]]:
        """
        The password must be the stored one: otherwise someone who registered
        this address first could have its owner activate their password.
        """
        user = await self.repo.get_by_email(data.email, session)
        stored = user.password_hash if user else None
        right_password = await passwords.matches(data.password, stored)
        # Checked before the code, so strangers' guesses cannot lock it.
        if user is None or user.is_email_verified or not right_password:
            raise InvalidCode()
        if user.is_disabled:
            raise UserNotActive()
        if not await redis.consume_code(VERIFY, data.email, data.otp):
            raise InvalidCode()
        await self.repo.update(user, {"is_email_verified": True}, session)
        await record_user_action(session, user.id, UserAction.registered, user)
        await session.commit()
        # An admin may have asked for deletion before the address was verified.
        user, restored = await self.auth.restore_if_pending(user, session)
        if not user.is_active:
            raise UserNotActive()
        tokens = await self.auth.sign_in(user, session, redis)
        return user, {**tokens, "restored": restored}

    async def login(
        self, email: str, password: str, session: AsyncSession, redis: RedisService
    ) -> dict[str, str | bool]:
        user = await self.repo.get_by_email(email, session)
        stored = user.password_hash if user else None
        if not await passwords.matches(password, stored) or user is None:
            raise InvalidCredentials()
        if not user.is_email_verified:
            raise AccountNotVerified()
        user, restored = await self.auth.restore_if_pending(user, session)
        if not user.is_active:
            raise UserNotActive()
        tokens = await self.auth.sign_in(user, session, redis)
        return {**tokens, "restored": restored}

    async def verify_reset_code(
        self, email: str, code: int, session: AsyncSession, redis: RedisService
    ) -> str:
        user = await self.repo.get_by_email(email, session)
        if user is None or not user.is_email_verified or user.is_disabled:
            raise InvalidCode()
        if not await redis.consume_code(RESET, email, code):
            raise InvalidCode()
        return await redis.create_reset_token(str(user.uuid))

    async def reset(
        self,
        reset_token: str,
        new_password: str,
        session: AsyncSession,
        redis: RedisService,
    ) -> None:
        user_id = await redis.pop_reset_token(reset_token)
        user = await self.auth.get_user(user_id, session) if user_id else None
        if user is None or user.is_disabled:
            raise InvalidToken()
        await self._set_password(
            user, new_password, UserAction.password_reset_completed, session, redis
        )
        log.info("auth.password.reset", user_id=str(user.uuid))

    async def change(
        self,
        user: User,
        current_password: str,
        new_password: str,
        session: AsyncSession,
        redis: RedisService,
    ) -> dict[str, str]:
        """Ends every session, then starts a new one for this device."""
        if not await passwords.matches(current_password, user.password_hash):
            raise CurrentPasswordIncorrect()
        await self._set_password(
            user, new_password, UserAction.password_changed, session, redis
        )
        log.info("auth.password.changed", user_id=str(user.uuid))
        return await self.auth.create_token_pair(user, redis)

    async def _set_password(
        self,
        user: User,
        new_password: str,
        action: UserAction,
        session: AsyncSession,
        redis: RedisService,
    ) -> None:
        password_hash = await passwords.hash_async(new_password)
        await self.repo.update(user, {"password_hash": password_hash}, session)
        await record_user_action(session, user.id, action, user, ["password_hash"])
        await session.commit()
        await self.auth.revoke_all_tokens(str(user.uuid), redis)
