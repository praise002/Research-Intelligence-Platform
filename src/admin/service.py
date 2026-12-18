"""What admins can see across all users."""

import uuid

from sqlmodel.ext.asyncio.session import AsyncSession

from src.custom_logging import get_logger
from src.exceptions import NotFound
from src.reports.models import Report
from src.reports.repository import ReportRepository
from src.research.models import Job
from src.research.repository import JobRepository
from src.research.schemas import JobFilterParams

log = get_logger(__name__)


class AdminService:
    def __init__(
        self,
        job_repo: JobRepository | None = None,
        report_repo: ReportRepository | None = None,
    ) -> None:
        self.job_repo = job_repo or JobRepository()
        self.report_repo = report_repo or ReportRepository()

    async def list_job_logs(
        self, filters: JobFilterParams, session: AsyncSession
    ) -> tuple[list[Job], int]:
        items = await self.job_repo.list_all(filters, session)
        total = await self.job_repo.count_all(filters, session)
        return items, total

    async def list_review_reports(
        self, limit: int, offset: int, session: AsyncSession
    ) -> tuple[list[Report], int]:
        items = await self.report_repo.list_for_review(limit, offset, session)
        total = await self.report_repo.count_for_review(session)
        return items, total

    async def read_review_report(
        self, report_id: uuid.UUID, admin_id: uuid.UUID, session: AsyncSession
    ) -> Report:
        """
        A report's text is open to admins only while it is on the review list
        (R-OPS-4), and every reading is logged.
        """
        report = await self.report_repo.get_for_review(report_id, session)
        if report is None:
            raise NotFound("Report not found on the review list")
        log.info(
            "admin.report.read",
            admin_id=str(admin_id),
            report_id=str(report.id),
            owner_id=str(report.user_id),
        )
        return report
