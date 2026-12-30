"""What admins can see across all users."""

import uuid

from sqlmodel.ext.asyncio.session import AsyncSession

from src.admin.models import AdminUser
from src.audit.enums import AdminAction
from src.audit.models import AdminAuditLog, AuditLog
from src.audit.recorder import NO_CLIENT, ClientInfo, record_admin_action
from src.audit.repository import AuditRepository
from src.audit.schemas import AuditFilters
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
        audit_repo: AuditRepository | None = None,
    ) -> None:
        self.job_repo = job_repo or JobRepository()
        self.report_repo = report_repo or ReportRepository()
        self.audit_repo = audit_repo or AuditRepository()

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

    async def list_admin_audit(
        self, filters: AuditFilters, session: AsyncSession
    ) -> tuple[list[AdminAuditLog], int]:
        items = await self.audit_repo.list_entries(AdminAuditLog, filters, session)
        total = await self.audit_repo.count_entries(AdminAuditLog, filters, session)
        return items, total

    async def list_user_audit(
        self, filters: AuditFilters, session: AsyncSession
    ) -> tuple[list[AuditLog], int]:
        items = await self.audit_repo.list_entries(AuditLog, filters, session)
        total = await self.audit_repo.count_entries(AuditLog, filters, session)
        return items, total

    async def read_review_report(
        self,
        report_id: uuid.UUID,
        admin: AdminUser,
        session: AsyncSession,
        client: ClientInfo = NO_CLIENT,
    ) -> Report:
        """
        A report's text is open to admins only while it is on the review list
        (R-OPS-4), and every reading is logged.
        """
        report = await self.report_repo.get_for_review(report_id, session)
        if report is None:
            raise NotFound("Report not found on the review list")
        await record_admin_action(
            session, admin.id, AdminAction.report_read, client, report
        )
        await session.commit()
        log.info(
            "admin.report.read",
            admin_id=str(admin.uuid),
            report_id=str(report.uuid),
            owner_id=str(report.user_uuid),
        )
        return report
