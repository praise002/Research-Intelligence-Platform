"""Data access for reports."""

import uuid
from datetime import datetime

from sqlalchemy import ColumnElement, literal_column
from sqlalchemy.orm import defer, selectinload
from sqlmodel import col, exists, func, or_, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.config import settings
from src.reports.models import Feedback, Report
from src.repositories.base_repository import BaseRepository

# Written into the SQL, not sent as a value, so that the search index applies.
SEARCH_LANGUAGE = literal_column("'english'")


def _needs_review() -> ColumnElement[bool]:
    """Scored below the quality bar, or rated low (R-OPS-4)."""
    rated_low = exists().where(
        col(Feedback.report_id) == col(Report.id),
        col(Feedback.rating) <= settings.REVIEW_MAX_RATING,
    )
    low_score = col(Report.quality_score) < settings.QUALITY_SCORE_THRESHOLD
    return or_(low_score, rated_low)


class ReportRepository(BaseRepository[Report]):
    """Reports, listed per owning user except in the admin review list."""

    def __init__(self) -> None:
        super().__init__(Report)

    async def get_by_uuid(
        self, public_id: uuid.UUID, session: AsyncSession
    ) -> Report | None:
        """Loads competitor and feedback too: lazy loading fails under async."""
        result = await session.exec(
            select(Report)
            .where(Report.uuid == public_id)
            .options(
                selectinload(Report.competitor),  # type: ignore[arg-type]
                selectinload(Report.feedback),  # type: ignore[arg-type]
            )
        )
        return result.first()

    async def list_for_review(
        self, limit: int, offset: int, session: AsyncSession
    ) -> list[Report]:
        """Every user's reports to review, newest first, without their text."""
        result = await session.exec(
            select(Report)
            .where(_needs_review())
            .options(
                selectinload(Report.competitor),  # type: ignore[arg-type]
                selectinload(Report.feedback),  # type: ignore[arg-type]
                defer(Report.content, raiseload=True),  # type: ignore[arg-type]
            )
            .order_by(col(Report.created_at).desc(), col(Report.id))
            .limit(limit)
            .offset(offset)
        )
        return list(result.all())

    async def count_for_review(self, session: AsyncSession) -> int:
        result = await session.exec(
            select(func.count()).select_from(Report).where(_needs_review())
        )
        return result.one()

    async def get_for_review(
        self, public_id: uuid.UUID, session: AsyncSession
    ) -> Report | None:
        """The report in full, only if it is one to review."""
        result = await session.exec(
            select(Report)
            .where(Report.uuid == public_id, _needs_review())
            .options(
                selectinload(Report.competitor),  # type: ignore[arg-type]
                selectinload(Report.feedback),  # type: ignore[arg-type]
            )
        )
        return result.first()

    async def latest_content(
        self, competitor_id: int, session: AsyncSession
    ) -> str | None:
        """The text of the competitor's newest report."""
        result = await session.exec(
            select(Report.content)
            .where(Report.competitor_id == competitor_id)
            .order_by(Report.created_at.desc(), Report.id)  # type: ignore[union-attr]
            .limit(1)
        )
        return result.first()

    async def lock(self, public_id: uuid.UUID, session: AsyncSession) -> Report | None:
        """
        Held until the transaction ends, so two deliveries take turns. Loads
        the owner and competitor, whom the email names.
        """
        result = await session.exec(
            select(Report)
            .where(Report.uuid == public_id)
            .options(
                selectinload(Report.user),  # type: ignore[arg-type]
                selectinload(Report.competitor),  # type: ignore[arg-type]
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return result.first()

    async def get_unsent_by_job(
        self, job_id: int, session: AsyncSession
    ) -> Report | None:
        """The job's report, if it is to be emailed and has not been tried yet."""
        result = await session.exec(
            select(Report).where(
                Report.job_id == job_id,
                Report.email_pending,
                Report.delivery_attempts == 0,
            )
        )
        return result.first()

    async def list_stranded(
        self,
        created_before: datetime,
        now: datetime,
        limit: int,
        session: AsyncSession,
    ) -> list[tuple[uuid.UUID, int]]:
        """
        (id, attempts) of reports still to be emailed that no delivery is
        sending, oldest first.
        """
        result = await session.exec(
            select(Report.uuid, Report.delivery_attempts)
            .where(
                Report.email_pending,
                Report.created_at < created_before,  # type: ignore[operator]
                or_(
                    Report.delivery_lease_until == None,  # noqa: E711
                    Report.delivery_lease_until < now,  # type: ignore[operator]
                ),
            )
            .order_by(Report.created_at)  # type: ignore[arg-type]
            .limit(limit)
        )
        return list(result.all())

    async def list_by_user(
        self,
        user_id: int,
        query: str | None,
        limit: int,
        offset: int,
        session: AsyncSession,
    ) -> list[Report]:
        """Newest first. The body is not loaded: lists never show it."""
        result = await session.exec(
            select(Report)
            .where(*self._owned_and_matching(user_id, query))
            .options(
                selectinload(Report.competitor),  # type: ignore[arg-type]
                defer(Report.content, raiseload=True),  # type: ignore[arg-type]
            )
            .order_by(Report.created_at.desc(), Report.id)  # type: ignore[union-attr]
            .limit(limit)
            .offset(offset)
        )
        return list(result.all())

    async def count_by_user(
        self, user_id: int, query: str | None, session: AsyncSession
    ) -> int:
        result = await session.exec(
            select(func.count())
            .select_from(Report)
            .where(*self._owned_and_matching(user_id, query))
        )
        return result.one()

    def _owned_and_matching(
        self, user_id: int, query: str | None
    ) -> list[ColumnElement[bool]]:
        """`query` reads as in a web search: words, "phrases", `or` and `-word`."""
        conditions = [Report.user_id == user_id]
        if query is not None:
            document = func.to_tsvector(SEARCH_LANGUAGE, Report.content)
            wanted = func.websearch_to_tsquery(SEARCH_LANGUAGE, query)
            conditions.append(document.op("@@")(wanted))
        return conditions  # type: ignore[return-value]


class FeedbackRepository(BaseRepository[Feedback]):
    """The rating given to a report."""

    def __init__(self) -> None:
        super().__init__(Feedback)
