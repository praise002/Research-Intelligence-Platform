"""
Reports whose email was left behind are found and queued again (R-REP-3), and
only those: findings 2, 3 and 7 of the spec 005 verification.
"""

# The job fixtures are imported from the research tests and named as arguments.
# ruff: noqa: F401, F811

import json
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient

from src.config import settings
from src.exceptions import ServiceError
from src.jobs.enums import JobTask
from src.jobs.exceptions import JobStepFailed
from src.reports.delivery import ReportDeliveryService
from src.reports.models import Report
from tests.integration.research.test_job_endpoints import post, sign
from tests.integration.research.test_steps import Worker, competitor, load, start

OLD = 60  # minutes: well past the wait before a sweep takes a report up


@pytest.fixture
def sweep(job_queue, session_factory):
    async def run() -> None:
        await ReportDeliveryService().queue_stranded(job_queue, session_factory)

    return run


def queued(job_queue) -> list[str]:
    return [
        payload["report_id"]
        for task, payload, _ in job_queue.messages
        if task == JobTask.report_delivery
    ]


async def test_queue_stranded_queues_an_old_unsent_report(
    current_user, save_report, sweep, job_queue
):
    report = await save_report(current_user, age=OLD)

    await sweep()

    assert queued(job_queue) == [str(report.uuid)]


@pytest.mark.parametrize(
    "case", ["recent", "not pending", "being sent"], ids=lambda c: c.replace(" ", "_")
)
async def test_queue_stranded_leaves_other_reports_alone(
    current_user, save_report, db_session, sweep, job_queue, case: str
):
    report = await save_report(
        current_user,
        age=0 if case == "recent" else OLD,
        email_pending=case != "not pending",
    )
    if case == "being sent":
        report.delivery_lease_until = datetime.now(UTC) + timedelta(seconds=100)
        db_session.add(report)
        await db_session.commit()

    await sweep()

    assert queued(job_queue) == []


async def test_queue_stranded_takes_up_a_delivery_that_died(
    current_user, save_report, db_session, sweep, job_queue, session_factory, outbox
):
    """Its lease ran out and the queue stopped delivering the message."""
    report = await save_report(current_user, age=OLD)
    report.delivery_attempts = 1
    report.delivery_lease_until = datetime.now(UTC) - timedelta(seconds=1)
    db_session.add(report)
    await db_session.commit()

    await sweep()
    assert queued(job_queue) == [str(report.uuid)]
    await ReportDeliveryService().deliver(report.uuid, session_factory)

    assert len(outbox.messages) == 1


async def test_queue_stranded_sends_a_report_whose_job_could_not_queue_it(
    start, job_queue, session_factory, db_session, sweep, outbox
):
    job_id = await start()
    worker = Worker(job_queue, session_factory)
    for _ in range(4):
        await worker.deliver_next()
    job_queue.error = ServiceError("The job queue is unavailable")
    with pytest.raises(JobStepFailed):
        await worker.deliver(job_id, 4)  # and no delivery of it ever follows
    job_queue.error = None
    _, _, [saved] = await load(session_factory, job_id)
    assert saved.email_pending
    row = await db_session.get(Report, saved.id)
    row.created_at = datetime.now(UTC) - timedelta(minutes=OLD)
    await db_session.commit()

    await sweep()
    await ReportDeliveryService().deliver(saved.uuid, session_factory)

    assert queued(job_queue) == [str(saved.uuid)]
    assert len(outbox.messages) == 1


@pytest.mark.parametrize("succeeds", [True, False])
async def test_queue_stranded_ignores_a_finished_delivery(
    current_user, save_report, sweep, job_queue, session_factory, outbox, succeeds
):
    """Sent, or given up after its attempts."""
    report = await save_report(current_user, age=OLD)
    if not succeeds:
        outbox.error = ConnectionError("mail server down")
    for _ in range(settings.JOB_STEP_ATTEMPTS):
        try:
            await ReportDeliveryService().deliver(report.uuid, session_factory)
        except JobStepFailed:
            pass

    await sweep()

    async with session_factory() as session:
        assert not (await session.get(Report, report.id)).email_pending
    assert queued(job_queue) == []


async def test_queue_stranded_when_the_queue_is_down_waits_for_the_next_sweep(
    current_user, save_report, sweep, job_queue
):
    report = await save_report(current_user, age=OLD)
    job_queue.error = ServiceError("The job queue is unavailable")
    await sweep()

    job_queue.error = None
    await sweep()

    assert queued(job_queue) == [str(report.uuid)]


async def test_deliver_report_that_is_not_to_be_emailed_sends_nothing(
    current_user, save_report, session_factory, outbox
):
    report = await save_report(current_user, email_pending=False)

    await ReportDeliveryService().deliver(report.uuid, session_factory)

    assert outbox.messages == []


async def test_run_step_late_message_does_not_email_an_old_report(
    start, job_queue, session_factory, db_session
):
    """A report saved before email delivery existed is not pending."""
    job_id = await start()
    worker = Worker(job_queue, session_factory)
    await worker.drain()
    _, _, [saved] = await load(session_factory, job_id)
    row = await db_session.get(Report, saved.id)
    row.email_pending = False
    await db_session.commit()
    before = len(job_queue.messages)

    await worker.deliver(job_id, 4)

    assert len(job_queue.messages) == before


async def test_report_sweep_endpoint_runs_only_for_a_signed_call(
    app, client: AsyncClient
):
    from src.jobs.dependencies import get_job_dispatcher

    calls = []

    class Recorder:
        async def run(self, task, message) -> None:
            calls.append(task)

    app.dependency_overrides[get_job_dispatcher] = lambda: Recorder()
    path = f"/api/v1/jobs/{JobTask.report_sweep}"
    body = json.dumps({}).encode()

    unsigned = await post(client, body, None, path)
    signed = await post(client, body, sign(body, path), path)

    assert (unsigned.status_code, signed.status_code) == (401, 200)
    assert calls == [JobTask.report_sweep]


def test_celery_schedules_the_sweep():
    from src.jobs.dispatch import MESSAGES
    from src.tasks.celery_app import RUN_JOB, app

    entry = app.conf.beat_schedule["report-sweep"]

    task, payload = entry["args"]
    assert entry["task"] == RUN_JOB
    assert entry["schedule"] == settings.DELIVERY_SWEEP_INTERVAL_SECONDS
    assert MESSAGES[JobTask(task)].model_validate(payload) is not None
