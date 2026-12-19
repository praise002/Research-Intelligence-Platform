"""Admin sign-in, and the account management behind the script."""

import uuid
from datetime import UTC, datetime

from sqlmodel.ext.asyncio.session import AsyncSession

from src.admin.exceptions import AdminEmailTaken, AdminNotFound, LastActiveSuperuser
from src.admin.models import AdminUser
from src.admin.repository import AdminRepository
from src.audit.enums import AdminAction
from src.audit.recorder import NO_CLIENT, ClientInfo, record_admin_action
from src.auth import passwords, sessions
from src.auth.exceptions import (
    CurrentPasswordIncorrect,
    InvalidCredentials,
    InvalidToken,
    UserNotActive,
)
from src.auth.redis import RedisService
from src.custom_logging import get_logger

log = get_logger(__name__)


def _subject(admin_id: object) -> str:
    return sessions.subject(sessions.ADMIN, admin_id)


class AdminAuthService:
    def __init__(self, repo: AdminRepository | None = None) -> None:
        self.repo = repo or AdminRepository()

    async def get_admin(self, admin_id: str, session: AsyncSession) -> AdminUser | None:
        try:
            parsed = uuid.UUID(admin_id)
        except ValueError:
            return None
        return await self.repo.get_by_uuid(parsed, session)

    async def authenticate(
        self, token_data: dict, session: AsyncSession, redis: RedisService
    ) -> AdminUser:
        """The account behind an admin access token whose session is still open."""
        claims = token_data["user"]
        if not await redis.has_session(_subject(claims["user_id"]), claims["sid"]):
            raise InvalidToken()
        admin = await self.get_admin(claims["user_id"], session)
        if admin is None:
            raise InvalidToken()
        if not admin.is_active:
            raise UserNotActive()
        return admin

    async def login(
        self,
        email: str,
        password: str,
        session: AsyncSession,
        redis: RedisService,
        client: ClientInfo = NO_CLIENT,
    ) -> dict[str, str]:
        admin = await self.repo.get_by_email(email, session)
        stored = admin.password_hash if admin else None
        if not await passwords.matches(password, stored) or admin is None:
            log.warning("admin.login.failed")
            raise InvalidCredentials()
        if not admin.is_active:
            raise UserNotActive()
        tokens = await sessions.open_session(
            sessions.ADMIN, admin.uuid, admin.email, redis
        )
        await self.repo.update(admin, {"last_login_at": datetime.now(UTC)}, session)
        await record_admin_action(session, admin.id, AdminAction.login, client, admin)
        await session.commit()
        log.info("admin.login.succeeded", admin_id=str(admin.uuid))
        return tokens

    async def refresh(
        self, token_data: dict, session: AsyncSession, redis: RedisService
    ) -> dict[str, str]:
        admin = await self.get_admin(token_data["user"]["user_id"], session)
        if admin is None:
            raise InvalidToken()
        if not admin.is_active:
            raise UserNotActive()
        return await sessions.rotate_session(
            sessions.ADMIN, token_data, admin.email, redis
        )

    async def logout(
        self,
        token_data: dict,
        session: AsyncSession,
        redis: RedisService,
        client: ClientInfo = NO_CLIENT,
    ) -> None:
        claims = token_data["user"]
        current = await redis.current_refresh_jti(
            _subject(claims["user_id"]), claims["sid"]
        )
        if current != token_data["jti"]:
            raise InvalidToken()
        admin = await self.get_admin(claims["user_id"], session)
        if admin is None:
            raise InvalidToken()
        await record_admin_action(session, admin.id, AdminAction.logout, client, admin)
        await redis.end_session(_subject(claims["user_id"]), claims["sid"])
        await session.commit()

    async def logout_all(
        self,
        admin: AdminUser,
        session: AsyncSession,
        redis: RedisService,
        client: ClientInfo = NO_CLIENT,
    ) -> None:
        await record_admin_action(
            session, admin.id, AdminAction.sessions_revoked, client, admin
        )
        await self._end_sessions(admin.uuid, redis)
        await session.commit()

    async def _end_sessions(self, admin_id: uuid.UUID, redis: RedisService) -> None:
        await redis.end_all_sessions(_subject(admin_id))

    async def change_password(
        self,
        admin: AdminUser,
        current_password: str,
        new_password: str,
        session: AsyncSession,
        redis: RedisService,
        client: ClientInfo = NO_CLIENT,
    ) -> dict[str, str]:
        if not await passwords.matches(current_password, admin.password_hash):
            raise CurrentPasswordIncorrect()
        await record_admin_action(
            session,
            admin.id,
            AdminAction.password_changed,
            client,
            admin,
            ["password_hash"],
        )
        await self._set_password(admin, new_password, session, redis)
        return await sessions.open_session(
            sessions.ADMIN, admin.uuid, admin.email, redis
        )

    async def create_superuser(
        self, email: str, name: str, password: str, session: AsyncSession
    ) -> AdminUser:
        """The caller has already checked the password against the rules."""
        email = email.strip().lower()
        if await self.repo.get_by_email(email, session):
            raise AdminEmailTaken()
        admin = AdminUser(
            email=email,
            name=name,
            password_hash=await passwords.hash_async(password),
            is_superuser=True,
        )
        await self.repo.create(admin, session)
        await record_admin_action(session, None, AdminAction.created, target=admin)
        await session.commit()
        return admin

    async def reset_password(
        self, email: str, password: str, session: AsyncSession, redis: RedisService
    ) -> None:
        admin = await self._active(email, session)
        await record_admin_action(
            session,
            None,
            AdminAction.password_reset,
            target=admin,
            changed_fields=["password_hash"],
        )
        await self._set_password(admin, password, session, redis)

    async def deactivate(
        self,
        email: str,
        session: AsyncSession,
        redis: RedisService,
        force: bool = False,
    ) -> None:
        admin = await self._active(email, session)
        active = await self.repo.lock_active_superuser_ids(session)
        if active == [admin.id] and not force:
            await session.rollback()
            raise LastActiveSuperuser()
        await self.repo.update(admin, {"is_active": False}, session)
        await record_admin_action(
            session,
            None,
            AdminAction.deactivated,
            target=admin,
            changed_fields=["is_active"],
        )
        await session.commit()
        await self._end_sessions(admin.uuid, redis)

    async def _active(self, email: str, session: AsyncSession) -> AdminUser:
        admin = await self.repo.get_by_email(email.strip().lower(), session)
        if admin is None or not admin.is_active:
            raise AdminNotFound()
        return admin

    async def _set_password(
        self,
        admin: AdminUser,
        password: str,
        session: AsyncSession,
        redis: RedisService,
    ) -> None:
        password_hash = await passwords.hash_async(password)
        await self.repo.update(admin, {"password_hash": password_hash}, session)
        await session.commit()
        await self._end_sessions(admin.uuid, redis)
