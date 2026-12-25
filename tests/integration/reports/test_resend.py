"""Sending a report again (R-RSD-2 to 8, 10; AC-RSD-3 to 8, 10)."""

import asyncio
import uuid
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlmodel import col, select

from src.exceptions import ServiceError

REPORTS = "/api/v1/reports"


def resend_url(report) -> str:
    return f"{REPORTS}/{report.uuid}/resend"


async def given_up(db_session, save_report, user):
    """What three failed sends leave: attempts spent, nothing pending."""
    report = await save_report(user, email_pending=False)
    report.delivery_attempts = 3
    await db_session.commit()
    return report


async def read(session_factory, report):
    from src.reports.models import Report

    async with session_factory() as session:
        return await session.get(Report, report.id, populate_existing=True)


async def test_resend_queues_the_report_and_marks_it_pending(
    db_session, auth_client: AsyncClient, current_user, save_report, job_queue
):
    report = await given_up(db_session, save_report, current_user)

    response = await auth_client.post(resend_url(report))

    assert response.status_code == 202
    assert response.json()["data"] == {
        "id": str(report.uuid),
        "delivery_status": "pending",
    }
    await db_session.refresh(report)
    assert report.email_pending
    assert report.delivery_attempts == 0
    assert report.delivery_lease_until is None
    assert [(task, payload) for task, payload, _ in job_queue.messages] == [
        ("report-delivery", {"report_id": str(report.uuid)})
    ]


async def test_resend_ends_sent_when_the_mail_works(
    db_session,
    auth_client: AsyncClient,
    current_user,
    save_report,
    job_queue,
    session_factory,
    monkeypatch,
):
    from src.reports.delivery import ReportDeliveryService

    report = await given_up(db_session, save_report, current_user)
    await auth_client.post(resend_url(report))
    sent = []

    async def ok() -> None:
        sent.append(report.uuid)

    service = ReportDeliveryService()
    service.compose = lambda record: ok  # type: ignore[method-assign]

    await service.deliver(
        uuid.UUID(job_queue.messages[0][1]["report_id"]), session_factory
    )

    saved = await read(session_factory, report)
    assert sent == [report.uuid]
    assert saved.delivered_at is not None
    assert saved.delivery_status == "sent"


@pytest.mark.parametrize("case", ["sent", "pending"])
async def test_resend_refuses_a_report_that_is_sent_or_pending(
    db_session, auth_client: AsyncClient, current_user, save_report, job_queue, case
):
    report = await save_report(current_user, email_pending=case == "pending")
    if case == "sent":
        report.delivered_at = datetime.now(UTC)
        await db_session.commit()

    response = await auth_client.post(resend_url(report))

    assert response.status_code == 409
    assert response.json() == {
        "status": "failure",
        "message": response.json()["message"],
        "err_code": "report_not_resendable",
    }
    assert job_queue.messages == []


async def test_resend_of_two_requests_together_queues_one_message(
    committing_client: AsyncClient, committing_user, committing_session, job_queue
):
    from src.competitors.models import Competitor
    from src.reports.models import Report

    competitor = Competitor(
        user_id=committing_user.id, name="Acme", main_url="https://acme.example"
    )
    committing_session.add(competitor)
    await committing_session.flush()
    saved = Report(
        user_id=committing_user.id, competitor_id=competitor.id, content="# Report"
    )
    committing_session.add(saved)
    await committing_session.commit()

    responses = await asyncio.gather(
        *(committing_client.post(resend_url(saved)) for _ in range(4))
    )

    assert sorted(r.status_code for r in responses) == [202, 409, 409, 409]
    assert len(job_queue.messages) == 1


async def test_resend_of_another_users_or_unknown_report_is_not_found(
    auth_client: AsyncClient, other_user, save_report, job_queue
):
    other = await save_report(other_user, email_pending=False)

    theirs = await auth_client.post(resend_url(other))
    unknown = await auth_client.post(f"{REPORTS}/{uuid.uuid4()}/resend")

    assert theirs.status_code == unknown.status_code == 404
    assert job_queue.messages == []


async def test_resend_with_the_queue_down_still_answers_and_leaves_it_to_the_sweep(
    db_session,
    auth_client: AsyncClient,
    current_user,
    save_report,
    job_queue,
    session_factory,
):
    from src.reports.delivery import ReportDeliveryService

    report = await save_report(current_user, age=60, email_pending=False)
    job_queue.error = ServiceError("queue down")

    response = await auth_client.post(resend_url(report))

    assert response.status_code == 202
    assert response.json()["data"]["delivery_status"] == "pending"
    job_queue.error = None
    await ReportDeliveryService().queue_stranded(job_queue, session_factory)
    assert [p["report_id"] for _, p, _ in job_queue.messages] == [str(report.uuid)]


async def test_resend_works_for_a_report_saved_before_delivery_existed(
    auth_client: AsyncClient, current_user, save_report, job_queue
):
    report = await save_report(current_user, email_pending=False)  # 0 attempts

    response = await auth_client.post(resend_url(report))

    assert response.status_code == 202
    assert len(job_queue.messages) == 1


async def test_resend_is_recorded_in_the_audit_log_without_report_text(
    db_session, auth_client: AsyncClient, current_user, save_report
):
    from src.audit.models import AuditLog

    report = await given_up(db_session, save_report, current_user)

    await auth_client.post(resend_url(report))
    await auth_client.post(resend_url(report))  # refused: leaves no row

    result = await db_session.exec(
        select(AuditLog).where(col(AuditLog.target_id) == report.uuid)
    )
    rows = list(result.all())
    assert [row.action for row in rows] == ["report.resent"]
    assert rows[0].changed_fields == []
    assert "# Report" not in str(rows[0].model_dump())  # no report text


async def test_resend_asked_too_often_returns_429_and_changes_nothing(
    db_session, auth_client: AsyncClient, current_user, save_report, job_queue
):
    """R-RSD-9: the sixth resend within the hour."""
    from src.config import settings

    reports = [
        await given_up(db_session, save_report, current_user)
        for _ in range(settings.RESEND_REQUESTS_PER_HOUR + 1)
    ]

    codes = [(await auth_client.post(resend_url(r))).status_code for r in reports]

    assert codes == [202] * settings.RESEND_REQUESTS_PER_HOUR + [429]
    await db_session.refresh(reports[-1])
    assert reports[-1].delivery_status == "not_sent"
    assert len(job_queue.messages) == settings.RESEND_REQUESTS_PER_HOUR


async def test_resend_limit_is_kept_per_user_for_an_hour(
    db_session,
    auth_client: AsyncClient,
    current_user,
    save_report,
    redis_client,
):
    report = await given_up(db_session, save_report, current_user)

    await auth_client.post(resend_url(report))

    ttl = await redis_client.ttl(f"rate_limit:resend:{current_user.uuid}")
    assert 0 < ttl <= 3600
