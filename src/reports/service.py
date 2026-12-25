"""Business logic for reading and rating reports. The research job writes them."""

import uuid
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlmodel.ext.asyncio.session import AsyncSession

from src.audit.enums import UserAction
from src.audit.recorder import record_user_action
from src.custom_logging import get_logger
from src.exceptions import NotFound, ServiceError
from src.jobs.enums import JobTask
from src.jobs.queue import JobQueue
from src.reports.enums import DeliveryStatus
from src.reports.exceptions import FeedbackAlreadyExists, ReportNotResendable
from src.reports.models import (
    FEEDBACK_REPORT_CONSTRAINT,
    FEEDBACK_REPORT_FOREIGN_KEY,
    Feedback,
    Report,
)
from src.reports.repository import FeedbackRepository, ReportRepository

log = get_logger(__name__)


class ReportService:
    def __init__(
        self,
        report_repo: ReportRepository | None = None,
        feedback_repo: FeedbackRepository | None = None,
    ) -> None:
        self.report_repo = report_repo or ReportRepository()
        self.feedback_repo = feedback_repo or FeedbackRepository()

    async def list_reports(
        self,
        user_id: int,
        query: str | None,
        limit: int,
        offset: int,
        session: AsyncSession,
    ) -> tuple[list[Report], int]:
        """With a `query`, only the reports whose text matches it."""
        items = await self.report_repo.list_by_user(
            user_id, query, limit, offset, session
        )
        total = await self.report_repo.count_by_user(user_id, query, session)
        return items, total

    async def get_owned(
        self, report_id: uuid.UUID, user_id: int, session: AsyncSession
    ) -> Report:
        """Another user's report is "not found", so IDs cannot be probed."""
        report = await self.report_repo.get_by_uuid(report_id, session)
        if not report or report.user_id != user_id:
            raise NotFound("Report not found")
        return report

    def get_feedback(self, report: Report) -> Feedback:
        if report.feedback is None:
            raise NotFound("Feedback not found")
        return report.feedback

    async def add_feedback(
        self, report: Report, rating: int, comment: str | None, session: AsyncSession
    ) -> Feedback:
        """One rating per report (R-REP-5)."""
        if report.feedback is not None:
            raise FeedbackAlreadyExists()
        try:
            feedback = await self.feedback_repo.create(
                Feedback(
                    report_id=report.id,
                    user_id=report.user_id,
                    rating=rating,
                    comment=comment,
                ),
                session,
            )
        except IntegrityError as exc:
            await session.rollback()
            if FEEDBACK_REPORT_CONSTRAINT in str(exc.orig):  # rated meanwhile
                raise FeedbackAlreadyExists() from exc
            if FEEDBACK_REPORT_FOREIGN_KEY in str(exc.orig):  # deleted meanwhile
                raise NotFound("Report not found") from exc
            raise
        await record_user_action(
            session, report.user_id, UserAction.report_rated, report
        )
        await session.commit()
        return feedback

    async def request_resend(
        self, report: Report, queue: JobQueue, session: AsyncSession
    ) -> Report:
        """
        Sends a report again that was given up on (R-RSD-2). The row is locked
        while its state is read, so two requests together queue one message.
        """
        locked = await self.report_repo.lock(report.uuid, session)
        if locked is None:  # deleted meanwhile
            raise NotFound("Report not found")
        if locked.delivery_status != DeliveryStatus.not_sent:
            await session.rollback()
            raise ReportNotResendable()
        await self.report_repo.update(
            locked,
            {
                "email_pending": True,
                "delivery_attempts": 0,
                "delivery_lease_until": None,
            },
            session,
        )
        await record_user_action(
            session, locked.user_id, UserAction.report_resent, locked
        )
        report_id = locked.uuid
        await session.commit()
        try:
            await queue.publish(
                JobTask.report_delivery,
                {"report_id": str(report_id)},
                # Never the same twice, so the queue does not drop a later resend.
                dedup_id=f"resend-{report_id}-{int(datetime.now(UTC).timestamp())}",
            )
        except ServiceError:
            # Still pending: the sweep queues it.
            log.warning("report.resend.queue_unavailable", report_id=str(report_id))
        return locked
