"""
Runs one queued step of a research job (R-JOB-4, 5, 6).

A message names a job and a step number. It runs only if that is the job's next
step and no other delivery holds it, so repeated deliveries change nothing. A
failed step leaves the saved state for the next delivery, and after
JOB_STEP_ATTEMPTS the job fails.
"""

import asyncio
import math
import uuid
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlmodel.ext.asyncio.session import AsyncSession

from src.agent.changes import fingerprint
from src.agent.clients import ResearchClients
from src.agent.enums import ResearchStep
from src.agent.nodes import SCAN_SOURCE_CHARS
from src.agent.state import ResearchState
from src.agent.steps import run_step, state_from_json, state_to_json
from src.alerts.models import Alert
from src.alerts.repository import AlertRepository, ScanSourceRepository
from src.config import settings
from src.costs.pipes import month_of
from src.costs.repository import MonthlyUsageRepository
from src.custom_logging import get_logger
from src.exceptions import ResearchJobError, ServiceError
from src.jobs.enums import JobTask
from src.jobs.exceptions import JobStepBusy, JobStepFailed
from src.jobs.queue import JobQueue
from src.monitoring import correlated
from src.providers.usage import Usage, measure_usage
from src.reports.enums import ReportStatus
from src.reports.models import Report
from src.reports.repository import ReportRepository
from src.research.enums import JobStatus
from src.research.models import Job, JobCheckpoint
from src.research.pipes import publish_step
from src.research.repository import JobCheckpointRepository, JobRepository

log = get_logger(__name__)

SessionFactory = Callable[[], AsyncSession]
ClientsFactory = Callable[[], AbstractAsyncContextManager[ResearchClients]]


@dataclass(frozen=True)
class Claim:
    """The right to run one step."""

    job_id: uuid.UUID  # as messages and logs name it
    job_pk: int
    sequence: int
    step: ResearchStep
    state: dict
    attempt: int
    token: uuid.UUID


class ResearchStepService:
    """
    Runs outside a request and for minutes, so it takes a session factory and
    holds no transaction while a step runs.
    """

    def __init__(
        self,
        job_repo: JobRepository | None = None,
        checkpoint_repo: JobCheckpointRepository | None = None,
        report_repo: ReportRepository | None = None,
        alert_repo: AlertRepository | None = None,
        scan_source_repo: ScanSourceRepository | None = None,
        usage_repo: MonthlyUsageRepository | None = None,
    ) -> None:
        self.job_repo = job_repo or JobRepository()
        self.checkpoint_repo = checkpoint_repo or JobCheckpointRepository()
        self.report_repo = report_repo or ReportRepository()
        self.alert_repo = alert_repo or AlertRepository()
        self.scan_source_repo = scan_source_repo or ScanSourceRepository()
        self.usage_repo = usage_repo or MonthlyUsageRepository()

    async def run_step(
        self,
        job_id: uuid.UUID,
        sequence: int,
        queue: JobQueue,
        session_factory: SessionFactory,
        research_clients: ClientsFactory,
    ) -> None:
        """
        Returns when the message needs no further delivery. Raises JobStepBusy
        or JobStepFailed when it does.
        """
        with correlated(job_id):
            await self._handle(
                job_id, sequence, queue, session_factory, research_clients
            )

    async def _handle(
        self,
        job_id: uuid.UUID,
        sequence: int,
        queue: JobQueue,
        session_factory: SessionFactory,
        research_clients: ClientsFactory,
    ) -> None:
        async with session_factory() as session:
            claim, unpublished = await self._claim(job_id, sequence, session)
        if unpublished is not None:
            await self._publish(job_id, unpublished, queue, session_factory)
        if claim is None:
            if unpublished is None:  # saved, but its emails may not be queued
                await self._queue_delivery(job_id, queue, session_factory)
            return

        try:
            with measure_usage() as usage:
                try:
                    async with asyncio.timeout(settings.JOB_STEP_TIMEOUT_SECONDS):
                        async with research_clients() as clients:
                            state, next_step = await run_step(
                                claim.step, state_from_json(claim.state), clients
                            )
                finally:  # a failed or discarded attempt was paid for too
                    await self._record_usage(job_id, usage, session_factory)
            # A result that cannot be saved is a failed attempt too.
            async with session_factory() as session:
                saved = await self._save(claim, state, next_step, session)
        except Exception as exc:  # whatever went wrong, the attempt is recorded
            # Without usable sources, another attempt would find the same.
            final = isinstance(exc, ResearchJobError) or (
                claim.attempt >= settings.JOB_STEP_ATTEMPTS
            )
            log.warning(
                "research.step.failed",
                job_id=str(job_id),
                step=str(claim.step),
                attempt=claim.attempt,
                final=final,
                error=str(exc) or type(exc).__name__,
                exc_info=True,
            )
            async with session_factory() as session:
                await self._record_failure(claim, final, session)
            if final:
                log.error(
                    "research.job.failed",
                    job_id=str(job_id),
                    step=str(claim.step),
                    exc_info=exc,
                )
            if final:
                return
            raise JobStepFailed() from exc

        log.info(
            "research.step.completed" if saved else "research.step.discarded",
            job_id=str(job_id),
            step=str(claim.step),
            next_step=str(next_step) if next_step else None,
            model_calls=usage.calls,
            cost_usd=round(usage.cost_usd, 6),
        )
        if not saved:
            return
        if next_step:
            await self._publish(job_id, sequence + 1, queue, session_factory)
        else:
            await self._queue_delivery(job_id, queue, session_factory)

    async def _claim(
        self, job_id: uuid.UUID, sequence: int, session: AsyncSession
    ) -> tuple[Claim | None, int | None]:
        """(the step to run, if any; a step number whose message must be sent)."""
        job_pk = await self.job_repo.pk_of(job_id, session)
        if job_pk is None:  # deleted with its competitor
            return None, None
        checkpoint = await self.checkpoint_repo.lock(job_pk, session)
        if checkpoint is None:  # finished
            return None, None
        if sequence != checkpoint.sequence:
            # The step before this one is done but the next was never queued.
            lost = sequence == checkpoint.sequence - 1 and not checkpoint.published
            return None, checkpoint.sequence if lost else None

        now = datetime.now(UTC)
        if checkpoint.lease_until and checkpoint.lease_until > now:
            wait = (checkpoint.lease_until - now).total_seconds()
            raise JobStepBusy(retry_after=math.ceil(wait))
        job = await self.job_repo.get_by_id(job_pk, session)
        if checkpoint.attempts >= settings.JOB_STEP_ATTEMPTS:
            # Every attempt ended without a word, as a killed process does.
            await self._fail(job, checkpoint, session)
            await session.commit()
            log.error(
                "research.job.failed",
                job_id=str(job_id),
                step=checkpoint.step,
                reason="attempts_exhausted",
            )
            return None, None

        checkpoint.attempts += 1
        checkpoint.lease_token = uuid.uuid4()
        checkpoint.lease_until = now + timedelta(seconds=settings.JOB_LEASE_SECONDS)
        checkpoint.published = True  # evidently
        claim = Claim(
            job_id=job_id,
            job_pk=job_pk,
            sequence=sequence,
            step=ResearchStep(checkpoint.step),
            state=checkpoint.state,
            attempt=checkpoint.attempts,
            token=checkpoint.lease_token,
        )
        session.add(checkpoint)
        await self.job_repo.update(
            job,
            {"status": JobStatus.running, "started_at": job.started_at or now},
            session,
        )
        await session.commit()
        return claim, None

    async def _record_usage(
        self, job_id: uuid.UUID, usage: Usage, session_factory: SessionFactory
    ) -> None:
        """
        Adds one attempt's use to the job and the month (R-OPS-5). It never
        fails the step: the research matters more than the count.
        """
        if usage == Usage():
            return
        try:
            async with session_factory() as session:
                job_pk = await self.job_repo.pk_of(job_id, session)
                if job_pk is not None:
                    await self.job_repo.add_usage(job_pk, usage, session)
                month = month_of(datetime.now(UTC))
                await self.usage_repo.add(month, usage, session)
                await session.commit()
        except Exception as exc:  # whatever it is, the step goes on
            log.error(
                "cost.record.failed",
                job_id=str(job_id),
                cost_usd=round(usage.cost_usd, 6),
                error=type(exc).__name__,
            )

    async def _owned(self, claim: Claim, session: AsyncSession) -> JobCheckpoint | None:
        """The checkpoint, unless another delivery has taken the step over."""
        checkpoint = await self.checkpoint_repo.lock(claim.job_pk, session)
        if checkpoint is None or checkpoint.lease_token != claim.token:
            return None
        return checkpoint

    async def _save(
        self,
        claim: Claim,
        state: ResearchState,
        next_step: ResearchStep | None,
        session: AsyncSession,
    ) -> bool:
        """The finished step and, after the last, its results, in one transaction."""
        checkpoint = await self._owned(claim, session)
        if checkpoint is None:
            return False
        if next_step:
            checkpoint.step = next_step
            checkpoint.sequence += 1
            checkpoint.state = state_to_json(state)
            checkpoint.published = False
            checkpoint.attempts = 0
            checkpoint.lease_token = None
            checkpoint.lease_until = None
            session.add(checkpoint)
        else:
            job = await self.job_repo.get_by_id(claim.job_pk, session)
            final = state_to_json(state)
            if claim.step == ResearchStep.scan:
                await self._save_alerts(job, final, session)
            else:
                await self._save_report(job, state, final, session)
            await self.job_repo.update(
                job,
                {"status": JobStatus.completed, "completed_at": datetime.now(UTC)},
                session,
            )
            await self.checkpoint_repo.delete(checkpoint, session)
        await session.commit()
        return True

    async def _save_report(
        self, job: Job, state: ResearchState, final: dict, session: AsyncSession
    ) -> None:
        await self.report_repo.create(
            Report(
                user_id=job.user_id,
                competitor_id=job.competitor_id,
                job_id=job.id,
                content=final["report_content"],
                quality_score=state["quality_score"] if state["is_graded"] else None,
                sources_count=len(state["validated_sources"]),
                status=ReportStatus.completed,
                email_pending=True,
            ),
            session,
        )
        # Where later scans start from. A page here may come from the cache, so it
        # never replaces what a scan has read since.
        await self.scan_source_repo.remember(
            job.competitor_id,
            {
                source["url"]: fingerprint(source["content"][:SCAN_SOURCE_CHARS])
                for source in final["validated_sources"]
            },
            session,
            replace=False,
        )

    async def _save_alerts(self, job: Job, final: dict, session: AsyncSession) -> None:
        for change in final.get("changes", []):
            await self.alert_repo.create(
                Alert(
                    user_id=job.user_id,
                    competitor_id=job.competitor_id,
                    job_id=job.id,
                    signal_type=change["signal_type"],
                    content=change["summary"],
                    source_url=change["source_url"],
                    email_pending=True,
                ),
                session,
            )
        await self.scan_source_repo.remember(
            job.competitor_id, final.get("new_fingerprints", {}), session
        )

    async def _record_failure(
        self, claim: Claim, final: bool, session: AsyncSession
    ) -> None:
        checkpoint = await self._owned(claim, session)
        if checkpoint is None:
            return
        if final:
            job = await self.job_repo.get_by_id(claim.job_pk, session)
            await self._fail(job, checkpoint, session)
        else:
            checkpoint.lease_token = None
            checkpoint.lease_until = None
            session.add(checkpoint)
        await session.commit()

    async def _fail(
        self, job: Job, checkpoint: JobCheckpoint, session: AsyncSession
    ) -> None:
        await self.job_repo.update(
            job,
            {"status": JobStatus.failed, "completed_at": datetime.now(UTC)},
            session,
        )
        await self.checkpoint_repo.delete(checkpoint, session)

    async def _publish(
        self,
        job_id: uuid.UUID,
        sequence: int,
        queue: JobQueue,
        session_factory: SessionFactory,
    ) -> None:
        try:
            await publish_step(queue, job_id, sequence)
        except ServiceError as exc:
            # Delivering the current message again sends this one.
            raise JobStepFailed() from exc
        async with session_factory() as session:
            job_pk = await self.job_repo.pk_of(job_id, session)
            if job_pk is not None:
                await self.checkpoint_repo.mark_published(job_pk, sequence, session)
            await session.commit()

    async def _queue_delivery(
        self, job_id: uuid.UUID, queue: JobQueue, session_factory: SessionFactory
    ) -> None:
        """Ask for the job's report or alerts to be emailed, if not yet tried."""
        async with session_factory() as session:
            job_pk = await self.job_repo.pk_of(job_id, session)
            if job_pk is None:
                return
            report = await self.report_repo.get_unsent_by_job(job_pk, session)
            alert_ids = await self.alert_repo.list_unsent_by_job(job_pk, session)
        messages = [
            (JobTask.alert_delivery, "alert_id", alert_id) for alert_id in alert_ids
        ]
        if report is not None:
            messages.append((JobTask.report_delivery, "report_id", report.uuid))
        for task, key, record_id in messages:
            try:
                await queue.publish(
                    task, {key: str(record_id)}, dedup_id=f"delivery-{record_id}"
                )
            except ServiceError as exc:
                # Delivering the current message again sends this one.
                raise JobStepFailed() from exc
