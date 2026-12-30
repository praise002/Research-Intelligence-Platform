"""AC-OPS-4 (R-OPS-5): cost crossing the threshold sends one alert."""

from datetime import UTC, date, datetime, timedelta

import pytest

from src.config import settings
from src.costs.models import MonthlyUsage
from src.costs.service import BudgetAlertService
from src.jobs.dispatch import MESSAGES, build_dispatcher
from src.jobs.enums import JobTask

ADMIN = "ops@example.com"
NOW = datetime(2026, 11, 15, 12, tzinfo=UTC)
NOVEMBER = date(2026, 11, 1)


class Outbox:
    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.error: Exception | None = None

    async def send(self, subject, email_to, html, idempotency_key=None) -> None:
        if self.error:
            raise self.error
        self.sent.append(
            {"subject": subject, "to": email_to, "html": html, "key": idempotency_key}
        )


@pytest.fixture
def outbox(monkeypatch) -> Outbox:
    box = Outbox()
    monkeypatch.setattr("src.mail._send", box.send)
    monkeypatch.setattr(settings, "ADMIN_ALERT_EMAIL", ADMIN)
    monkeypatch.setattr(settings, "COST_ALERT_THRESHOLD", 400.0)
    return box


@pytest.fixture
def spend(db_session):
    async def save(cost: float, month: date = NOVEMBER, **fields) -> None:
        db_session.add(MonthlyUsage(month=month, cost_usd=cost, **fields))
        await db_session.commit()

    return save


@pytest.fixture
def check(session_factory):
    async def run(now: datetime = NOW) -> None:
        await BudgetAlertService().check(session_factory, now)

    return run


async def saved(session_factory, month: date = NOVEMBER) -> MonthlyUsage:
    async with session_factory() as session:
        return await session.get(MonthlyUsage, month)


@pytest.mark.parametrize("cost", [400.0, 412.5])
async def test_check_at_the_threshold_sends_one_alert(
    outbox, spend, check, session_factory, cost: float
):
    await spend(cost, search_calls=7, firecrawl_credits=3)

    await check()
    await check(NOW + timedelta(hours=1))

    [email] = outbox.sent
    assert email["to"] == ADMIN
    assert "November 2026" in email["subject"]
    assert f"${cost:,.2f}" in email["html"]
    assert "$400.00" in email["html"]
    assert email["key"] == "budget-2026-11"
    assert (await saved(session_factory)).alerted_at is not None


async def test_check_below_the_threshold_sends_nothing(outbox, spend, check):
    await spend(399.99)

    await check()

    assert outbox.sent == []


async def test_check_says_when_the_total_is_incomplete(outbox, spend, check):
    await spend(401, unpriced_calls=2)

    await check()

    assert "2 model calls had no price" in outbox.sent[0]["html"]


async def test_check_alerts_again_in_a_new_month(outbox, spend, check):
    await spend(401)
    await check()
    await spend(500, month=date(2026, 12, 1))

    await check(datetime(2026, 12, 20, tzinfo=UTC))

    assert [email["key"] for email in outbox.sent] == [
        "budget-2026-11",
        "budget-2026-12",
    ]


async def test_check_catches_a_crossing_at_the_end_of_last_month(outbox, spend, check):
    await spend(401)

    await check(datetime(2026, 12, 1, 0, 5, tzinfo=UTC))

    assert [email["key"] for email in outbox.sent] == ["budget-2026-11"]


async def test_check_ignores_older_months(outbox, spend, check):
    await spend(401, month=date(2026, 9, 1))

    await check()

    assert outbox.sent == []


async def test_check_retries_a_failed_email_at_the_next_sweep(
    outbox, spend, check, session_factory
):
    await spend(401)
    outbox.error = OSError("mail server down")
    await check()
    assert (await saved(session_factory)).alerted_at is None
    outbox.error = None

    await check(NOW + timedelta(minutes=15))

    assert len(outbox.sent) == 1


async def test_check_leaves_an_alert_another_sweep_is_sending(outbox, spend, check):
    await spend(401, alert_lease_until=NOW + timedelta(seconds=60))

    await check()

    assert outbox.sent == []


async def test_check_without_an_address_only_reports_once(
    outbox, spend, check, session_factory, sentry_events, monkeypatch
):
    monkeypatch.setattr(settings, "ADMIN_ALERT_EMAIL", "")
    await spend(401)

    await check()
    await check(NOW + timedelta(minutes=15))

    assert outbox.sent == []
    assert [event["message"] for event in sentry_events] == ["cost.budget.exceeded"]


async def test_report_sweep_checks_the_budget(
    outbox, spend, job_queue, session_factory, monkeypatch
):
    monkeypatch.setattr("src.jobs.dispatch.session_factory", session_factory)
    month = datetime.now(UTC).date().replace(day=1)
    await spend(401, month=month)
    task = JobTask.report_sweep

    await build_dispatcher(None, job_queue).run(task, MESSAGES[task]())

    assert len(outbox.sent) == 1
