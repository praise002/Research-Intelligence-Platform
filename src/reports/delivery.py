"""Emails one finished report (R-REP-2, R-REP-3), as a queued job."""

from collections.abc import Awaitable, Callable
from functools import partial

from src.jobs.delivery import EmailDeliveryService
from src.jobs.enums import JobTask
from src.mail import send_report_email
from src.reports.models import Report
from src.reports.repository import ReportRepository


class ReportDeliveryService(EmailDeliveryService):
    kind = "report"
    task = JobTask.report_delivery

    def __init__(self, repo: ReportRepository | None = None) -> None:
        super().__init__(repo or ReportRepository())

    def compose(self, record: Report) -> Callable[[], Awaitable[None]]:
        return partial(
            send_report_email,
            record.user.email,
            record.competitor.name,
            record.content,
            idempotency_key=f"report-{record.uuid}",
        )
