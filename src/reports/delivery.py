"""
Emails one finished report (R-REP-2, R-REP-3), as a queued job.

A delivery that fails is repeated, JOB_STEP_ATTEMPTS times in all. A sent report
is never sent again, and the report is kept whatever happens to its email. A
regular sweep queues the reports whose message was lost.
"""

import asyncio
import math
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlmodel.ext.asyncio.session import AsyncSession

from src.config import settings
from src.custom_logging import get_logger
from src.exceptions import ServiceError
from src.jobs.enums import JobTask
from src.jobs.exceptions import JobStepBusy, JobStepFailed
from src.jobs.queue import JobQueue
from src.mail import send_report_email
from src.reports.repository import ReportRepository

log = get_logger(__name__)

SWEEP_BATCH = 100


@dataclass(frozen=True)
class Email:
    """What one attempt sends."""

    recipient: str
    competitor_name: str
    content: str
    attempt: int


class ReportDeliveryService:
    """Runs outside a request, and holds no transaction while the email is sent."""

    def __init__(self, report_repo: ReportRepository | None = None) -> None:
        self.report_repo = report_repo or ReportRepository()

    async def deliver(
        self, report_id: uuid.UUID, session_factory: Callable[[], AsyncSession]
    ) -> None:
        """
        Returns when the message needs no further delivery. Raises JobStepBusy
        or JobStepFailed when it does.
        """
        async with session_factory() as session:
            email = await self._claim(report_id, session)
        if email is None:
            return

        try:
            async with asyncio.timeout(settings.EMAIL_TIMEOUT_SECONDS):
                await send_report_email(
                    email.recipient,
                    email.competitor_name,
                    email.content,
                    idempotency_key=f"report-{report_id}",
                )
        except Exception as exc:  # whatever went wrong, the attempt is spent
            final = email.attempt >= settings.JOB_STEP_ATTEMPTS
            # Only the kind of error: its text can hold the recipient's address.
            log.error(
                "report.delivery.failed",
                report_id=str(report_id),
                attempt=email.attempt,
                final=final,
                error=type(exc.__cause__ or exc).__name__,
            )
            async with session_factory() as session:
                await self._release(report_id, session, {"email_pending": not final})
            if final:
                return
            raise JobStepFailed() from None  # the cause holds that text too

        async with session_factory() as session:
            await self._release(
                report_id,
                session,
                {"email_pending": False, "delivered_at": datetime.now(UTC)},
            )
        log.info("report.delivery.sent", report_id=str(report_id))

    async def queue_stranded(
        self, queue: JobQueue, session_factory: Callable[[], AsyncSession]
    ) -> None:
        """
        Queue the reports still unsent after DELIVERY_SWEEP_AFTER_SECONDS: their
        message was never queued, or the queue stopped delivering it. A message
        too many is harmless. If the queue is down, the next sweep tries again.
        """
        now = datetime.now(UTC)
        cutoff = now - timedelta(seconds=settings.DELIVERY_SWEEP_AFTER_SECONDS)
        async with session_factory() as session:
            stranded = await self.report_repo.list_stranded(
                cutoff, now, SWEEP_BATCH, session
            )
        for report_id, attempts in stranded:
            try:
                await queue.publish(
                    JobTask.report_delivery,
                    {"report_id": str(report_id)},
                    # New each sweep, so the queue does not drop it as a repeat.
                    dedup_id=f"sweep-{report_id}-{attempts}-{int(now.timestamp())}",
                )
            except ServiceError:
                log.warning("report.sweep.queue_unavailable")
                return
        if stranded:
            log.info("report.sweep.queued", count=len(stranded))

    async def _claim(self, report_id: uuid.UUID, session: AsyncSession) -> Email | None:
        """The email to send, unless there is nothing left to do."""
        report = await self.report_repo.lock(report_id, session)
        if report is None or not report.email_pending:  # deleted, sent or given up
            return None
        now = datetime.now(UTC)
        if report.delivery_lease_until and report.delivery_lease_until > now:
            wait = (report.delivery_lease_until - now).total_seconds()
            raise JobStepBusy(retry_after=math.ceil(wait))
        if report.delivery_attempts >= settings.JOB_STEP_ATTEMPTS:
            # The last attempt ended without a word, as a killed process does.
            log.error("report.delivery.abandoned", report_id=str(report_id))
            await self.report_repo.update(report, {"email_pending": False}, session)
            await session.commit()
            return None

        email = Email(
            recipient=report.user.email,
            competitor_name=report.competitor.name,
            content=report.content,
            attempt=report.delivery_attempts + 1,
        )
        await self.report_repo.update(
            report,
            {
                "delivery_attempts": email.attempt,
                "delivery_lease_until": now
                + timedelta(seconds=settings.JOB_LEASE_SECONDS),
            },
            session,
        )
        await session.commit()
        return email

    async def _release(
        self, report_id: uuid.UUID, session: AsyncSession, outcome: dict
    ) -> None:
        report = await self.report_repo.lock(report_id, session)
        if report is None:
            return
        await self.report_repo.update(
            report, {"delivery_lease_until": None, **outcome}, session
        )
        await session.commit()
