import uuid
from datetime import datetime

from sqlalchemy.dialects.postgresql import insert
from sqlmodel import col, or_, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.auth.models import User
from src.repositories.base_repository import BaseRepository
from src.schedule.enums import ScheduleStatus
from src.schedule.models import Schedule


class ScheduleRepository(BaseRepository[Schedule]):
    def __init__(self) -> None:
        super().__init__(Schedule)

    async def get_by_user(
        self, user_id: uuid.UUID, session: AsyncSession
    ) -> Schedule | None:
        result = await session.exec(select(Schedule).where(Schedule.user_id == user_id))
        return result.first()

    async def lock_for_user(
        self, user_id: uuid.UUID, session: AsyncSession
    ) -> Schedule:
        """
        The user's row, created with the defaults if there is none, and locked
        until the transaction ends. Concurrent changes therefore run in turn.
        """
        defaults = Schedule(user_id=user_id).model_dump(
            exclude={"created_at", "updated_at"}
        )
        await session.exec(
            insert(Schedule)
            .values(defaults)
            .on_conflict_do_nothing(index_elements=["user_id"])
        )
        result = await session.exec(
            select(Schedule).where(Schedule.user_id == user_id).with_for_update()
        )
        return result.one()

    async def lock_next_due(
        self, now: datetime, skip: list[uuid.UUID], session: AsyncSession
    ) -> Schedule | None:
        """
        One active schedule of an enabled user that is due, or has no next run
        yet, other than those in `skip`. Locked until the transaction ends; rows
        another dispatcher holds are passed over.
        """
        result = await session.exec(
            select(Schedule)
            .join(User, col(User.id) == col(Schedule.user_id))
            .where(
                Schedule.status == ScheduleStatus.active,
                col(User.is_active).is_(True),
                col(Schedule.id).not_in(skip),
                or_(
                    col(Schedule.next_run_at).is_(None),
                    col(Schedule.next_run_at) <= now,
                ),
            )
            .order_by(col(Schedule.next_run_at), col(Schedule.id))
            .limit(1)
            .with_for_update(skip_locked=True, of=Schedule)
        )
        return result.first()
