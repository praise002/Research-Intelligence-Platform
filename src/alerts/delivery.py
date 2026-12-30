"""Emails one alert (R-SCH-5), as a queued job."""

from collections.abc import Awaitable, Callable
from functools import partial

from src.alerts.models import Alert
from src.alerts.repository import AlertRepository
from src.jobs.delivery import EmailDeliveryService
from src.jobs.enums import JobTask
from src.mail import send_alert_email


class AlertDeliveryService(EmailDeliveryService):
    kind = "alert"
    task = JobTask.alert_delivery

    def __init__(self, repo: AlertRepository | None = None) -> None:
        super().__init__(repo or AlertRepository())

    def compose(self, record: Alert) -> Callable[[], Awaitable[None]]:
        return partial(
            send_alert_email,
            record.user.email,
            record.competitor.name,
            record.signal_type,
            record.content,
            record.source_url,
            idempotency_key=f"alert-{record.uuid}",
        )
