"""Business logic for reading and rating reports. The research job writes them."""

import uuid

from sqlalchemy.exc import IntegrityError
from sqlmodel.ext.asyncio.session import AsyncSession

from src.audit.enums import UserAction
from src.audit.recorder import record_user_action
from src.exceptions import NotFound
from src.reports.exceptions import FeedbackAlreadyExists
from src.reports.models import (
    FEEDBACK_REPORT_CONSTRAINT,
    FEEDBACK_REPORT_FOREIGN_KEY,
    Feedback,
    Report,
)
from src.reports.repository import FeedbackRepository, ReportRepository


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
        user_id: uuid.UUID,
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
        self, report_id: uuid.UUID, user_id: uuid.UUID, session: AsyncSession
    ) -> Report:
        """Another user's report is "not found", so IDs cannot be probed."""
        report = await self.report_repo.get_by_id(report_id, session)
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
