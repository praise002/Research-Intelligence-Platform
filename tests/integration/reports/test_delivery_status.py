"""What a report says about its email (R-RSD-1; AC-RSD-1, 2, 11)."""

from datetime import UTC, datetime

import pytest
from httpx import AsyncClient

REPORTS = "/api/v1/reports"


async def _saved(db_session, save_report, user, case: str):
    report = await save_report(user, email_pending=case == "pending")
    if case == "sent":
        report.delivered_at = datetime.now(UTC)
        await db_session.commit()
    return report


@pytest.mark.parametrize("case", ["sent", "pending", "not_sent"])
async def test_report_shows_delivery_status_in_list_and_on_its_own(
    db_session, auth_client: AsyncClient, current_user, save_report, case
):
    report = await _saved(db_session, save_report, current_user, case)

    listed = await auth_client.get(REPORTS)
    single = await auth_client.get(f"{REPORTS}/{report.uuid}")

    assert listed.json()["data"][0]["delivery_status"] == case
    assert single.json()["data"]["delivery_status"] == case


async def test_report_given_up_on_reads_not_sent(
    auth_client: AsyncClient, current_user, save_report, session_factory
):
    """After the last failed attempt the delivery step clears `email_pending`."""
    from src.reports.delivery import ReportDeliveryService

    report = await save_report(current_user)

    async def failing() -> None:
        raise OSError("mail server down")

    service = ReportDeliveryService()
    service.compose = lambda record: failing  # type: ignore[method-assign]
    for _ in range(3):
        try:
            await service.deliver(report.uuid, session_factory)
        except Exception:  # a failed attempt asks the queue to try again
            pass
        async with session_factory() as session:
            saved = await service.repo.lock(report.uuid, session)
            saved.delivery_lease_until = None
            await session.commit()

    response = await auth_client.get(f"{REPORTS}/{report.uuid}")

    assert response.json()["data"]["delivery_status"] == "not_sent"
    assert response.json()["data"]["delivered_at"] is None


async def test_delivery_status_never_exposes_quality_score(
    auth_client: AsyncClient, current_user, save_report
):
    report = await save_report(current_user)

    response = await auth_client.get(f"{REPORTS}/{report.uuid}")

    assert "quality_score" not in response.json()["data"]
