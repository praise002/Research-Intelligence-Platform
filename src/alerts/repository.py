"""Data access for alerts and what scans have already seen."""

import uuid
from datetime import datetime

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import selectinload
from sqlmodel import col, delete, func, or_, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.alerts.models import Alert, ScanSource
from src.alerts.pipes import address_key
from src.repositories.base_repository import BaseRepository


class AlertRepository(BaseRepository[Alert]):
    def __init__(self) -> None:
        super().__init__(Alert)

    async def get_by_uuid(
        self, public_id: uuid.UUID, session: AsyncSession
    ) -> Alert | None:
        """Loads the competitor too: lazy loading fails under async."""
        result = await session.exec(
            select(Alert)
            .where(Alert.uuid == public_id)
            .options(selectinload(Alert.competitor))  # type: ignore[arg-type]
        )
        return result.first()

    async def list_by_user(
        self, user_id: int, limit: int, offset: int, session: AsyncSession
    ) -> list[Alert]:
        """Newest first."""
        result = await session.exec(
            select(Alert)
            .where(Alert.user_id == user_id)
            .options(selectinload(Alert.competitor))  # type: ignore[arg-type]
            .order_by(col(Alert.created_at).desc(), col(Alert.id))
            .limit(limit)
            .offset(offset)
        )
        return list(result.all())

    async def count_by_user(self, user_id: int, session: AsyncSession) -> int:
        result = await session.exec(
            select(func.count()).select_from(Alert).where(Alert.user_id == user_id)
        )
        return result.one()

    async def recent_contents(
        self, competitor_id: int, limit: int, session: AsyncSession
    ) -> list[str]:
        """What was last alerted about a competitor, newest first."""
        result = await session.exec(
            select(Alert.content)
            .where(Alert.competitor_id == competitor_id)
            .order_by(col(Alert.created_at).desc(), col(Alert.id))
            .limit(limit)
        )
        return list(result.all())

    async def lock(self, public_id: uuid.UUID, session: AsyncSession) -> Alert | None:
        """
        Held until the transaction ends, so two deliveries take turns. Loads
        the owner and competitor, whom the email names.
        """
        result = await session.exec(
            select(Alert)
            .where(Alert.uuid == public_id)
            .options(
                selectinload(Alert.user),  # type: ignore[arg-type]
                selectinload(Alert.competitor),  # type: ignore[arg-type]
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return result.first()

    async def list_unsent_by_job(
        self, job_id: int, session: AsyncSession
    ) -> list[uuid.UUID]:
        """A scan's alerts that are to be emailed and have not been tried yet."""
        result = await session.exec(
            select(Alert.uuid).where(
                Alert.job_id == job_id,
                col(Alert.email_pending),
                Alert.delivery_attempts == 0,
            )
        )
        return list(result.all())

    async def list_stranded(
        self,
        created_before: datetime,
        now: datetime,
        limit: int,
        session: AsyncSession,
    ) -> list[tuple[uuid.UUID, int]]:
        """
        (id, attempts) of alerts still to be emailed that no delivery is
        sending, oldest first.
        """
        result = await session.exec(
            select(Alert.uuid, Alert.delivery_attempts)
            .where(
                col(Alert.email_pending),
                col(Alert.created_at) < created_before,
                or_(
                    col(Alert.delivery_lease_until).is_(None),
                    col(Alert.delivery_lease_until) < now,
                ),
            )
            .order_by(col(Alert.created_at))
            .limit(limit)
        )
        return list(result.all())


class ScanSourceRepository:
    async def delete_for_competitor(
        self, competitor_id: int, session: AsyncSession
    ) -> None:
        await session.exec(
            delete(ScanSource).where(
                ScanSource.competitor_id == competitor_id  # type: ignore[arg-type]
            )
        )
        await session.flush()

    async def fingerprints(
        self, competitor_id: int, session: AsyncSession
    ) -> dict[str, str]:
        """Content fingerprints by `address_key` of the source."""
        result = await session.exec(
            select(ScanSource.url_hash, ScanSource.content_hash).where(
                ScanSource.competitor_id == competitor_id
            )
        )
        return dict(result.all())

    async def remember(
        self,
        competitor_id: int,
        fingerprints: dict[str, str],
        session: AsyncSession,
        replace: bool = True,
    ) -> None:
        """
        `fingerprints` are by address. Without `replace`, a source already known
        keeps what it has.
        """
        if not fingerprints:
            return
        statement = insert(ScanSource).values(
            [
                {
                    "competitor_id": competitor_id,
                    "url_hash": address_key(url),
                    "content_hash": digest,
                }
                for url, digest in fingerprints.items()
            ]
        )
        key = ["competitor_id", "url_hash"]
        if replace:
            statement = statement.on_conflict_do_update(
                index_elements=key,
                set_={
                    "content_hash": statement.excluded.content_hash,
                    "seen_at": func.now(),
                },
            )
        else:
            statement = statement.on_conflict_do_nothing(index_elements=key)
        await session.exec(statement)
