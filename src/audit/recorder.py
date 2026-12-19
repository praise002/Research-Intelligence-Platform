"""
Writes audit rows. Call these inside the action's own transaction, before it
commits, and only when something happens: a rolled-back action leaves no row.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass

from sqlmodel.ext.asyncio.session import AsyncSession

from src.audit.enums import AdminAction, UserAction
from src.audit.repository import AuditRepository
from src.db.base import SQLModel


@dataclass(frozen=True)
class ClientInfo:
    """Where an admin's request came from. Empty for the superuser script."""

    ip: str | None = None
    user_agent: str | None = None


NO_CLIENT = ClientInfo()


def _target(target: SQLModel | None, changed_fields: Iterable[str]) -> dict:
    """Only column names of the target may be listed, so no value can slip in."""
    fields = sorted(changed_fields)
    columns = set(target.__table__.columns.keys()) if target is not None else set()
    unknown = set(fields) - columns
    if unknown:
        raise ValueError(f"Not columns of the target: {sorted(unknown)}")
    return {
        "target_type": target.__tablename__ if target is not None else None,
        "target_id": target.id if target is not None else None,
        "changed_fields": fields,
    }


async def record_user_action(
    session: AsyncSession,
    user_id: uuid.UUID,
    action: UserAction,
    target: SQLModel | None = None,
    changed_fields: Iterable[str] = (),
) -> None:
    await AuditRepository().add_user_entry(
        {"actor_id": user_id, "action": action, **_target(target, changed_fields)},
        session,
    )


async def record_admin_action(
    session: AsyncSession,
    admin_id: uuid.UUID | None,
    action: AdminAction,
    client: ClientInfo = NO_CLIENT,
    target: SQLModel | None = None,
    changed_fields: Iterable[str] = (),
) -> None:
    """No `admin_id` means the superuser script."""
    await AuditRepository().add_admin_entry(
        {
            "actor_id": admin_id,
            "action": action,
            "ip": client.ip and client.ip[:45],
            "user_agent": client.user_agent and client.user_agent[:255],
            **_target(target, changed_fields),
        },
        session,
    )
