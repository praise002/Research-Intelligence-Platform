"""
Emails one saved record, a report or an alert, as a queued job.

A delivery that fails is repeated, JOB_STEP_ATTEMPTS times in all. A sent email
is never sent again, and the record is kept whatever happens to it. A regular
sweep queues the records whose message was lost.

A record has `job_uuid`, `email_pending`, `delivery_attempts`,
`delivery_lease_until` and `delivered_at`; its repository has `lock`, `list_stranded` and `update`.
"""

import asyncio
import math
import uuid
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlmodel.ext.asyncio.session import AsyncSession

from src.config import settings
from src.custom_logging import get_logger
from src.exceptions import ServiceError
from src.jobs.enums import JobTask
from src.jobs.exceptions import JobStepBusy, JobStepFailed
from src.jobs.queue import JobQueue
from src.monitoring import correlated

log = get_logger(__name__)

SWEEP_BATCH = 100


@dataclass(frozen=True)
class Email:
    """What one attempt sends."""

    send: Callable[[], Awaitable[None]]
    attempt: int
    job_id: uuid.UUID | None  # the job that made the record


class EmailDeliveryService(ABC):
    """Runs outside a request, and holds no transaction while the email is sent."""

    kind: str  # names the record in logs and queue messages
    task: JobTask

    def __init__(self, repo) -> None:
        self.repo = repo

    @abstractmethod
    def compose(self, record) -> Callable[[], Awaitable[None]]:
        """The send of this record's email, holding no database object."""

    async def deliver(
        self, record_id: uuid.UUID, session_factory: Callable[[], AsyncSession]
    ) -> None:
        """
        Returns when the message needs no further delivery. Raises JobStepBusy
        or JobStepFailed when it does.
        """
        async with session_factory() as session:
            email = await self._claim(record_id, session)
        if email is None:
            return
        # Logged under the job's ID, so one search finds the job and its email.
        with correlated(email.job_id):
            await self._send(record_id, email, session_factory)

    async def _send(
        self,
        record_id: uuid.UUID,
        email: Email,
        session_factory: Callable[[], AsyncSession],
    ) -> None:
        context = {f"{self.kind}_id": str(record_id)}
        try:
            async with asyncio.timeout(settings.EMAIL_TIMEOUT_SECONDS):
                await email.send()
        except Exception as exc:  # whatever went wrong, the attempt is spent
            final = email.attempt >= settings.JOB_STEP_ATTEMPTS
            # Only the kind of error: its text can hold the recipient's address.
            log.error(
                f"{self.kind}.delivery.failed",
                **context,
                attempt=email.attempt,
                final=final,
                error=type(exc.__cause__ or exc).__name__,
            )
            async with session_factory() as session:
                await self._release(record_id, session, {"email_pending": not final})
            if final:
                return
            raise JobStepFailed() from None  # the cause holds that text too

        async with session_factory() as session:
            await self._release(
                record_id,
                session,
                {"email_pending": False, "delivered_at": datetime.now(UTC)},
            )
        log.info(f"{self.kind}.delivery.sent", **context)

    async def queue_stranded(
        self, queue: JobQueue, session_factory: Callable[[], AsyncSession]
    ) -> None:
        """
        Queue the records still unsent after DELIVERY_SWEEP_AFTER_SECONDS: their
        message was never queued, or the queue stopped delivering it. A message
        too many is harmless. If the queue is down, the next sweep tries again.
        """
        now = datetime.now(UTC)
        cutoff = now - timedelta(seconds=settings.DELIVERY_SWEEP_AFTER_SECONDS)
        async with session_factory() as session:
            stranded = await self.repo.list_stranded(cutoff, now, SWEEP_BATCH, session)
        for record_id, attempts in stranded:
            try:
                await queue.publish(
                    self.task,
                    {f"{self.kind}_id": str(record_id)},
                    # New each sweep, so the queue does not drop it as a repeat.
                    dedup_id=f"sweep-{record_id}-{attempts}-{int(now.timestamp())}",
                )
            except ServiceError:
                log.warning(f"{self.kind}.sweep.queue_unavailable")
                return
        if stranded:
            log.info(f"{self.kind}.sweep.queued", count=len(stranded))

    async def _claim(self, record_id: uuid.UUID, session: AsyncSession) -> Email | None:
        """The email to send, unless there is nothing left to do."""
        record = await self.repo.lock(record_id, session)
        if record is None or not record.email_pending:  # deleted, sent or given up
            return None
        now = datetime.now(UTC)
        if record.delivery_lease_until and record.delivery_lease_until > now:
            wait = (record.delivery_lease_until - now).total_seconds()
            raise JobStepBusy(retry_after=math.ceil(wait))
        if record.delivery_attempts >= settings.JOB_STEP_ATTEMPTS:
            # The last attempt ended without a word, as a killed process does.
            with correlated(record.job_uuid):
                log.error(
                    f"{self.kind}.delivery.abandoned",
                    **{f"{self.kind}_id": str(record_id)},
                )
            await self.repo.update(record, {"email_pending": False}, session)
            await session.commit()
            return None

        email = Email(
            send=self.compose(record),
            attempt=record.delivery_attempts + 1,
            job_id=record.job_uuid,
        )
        await self.repo.update(
            record,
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
        self, record_id: uuid.UUID, session: AsyncSession, outcome: dict
    ) -> None:
        record = await self.repo.lock(record_id, session)
        if record is None:
            return
        await self.repo.update(
            record, {"delivery_lease_until": None, **outcome}, session
        )
        await session.commit()
