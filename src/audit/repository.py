"""Data access for the audit logs. Never commits."""

import uuid
from datetime import datetime

from sqlalchemy import insert, literal_column
from sqlmodel import col, delete, func, select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from src.admin.models import AdminUser
from src.audit.models import AdminAuditLog, AuditLog
from src.audit.schemas import AuditFilters
from src.auth.models import User

SCRIPT_ACTOR = "script"
# The trigger refuses anything younger, by the database's clock.
_PROTECTED = literal_column("now() - interval '2 years'")

LogModel = type[AuditLog] | type[AdminAuditLog]


class AuditRepository:
    async def add_user_entry(self, values: dict, session: AsyncSession) -> None:
        """The email is copied by the database, from the account as it is now."""
        actor = User.id == values["actor_id"]
        values = values | {
            "actor_id": select(User.uuid).where(actor).scalar_subquery(),
            "actor_email": select(User.email).where(actor).scalar_subquery(),
        }
        await session.exec(insert(AuditLog).values(uuid=uuid.uuid4(), **values))

    async def add_admin_entry(self, values: dict, session: AsyncSession) -> None:
        values = values | {"actor_email": SCRIPT_ACTOR}
        if values["actor_id"] is not None:
            actor = AdminUser.id == values["actor_id"]
            values["actor_id"] = select(AdminUser.uuid).where(actor).scalar_subquery()
            values["actor_email"] = (
                select(AdminUser.email).where(actor).scalar_subquery()
            )
        await session.exec(insert(AdminAuditLog).values(uuid=uuid.uuid4(), **values))

    async def list_entries(
        self, model: LogModel, filters: AuditFilters, session: AsyncSession
    ) -> list:
        result = await session.exec(
            select(model)
            .where(*self._conditions(model, filters))
            .order_by(col(model.created_at).desc(), col(model.id).desc())
            .limit(filters.limit)
            .offset(filters.offset)
        )
        return list(result.all())

    async def count_entries(
        self, model: LogModel, filters: AuditFilters, session: AsyncSession
    ) -> int:
        result = await session.exec(
            select(func.count())
            .select_from(model)
            .where(*self._conditions(model, filters))
        )
        return result.one()

    def _conditions(self, model: LogModel, filters: AuditFilters) -> list:
        conditions = [
            col(getattr(model, name)) == value
            for name in ("actor_id", "target_type", "target_id")
            if (value := getattr(filters, name)) is not None
        ]
        if filters.actor_email is not None:
            conditions.append(
                func.lower(model.actor_email) == filters.actor_email.lower()
            )
        if filters.action:
            conditions.append(col(model.action).in_(filters.action))
        if filters.created_from:
            conditions.append(col(model.created_at) >= filters.created_from)
        if filters.created_to:
            conditions.append(col(model.created_at) <= filters.created_to)
        return conditions

    async def forget_user(self, user_id: int, session: AsyncSession) -> None:
        """Keeps what an erased account did, without saying who it was."""
        await session.exec(
            update(AuditLog)
            .where(
                col(AuditLog.actor_id)
                == select(User.uuid).where(User.id == user_id).scalar_subquery()
            )
            .values(actor_email=None)
        )

    async def delete_older_than(self, before: datetime, session: AsyncSession) -> int:
        removed = 0
        for model in (AuditLog, AdminAuditLog):
            result = await session.exec(
                delete(model).where(
                    col(model.created_at) < before,
                    col(model.created_at) < _PROTECTED,
                )
            )
            removed += result.rowcount
        return removed
