"""
Starts the research of due schedules (R-SCH-2) and the daily alert scans
(R-SCH-4), on a timer.

A due schedule's jobs are saved in the same transaction that moves its next run
on, so it starts once however often the timer fires. The jobs are then queued in
groups, one group per interval; one that cannot be queued waits for the next tick.

Scans only take the room research leaves in the current group, so they never
delay it; the rest wait for a later tick.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlmodel.ext.asyncio.session import AsyncSession

from src.alerts.repository import AlertRepository, ScanSourceRepository
from src.competitors.pipes import is_searching
from src.competitors.repository import CompetitorRepository
from src.config import settings
from src.custom_logging import get_logger
from src.exceptions import ServiceError
from src.jobs.queue import JobQueue
from src.reports.repository import ReportRepository
from src.research.creation import add_job
from src.research.enums import TriggerSource
from src.research.pipes import interval_start, publish_step, release_times
from src.research.repository import JobCheckpointRepository, JobRepository
from src.schedule.models import Schedule
from src.schedule.pipes import next_run
from src.schedule.repository import ScheduleRepository

log = get_logger(__name__)

# Per tick, so one call ends well within a function's time limit.
SCHEDULE_BATCH = 500
RELEASE_BATCH = 100
KNOWN_ALERTS = 30  # how many earlier alerts a scan is told about


class ScheduledResearchService:
    """Runs outside a request, and holds no transaction while it publishes."""

    def __init__(
        self,
        schedule_repo: ScheduleRepository | None = None,
        competitor_repo: CompetitorRepository | None = None,
        job_repo: JobRepository | None = None,
        checkpoint_repo: JobCheckpointRepository | None = None,
        report_repo: ReportRepository | None = None,
        alert_repo: AlertRepository | None = None,
        scan_source_repo: ScanSourceRepository | None = None,
    ) -> None:
        self.schedule_repo = schedule_repo or ScheduleRepository()
        self.competitor_repo = competitor_repo or CompetitorRepository()
        self.job_repo = job_repo or JobRepository()
        self.checkpoint_repo = checkpoint_repo or JobCheckpointRepository()
        self.report_repo = report_repo or ReportRepository()
        self.alert_repo = alert_repo or AlertRepository()
        self.scan_source_repo = scan_source_repo or ScanSourceRepository()

    async def dispatch(
        self,
        queue: JobQueue,
        session_factory: Callable[[], AsyncSession],
        now: datetime | None = None,
    ) -> None:
        """Safe to repeat and to run twice at once."""
        now = now or datetime.now(UTC)
        failed: list[int] = []  # left for the next tick
        for _ in range(SCHEDULE_BATCH):
            async with session_factory() as session:
                schedule = await self.schedule_repo.lock_next_due(now, failed, session)
                if schedule is None:
                    break
                schedule_id, public_id = schedule.id, schedule.uuid
                try:
                    await self._start(schedule, now, session)
                except Exception:  # whatever it is, the others still run
                    log.error(
                        "schedule.failed",
                        schedule_id=str(public_id),
                        exc_info=True,
                    )
                    failed.append(schedule_id)
        async with session_factory() as session:
            await self._start_due_scans(now, session)
        await self._release(now, queue, session_factory)

    async def _start(
        self, schedule: Schedule, now: datetime, session: AsyncSession
    ) -> None:
        """Create the jobs of one due schedule and move it on."""
        competitors = []
        if schedule.next_run_at is not None:  # else it only needs a next run
            competitors = [
                item
                for item in await self.competitor_repo.list_all_with_sources(
                    schedule.user_id, session
                )
                if not is_searching(item)  # its pages are not saved yet
            ]
        if competitors:
            await self.checkpoint_repo.lock_release_times(session)
            interval = timedelta(minutes=settings.SCHEDULE_GROUP_INTERVAL_MINUTES)
            taken = await self.checkpoint_repo.count_by_release_time(
                now - interval, session
            )
            times = release_times(
                len(competitors),
                now,
                taken,
                settings.SCHEDULE_GROUP_SIZE,
                interval,
            )
            for competitor, release_at in zip(competitors, times, strict=True):
                await add_job(
                    competitor,
                    TriggerSource.schedule,
                    release_at,
                    self.job_repo,
                    self.checkpoint_repo,
                    session,
                )
            schedule.last_run_at = now
            log.info(
                "schedule.started",
                schedule_id=str(schedule.uuid),
                jobs=len(competitors),
            )
        await self.schedule_repo.update(
            schedule, {"next_run_at": next_run(schedule, now)}, session
        )
        await session.commit()

    async def _start_due_scans(self, now: datetime, session: AsyncSession) -> None:
        """As many due scans as the current group still has room for."""
        await self.checkpoint_repo.lock_release_times(session)
        interval = timedelta(minutes=settings.SCHEDULE_GROUP_INTERVAL_MINUTES)
        slot = interval_start(now, interval)
        taken = await self.checkpoint_repo.count_by_release_time(slot, session)
        room = settings.SCHEDULE_GROUP_SIZE - taken.get(slot, 0)
        if room <= 0:
            return
        since = now - timedelta(hours=settings.ALERT_SCAN_INTERVAL_HOURS)
        due = await self.job_repo.list_due_for_scan(since, room, session)
        for competitor_id, competitor_uuid in due:
            try:
                async with session.begin_nested():  # undone alone if it fails
                    await self._start_scan(competitor_id, slot, now, session)
            except Exception:  # whatever it is, the others still run
                log.error(
                    "alerts.scan.not_started",
                    competitor_id=str(competitor_uuid),
                    exc_info=True,
                )
        if due:
            log.info("alerts.scans.due", competitors=len(due))
        await session.commit()

    async def _start_scan(
        self,
        competitor_id: int,
        release_at: datetime,
        now: datetime,
        session: AsyncSession,
    ) -> None:
        competitor = await self.competitor_repo.get_by_id(competitor_id, session)
        if competitor is None:
            return
        context = {
            "last_report": await self.report_repo.latest_content(
                competitor_id, session
            ),
            "known_alerts": await self.alert_repo.recent_contents(
                competitor_id, KNOWN_ALERTS, session
            ),
            "seen_sources": await self.scan_source_repo.fingerprints(
                competitor_id, session
            ),
        }
        await add_job(
            competitor,
            TriggerSource.alert,
            release_at,
            self.job_repo,
            self.checkpoint_repo,
            session,
            created_at=now,
            scan_context=context,
        )

    async def _release(
        self,
        now: datetime,
        queue: JobQueue,
        session_factory: Callable[[], AsyncSession],
    ) -> None:
        async with session_factory() as session:
            releasable = await self.checkpoint_repo.list_releasable(
                now, RELEASE_BATCH, session
            )
        for job_pk, job_id in releasable:
            if not await self._publish(job_pk, job_id, queue, session_factory):
                return

    async def _publish(
        self,
        job_pk: int,
        job_id: uuid.UUID,
        queue: JobQueue,
        session_factory: Callable[[], AsyncSession],
    ) -> bool:
        try:
            await publish_step(queue, job_id, 0)
        except ServiceError:
            log.warning("schedule.release.queue_unavailable")
            return False
        async with session_factory() as session:
            await self.checkpoint_repo.mark_published(job_pk, 0, session)
            await session.commit()
        return True
