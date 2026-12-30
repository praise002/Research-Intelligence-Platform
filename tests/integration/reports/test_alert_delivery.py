"""R-SCH-5: each alert is emailed once, with the report email's retry rules."""

import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlmodel.ext.asyncio.session import AsyncSession

from src.alerts.delivery import AlertDeliveryService
from src.config import settings
from src.db.models import Alert, Competitor
from src.jobs.enums import JobTask
from src.jobs.exceptions import JobStepBusy, JobStepFailed
from tests.integration.research.test_job_endpoints import post, sign

SOURCE = "https://acme.example/pricing"


@pytest.fixture
async def save_alert(db_session, current_user):
    async def save(content: str = "The team plan costs $20.", **fields) -> Alert:
        competitor = Competitor(
            user_id=current_user.id,
            name=f"Acme {len(content)} {len(fields)}",
            main_url="https://acme.example",
        )
        db_session.add(competitor)
        await db_session.flush()
        alert = Alert(
            user_id=current_user.id,
            competitor_id=competitor.id,
            signal_type="pricing",
            content=content,
            source_url=SOURCE,
            email_pending=True,
            **fields,
        )
        db_session.add(alert)
        await db_session.commit()
        return alert

    return save


async def read(session_factory, alert: Alert) -> Alert:
    async with session_factory() as session:
        return await session.get(Alert, alert.id)


async def test_deliver_emails_the_alert_once(
    save_alert, session_factory, outbox, current_user
):
    alert = await save_alert()

    for _ in range(2):
        await AlertDeliveryService().deliver(alert.uuid, session_factory)

    [message] = outbox.messages
    assert [to.email for to in message.recipients] == [current_user.email]
    assert message.subject.startswith("Pricing alert: Acme")
    assert "The team plan costs $20." in message.body
    assert SOURCE in message.body
    saved = await read(session_factory, alert)
    assert saved.delivered_at and not saved.email_pending


async def test_deliver_escapes_the_alert_text(save_alert, session_factory, outbox):
    alert = await save_alert("<script>alert(1)</script> {{ project_name }}")

    await AlertDeliveryService().deliver(alert.uuid, session_factory)

    body = outbox.messages[0].body
    assert "<script>" not in body
    assert "{{ project_name }}" in body


async def test_deliver_gives_up_after_the_attempts_and_keeps_the_alert(
    save_alert, session_factory, outbox
):
    alert = await save_alert()
    outbox.error = ConnectionError("down")
    service = AlertDeliveryService()

    for _ in range(settings.JOB_STEP_ATTEMPTS - 1):
        with pytest.raises(JobStepFailed):
            await service.deliver(alert.uuid, session_factory)
    await service.deliver(alert.uuid, session_factory)

    saved = await read(session_factory, alert)
    assert saved.delivered_at is None and not saved.email_pending
    assert saved.delivery_attempts == settings.JOB_STEP_ATTEMPTS


async def test_sweep_queues_stranded_alerts(save_alert, session_factory, job_queue):
    old = datetime.now(UTC) - timedelta(
        seconds=settings.DELIVERY_SWEEP_AFTER_SECONDS + 60
    )
    stranded = await save_alert(created_at=old)
    await save_alert("A fresh one is left to its own message.")

    await AlertDeliveryService().queue_stranded(job_queue, session_factory)

    [(task, payload, _)] = job_queue.messages
    assert task == JobTask.alert_delivery
    assert payload == {"alert_id": str(stranded.uuid)}


async def test_sweep_message_covers_reports_and_alerts(job_queue, monkeypatch):
    from src.jobs.dispatch import MESSAGES, build_dispatcher
    from src.reports.delivery import ReportDeliveryService

    swept = []

    async def record(self, queue, session_factory) -> None:
        swept.append(type(self))

    monkeypatch.setattr(ReportDeliveryService, "queue_stranded", record)
    monkeypatch.setattr(AlertDeliveryService, "queue_stranded", record)
    task = JobTask.report_sweep

    await build_dispatcher(None, job_queue).run(task, MESSAGES[task]())

    assert swept == [ReportDeliveryService, AlertDeliveryService]


async def test_alert_delivery_endpoint_runs_only_for_a_signed_call(
    app, client: AsyncClient
):
    from src.jobs.dependencies import get_job_dispatcher

    calls = []

    class Recorder:
        async def run(self, task, message) -> None:
            calls.append((task, str(message.alert_id)))

    app.dependency_overrides[get_job_dispatcher] = lambda: Recorder()
    path = f"/api/v1/jobs/{JobTask.alert_delivery}"
    alert_id = "00000000-0000-0000-0000-000000000001"
    body = json.dumps({"alert_id": alert_id}).encode()

    unsigned = await post(client, body, None, path)
    signed = await post(client, body, sign(body, path), path)

    assert (unsigned.status_code, signed.status_code) == (401, 200)
    assert calls == [(JobTask.alert_delivery, alert_id)]


async def test_alert_delivery_message_reaches_the_service(job_queue, monkeypatch):
    from src.jobs.dispatch import MESSAGES, build_dispatcher

    sent = []

    async def record(self, alert_id, session_factory) -> None:
        sent.append(alert_id)

    monkeypatch.setattr(AlertDeliveryService, "deliver", record)
    task = JobTask.alert_delivery
    message = MESSAGES[task](alert_id=uuid.UUID(int=1))

    await build_dispatcher(None, job_queue).run(task, message)

    assert sent == [uuid.UUID(int=1)]


async def test_deliver_at_the_same_moment_sends_one_email(
    committing_engine, committing_user, outbox
):
    def factory() -> AsyncSession:
        return AsyncSession(committing_engine, expire_on_commit=False)

    async with factory() as session:
        competitor = Competitor(
            user_id=committing_user.id, name="R", main_url="https://r.example"
        )
        session.add(competitor)
        await session.flush()
        alert = Alert(
            user_id=committing_user.id,
            competitor_id=competitor.id,
            signal_type="news",
            content="Something happened.",
            email_pending=True,
        )
        session.add(alert)
        await session.commit()
    outbox.delay = 0.1

    results = await asyncio.gather(
        *(AlertDeliveryService().deliver(alert.uuid, factory) for _ in range(5)),
        return_exceptions=True,
    )

    assert len(outbox.messages) == 1
    assert all(result is None or isinstance(result, JobStepBusy) for result in results)
