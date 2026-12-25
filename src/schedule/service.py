"""Business logic for a user's research schedule."""

from datetime import UTC, datetime, timedelta

from sqlmodel.ext.asyncio.session import AsyncSession

from src.audit.enums import UserAction
from src.audit.recorder import record_user_action
from src.research.enums import JobStatus
from src.research.repository import JobCheckpointRepository, JobRepository
from src.schedule.enums import ScheduleFrequency, ScheduleStatus, Weekday
from src.schedule.exceptions import WeekdayNotAllowed
from src.schedule.models import Schedule
from src.schedule.pipes import next_run
from src.schedule.repository import ScheduleRepository
from src.schedule.schemas import ScheduleUpdate

# A change never makes a run due sooner than this after the last one (D37).
MIN_GAP_AFTER_RUN = timedelta(hours=20)


class ScheduleService:
    def __init__(
        self,
        repo: ScheduleRepository | None = None,
        job_repo: JobRepository | None = None,
        checkpoint_repo: JobCheckpointRepository | None = None,
    ) -> None:
        self.repo = repo or ScheduleRepository()
        self.job_repo = job_repo or JobRepository()
        self.checkpoint_repo = checkpoint_repo or JobCheckpointRepository()

    async def get_schedule(self, user_id: int, session: AsyncSession) -> Schedule:
        """A user who never saved one gets the paused default, unsaved (D36)."""
        schedule = await self.repo.get_by_user(user_id, session)
        return schedule or Schedule(user_id=user_id)

    async def update_schedule(
        self, user_id: int, updates: ScheduleUpdate, session: AsyncSession
    ) -> Schedule:
        """
        Apply the fields sent, keeping the weekday consistent with the frequency.
        A paused schedule also cancels the jobs still waiting their turn.
        """
        schedule = await self.repo.lock_for_user(user_id, session)
        data = updates.model_dump(exclude_unset=True)
        if data.get("frequency", schedule.frequency) == ScheduleFrequency.daily:
            if "day_of_week" in data:
                raise WeekdayNotAllowed()
            data["day_of_week"] = None
        elif "day_of_week" not in data:
            data["day_of_week"] = schedule.day_of_week or Weekday.monday
        changed = [
            name for name, value in data.items() if getattr(schedule, name) != value
        ]
        updated = await self.repo.update(schedule, data, session)
        active = updated.status == ScheduleStatus.active
        # Left alone when nothing changed, so a run that is due is not skipped.
        if changed or (active and updated.next_run_at is None):
            due = self._due_after_change(updated) if active else None
            updated = await self.repo.update(updated, {"next_run_at": due}, session)
        if changed:
            await record_user_action(
                session, user_id, UserAction.schedule_updated, updated, changed
            )
        if not active:
            await self._cancel_waiting(user_id, session)
        elif not updated.alerts_enabled:
            await self._cancel_waiting(user_id, session, scans_only=True)
        await session.commit()
        return updated

    async def _cancel_waiting(
        self, user_id: int, session: AsyncSession, scans_only: bool = False
    ) -> None:
        """Jobs already queued or running go on (D43)."""
        lock = (
            self.checkpoint_repo.lock_waiting_scans
            if scans_only
            else self.checkpoint_repo.lock_waiting
        )
        for checkpoint in await lock(user_id, session):
            job = await self.job_repo.get_by_id(checkpoint.job_id, session)
            await self.job_repo.update(
                job,
                {"status": JobStatus.cancelled, "completed_at": datetime.now(UTC)},
                session,
            )
            await self.checkpoint_repo.delete(checkpoint, session)

    def _due_after_change(self, schedule: Schedule) -> datetime:
        """
        The date rule of `next_run` alone is not enough here: in another zone the
        next date may start within minutes.
        """
        after = datetime.now(UTC)
        if schedule.last_run_at:
            after = max(after, schedule.last_run_at + MIN_GAP_AFTER_RUN)
        return next_run(schedule, after)
