"""
Emailing finished reports: R-REP-2, R-REP-3, AC-REP-1 and AC-REP-7. The mail
server is the only fake.
"""

# The job fixtures are imported from the research tests and named as arguments.
# ruff: noqa: F401, F811

import json
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
import resend
from httpx import AsyncClient

from src.config import settings
from src.exceptions import ServiceError
from src.jobs.enums import JobTask
from src.jobs.exceptions import JobStepBusy, JobStepFailed
from src.reports.delivery import ReportDeliveryService
from src.reports.models import Report
from tests.integration.research.test_job_endpoints import post, sign
from tests.integration.research.test_steps import (
    Worker,
    competitor,
    load,
    start,
)

CONTENT = "> **Warning:** Only two sources were found.\n\n# Rival\n\nPrices rose."


@pytest.fixture
async def report(current_user, save_report) -> Report:
    return await save_report(current_user, content=CONTENT)


@pytest.fixture
def deliver(session_factory):
    async def run(report_id: uuid.UUID) -> None:
        await ReportDeliveryService().deliver(report_id, session_factory)

    return run


async def read(session_factory, report_id: uuid.UUID) -> Report:
    async with session_factory() as session:
        return await session.get(Report, report_id)


def delivery_messages(job_queue) -> list[tuple[str, dict, str]]:
    return [m for m in job_queue.messages if m[0] == JobTask.report_delivery]


async def test_completed_job_leads_to_one_report_and_one_email(
    start,
    job_queue,
    session_factory,
    deliver,
    outbox,
    current_user,
):
    recipient = current_user.email
    job_id = await start()
    worker = Worker(job_queue, session_factory)

    await worker.drain(times_each=2)
    _, _, [saved] = await load(session_factory, job_id)
    for _, payload, _ in delivery_messages(job_queue):
        assert payload == {"report_id": str(saved.uuid)}
        await deliver(saved.uuid)
        await deliver(saved.uuid)

    _, _, reports = await load(session_factory, job_id)
    assert len(reports) == 1
    assert reports[0].delivered_at is not None
    [message] = outbox.messages
    assert [r.email for r in message.recipients] == [recipient]
    assert "Acme" in message.subject
    assert "Executive Summary</h2>" in message.body


async def test_run_step_unqueued_delivery_is_queued_by_the_next_delivery(
    start,
    job_queue,
    session_factory,
):
    """The report is saved, but its email could not be queued."""
    job_id = await start()
    worker = Worker(job_queue, session_factory)
    for _ in range(4):
        await worker.deliver_next()

    job_queue.error = ServiceError("The job queue is unavailable")
    with pytest.raises(JobStepFailed):
        await worker.deliver(job_id, 4)
    _, _, [saved] = await load(session_factory, job_id)

    job_queue.error = None
    await worker.deliver(job_id, 4)

    assert delivery_messages(job_queue) == [
        (
            "report-delivery",
            {"report_id": str(saved.uuid)},
            f"delivery-{saved.uuid}",
        )
    ]


async def test_deliver_sends_warnings_without_the_score(
    report, deliver, session_factory, outbox
):
    await deliver(report.uuid)

    [message] = outbox.messages
    assert "Only two sources were found." in message.body
    assert "Prices rose." in message.body
    assert "4.5" not in message.subject
    assert "quality" not in message.body.lower()
    assert (await read(session_factory, report.id)).delivered_at is not None


async def test_deliver_escapes_fetched_text(current_user, save_report, deliver, outbox):
    hostile = await save_report(
        current_user,
        content=(
            "# Report\n\n<script>alert(1)</script>\n\n"
            '<img src="x" onerror="alert(2)">\n\n'
            "[click](javascript:alert(3))\n\n"
            "![pixel](https://tracker.example/p.gif)\n\n"
            "A & B {{ 7 * 7 }} </mj-text>\n\n"
            "[source](https://rival.example/pricing)"
        ),
    )

    await deliver(hostile.uuid)

    body = outbox.messages[0].body
    assert "<script" not in body
    assert "&lt;script&gt;" in body
    assert "<img" not in body
    assert 'href="javascript:' not in body
    assert "A &amp; B {{ 7 * 7 }} &lt;/mj-text&gt;" in body
    assert 'href="https://rival.example/pricing"' in body


async def test_deliver_escapes_the_competitor_name(report, db_session, deliver, outbox):
    from src.competitors.models import Competitor

    row = await db_session.get(Competitor, report.competitor_id)
    row.name = "<b>Evil</b>\r\nBcc: x@example.com"
    await db_session.commit()

    await deliver(report.uuid)

    message = outbox.messages[0]
    assert "\n" not in message.subject and "\r" not in message.subject
    assert "<b>Evil" not in message.body
    assert "&lt;b&gt;Evil" in message.body


@pytest.mark.parametrize("character", ["\x01", "\x0b", "\x1b", "\ufffe"])
async def test_deliver_name_with_a_control_character_is_sent(
    report, db_session, deliver, outbox, character: str
):
    """Competitors saved before names were cleaned may still hold one."""
    from src.competitors.models import Competitor

    row = await db_session.get(Competitor, report.competitor_id)
    row.name = f"Ri{character}val"
    await db_session.commit()

    await deliver(report.uuid)

    [message] = outbox.messages
    assert message.subject == "New report: Rival"
    assert "New report on Rival" in message.body


async def test_deliver_name_like_the_body_marker_does_not_repeat_the_report(
    report, db_session, deliver, outbox
):
    from src.competitors.models import Competitor

    row = await db_session.get(Competitor, report.competitor_id)
    row.name = "REPORT_BODY_PLACEHOLDER"
    await db_session.commit()

    await deliver(report.uuid)

    body = outbox.messages[0].body
    assert body.count("Prices rose.") == 1
    assert "New report on REPORT_BODY_PLACEHOLDER" in body


async def test_deliver_failed_email_keeps_the_report_and_is_retried(
    report, deliver, session_factory, outbox
):
    outbox.error = ConnectionError("mail server down")

    with pytest.raises(JobStepFailed):
        await deliver(report.uuid)
    saved = await read(session_factory, report.id)
    assert saved.content == CONTENT
    assert saved.delivered_at is None
    assert (saved.delivery_attempts, saved.delivery_lease_until) == (1, None)

    outbox.error = None
    await deliver(report.uuid)

    assert len(outbox.messages) == 1
    assert (await read(session_factory, report.id)).delivered_at is not None


async def test_deliver_gives_up_after_its_attempts_and_keeps_the_report(
    report, deliver, session_factory, outbox
):
    outbox.error = ConnectionError("mail server down")
    for _ in range(settings.JOB_STEP_ATTEMPTS - 1):
        with pytest.raises(JobStepFailed):
            await deliver(report.uuid)

    await deliver(report.uuid)  # the last attempt is accepted
    outbox.error = None
    await deliver(report.uuid)  # a late delivery sends nothing

    saved = await read(session_factory, report.id)
    assert saved.content == CONTENT
    assert saved.delivered_at is None
    assert saved.delivery_attempts == settings.JOB_STEP_ATTEMPTS
    assert outbox.messages == []


async def test_deliver_failure_log_leaves_out_the_address(report, deliver, outbox):
    outbox.error = ConnectionError("550 ada@example.com: mailbox unavailable")

    with patch("src.jobs.delivery.log") as log:
        with pytest.raises(JobStepFailed) as failure:
            await deliver(report.uuid)

    assert "ada@example.com" not in str(log.mock_calls)
    assert log.error.call_args.kwargs["error"] == "ConnectionError"
    assert failure.value.__suppress_context__  # no traceback repeats it either


async def test_deliver_broken_template_counts_as_a_failure(report, deliver, outbox):
    with patch("src.mail.render_mjml_template", side_effect=RuntimeError("broken")):
        with pytest.raises(JobStepFailed):
            await deliver(report.uuid)

    assert outbox.messages == []


async def test_deliver_slow_mail_server_counts_as_a_failure(
    report, deliver, outbox, monkeypatch
):
    monkeypatch.setattr(settings, "EMAIL_TIMEOUT_SECONDS", 0.05)
    outbox.delay = 1

    with pytest.raises(JobStepFailed):
        await deliver(report.uuid)

    assert outbox.messages == []


async def test_deliver_while_another_delivery_is_sending_is_busy(
    report, db_session, deliver, outbox
):
    report.delivery_attempts = 1
    report.delivery_lease_until = datetime.now(UTC) + timedelta(seconds=100)
    db_session.add(report)
    await db_session.commit()

    with pytest.raises(JobStepBusy) as busy:
        await deliver(report.uuid)

    assert 0 < busy.value.retry_after <= 100
    assert outbox.messages == []


async def test_deliver_deleted_report_sends_nothing(deliver, outbox):
    await deliver(uuid.uuid4())

    assert outbox.messages == []


async def test_deliver_in_production_uses_resend_with_an_idempotency_key(
    report, deliver, monkeypatch
):
    sent: list[tuple[dict, dict]] = []
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(
        resend.Emails, "send", lambda params, options: sent.append((params, options))
    )

    await deliver(report.uuid)

    [(params, options)] = sent
    assert params["to"] == "ada@example.com"
    assert options == {"idempotency_key": f"report-{report.uuid}"}


async def test_report_delivery_endpoint_needs_a_signature(app, client: AsyncClient):
    path = f"/api/v1/jobs/{JobTask.report_delivery}"
    body = json.dumps({"report_id": str(uuid.uuid4())}).encode()

    response = await post(client, body, None, path)

    assert response.status_code == 401
    assert response.json()["err_code"] == "invalid_signature"


async def test_report_delivery_endpoint_signed_call_is_dispatched(
    app, client: AsyncClient
):
    from src.jobs.dependencies import get_job_dispatcher

    calls = []

    class Recorder:
        async def run(self, task, message) -> None:
            calls.append((task, message.model_dump(mode="json")))

    app.dependency_overrides[get_job_dispatcher] = lambda: Recorder()
    path = f"/api/v1/jobs/{JobTask.report_delivery}"
    body = json.dumps({"report_id": str(uuid.uuid4())}).encode()

    response = await post(client, body, sign(body, path), path)

    assert response.status_code == 200
    assert calls == [("report-delivery", json.loads(body))]
