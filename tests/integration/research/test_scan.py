"""AC-SCH-5 and R-SCH-4: daily alert scans compare new sources with the report."""

import secrets
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from sqlmodel import col, select

from src.agent.clients import ResearchClients
from src.agent.fakes import FakeDeduplicator, FakeExtractor, FakeLLM, FakeSearch
from src.agent.schemas import ChangesOutput, DetectedChange
from src.config import settings
from src.db.models import Alert, Competitor, Job, JobCheckpoint, Report, Schedule
from src.exceptions import AgentError
from src.jobs.enums import JobTask
from src.jobs.exceptions import JobStepFailed
from src.reports.repository import ReportRepository
from src.research.scheduled import ScheduledResearchService
from src.research.service import ResearchService
from tests.integration.research.test_steps import Worker

NOW = datetime(2027, 1, 4, 8, 0, tzinfo=UTC)
DAY = timedelta(days=1)
MINUTE = timedelta(minutes=1)
PRICING = "https://acme.example/pricing"


def page(price: int) -> str:
    return (
        f"Acme pricing page. The team plan costs ${price} for each user every "
        "month, and every plan includes support by email and a free trial."
    )


class PriceLLM(FakeLLM):
    """Reports a price change whenever it is shown the new price."""

    async def call_change_detector(self, system_prompt: str, sources: str):
        self._record("changes", system_prompt, sources)
        if "$20" not in sources:
            return ChangesOutput(changes=[])
        change = DetectedChange(
            type="pricing", summary="The team plan went from $10 to $20.", source=1
        )
        return ChangesOutput(changes=[change])


class NoSearch(FakeSearch):
    async def search(self, query, *args, **kwargs):
        self.queries.append(query)
        return []


@pytest.fixture
async def competitor(db_session, current_user):
    """With a saved pricing page, a report, and an active weekly schedule."""
    from src.competitors.models import CompetitorSource, SourceType

    row = Competitor(
        user_id=current_user.id, name="Acme", main_url="https://acme.example"
    )
    db_session.add(row)
    await db_session.flush()
    db_session.add(
        CompetitorSource(
            competitor_id=row.id, url=PRICING, source_type=SourceType.website
        )
    )
    db_session.add(
        Report(
            user_id=current_user.id,
            competitor_id=row.id,
            content="Report: the team plan costs $10.",
            created_at=NOW - DAY,
        )
    )
    db_session.add(
        Schedule(
            user_id=current_user.id,
            status="active",
            next_run_at=NOW + 365 * DAY,
        )
    )
    await db_session.commit()
    return row


@pytest.fixture
def site():
    """The competitor's page as it stands; change `site.page` to change it."""
    return FakeExtractor(page(10))


@pytest.fixture
def worker(job_queue, session_factory, site) -> Worker:
    worker = Worker(job_queue, session_factory, llm=PriceLLM())
    worker.clients = ResearchClients(
        llm=worker.llm,
        search=NoSearch(),
        # A scan must not read the cache, which keeps pages for a week.
        extractor=FakeExtractor("stale " + page(10)),
        fresh_extractor=site,
        deduplicator=FakeDeduplicator(),
    )
    return worker


@pytest.fixture
def scan(job_queue, session_factory, worker):
    """One dispatch tick, then every research step it queued."""

    async def run(now: datetime = NOW) -> None:
        await ScheduledResearchService().dispatch(job_queue, session_factory, now)
        await worker.drain()

    return run


async def research(
    competitor,
    job_queue,
    session_factory,
    page_text: str = page(10),
    search=None,
    extractor=None,
) -> None:
    """Request research for the competitor and run it to its report."""

    class Counter:
        async def increment(self, *args, **kwargs) -> int:
            return 1

    worker = Worker(job_queue, session_factory)
    worker.delivered = len(job_queue.messages)
    worker.clients = ResearchClients(
        llm=worker.llm,
        search=search or NoSearch(),
        extractor=extractor or FakeExtractor(page_text),
        deduplicator=FakeDeduplicator(),
    )
    async with session_factory() as session:
        await ResearchService().trigger(
            competitor.uuid, competitor.user_id, Counter(), job_queue, session
        )
    await worker.drain()


async def rows(session_factory, model) -> list:
    async with session_factory() as session:
        return list((await session.exec(select(model))).all())


async def scan_jobs(session_factory) -> list[Job]:
    async with session_factory() as session:
        query = select(Job).where(Job.job_type == "alert_scan")
        return list((await session.exec(query.order_by(col(Job.created_at)))).all())


def alert_messages(job_queue) -> list[dict]:
    return [
        payload
        for task, payload, _ in job_queue.messages
        if task == JobTask.alert_delivery
    ]


def detector_calls(worker) -> int:
    return worker.llm.roles.count("changes")


async def test_scan_price_change_creates_one_alert(
    competitor, scan, site, job_queue, session_factory
):
    site.page = page(20)

    await scan()

    [alert] = await rows(session_factory, Alert)
    assert alert.user_id == competitor.user_id
    assert alert.competitor_id == competitor.id
    assert alert.signal_type == "pricing"
    assert alert.content == "The team plan went from $10 to $20."
    assert alert.source_url == PRICING
    assert alert.email_pending
    assert alert_messages(job_queue) == [{"alert_id": str(alert.uuid)}]
    [job] = await scan_jobs(session_factory)
    assert job.status == "completed"
    assert job.id == alert.job_id
    assert await rows(session_factory, JobCheckpoint) == []
    # No report is written.
    assert len(await rows(session_factory, Report)) == 1


async def test_scan_compares_with_the_last_report_using_the_cheap_calls(
    competitor, scan, worker, site
):
    await scan()

    assert set(worker.llm.roles) == {"changes"}
    assert "the team plan costs $10" in worker.llm.prompts[0]
    assert site.urls == [PRICING]


async def test_scan_unchanged_page_creates_nothing_and_asks_no_model_again(
    competitor, scan, worker, job_queue, session_factory
):
    await scan()
    await scan(NOW + DAY)

    assert await rows(session_factory, Alert) == []
    assert detector_calls(worker) == 1
    assert alert_messages(job_queue) == []
    assert [job.status for job in await scan_jobs(session_factory)] == ["completed"] * 2


async def test_scan_page_unchanged_since_the_report_asks_no_model(
    competitor, worker, scan, session_factory, job_queue, db_session, site
):
    """The report's own sources are the baseline."""
    await research(competitor, job_queue, session_factory, page_text=site.page)
    worker.delivered = len(job_queue.messages)

    await scan(datetime.now(UTC) + MINUTE)

    [job] = await scan_jobs(session_factory)
    assert job.status == "completed"
    assert detector_calls(worker) == 0


async def test_scan_same_change_seen_again_creates_no_second_alert(
    competitor, scan, site, worker, session_factory
):
    site.page = page(20)
    await scan()
    site.page = page(20) + " Updated today with a new banner for visitors."

    await scan(NOW + DAY)

    assert detector_calls(worker) == 2
    assert "The team plan went from $10 to $20." in worker.llm.prompts[1]
    assert len(await rows(session_factory, Alert)) == 1


async def test_scan_delivered_twice_creates_one_alert(
    competitor, worker, site, job_queue, session_factory
):
    site.page = page(20)
    await ScheduledResearchService().dispatch(job_queue, session_factory, NOW)

    await worker.drain(times_each=3)

    assert len(await rows(session_factory, Alert)) == 1
    assert detector_calls(worker) == 1


async def test_scan_model_failure_saves_nothing_and_retries(
    competitor, worker, site, job_queue, session_factory
):
    site.page = page(20)
    detect = worker.llm.call_change_detector

    async def broken(*args):
        raise AgentError("down")

    worker.llm.call_change_detector = broken
    await ScheduledResearchService().dispatch(job_queue, session_factory, NOW)
    [(_, payload, _)] = job_queue.messages
    job_id = uuid.UUID(payload["job_id"])
    with pytest.raises(JobStepFailed):
        await worker.deliver(job_id, 0)
    assert await rows(session_factory, Alert) == []

    worker.llm.call_change_detector = detect
    await worker.deliver(job_id, 0)

    assert len(await rows(session_factory, Alert)) == 1


async def test_scan_without_any_source_fails_the_job(
    competitor, scan, site, session_factory
):
    site.page = None

    await scan()

    assert [job.status for job in await scan_jobs(session_factory)] == ["failed"]


async def test_dispatch_scans_a_competitor_once_a_day(
    competitor, job_queue, session_factory
):
    service = ScheduledResearchService()
    counts = []

    for now in (NOW, NOW + 5 * MINUTE, NOW + DAY - MINUTE, NOW + DAY):
        await service.dispatch(job_queue, session_factory, now)
        counts.append(len(await scan_jobs(session_factory)))

    assert counts == [1, 1, 1, 2]


@pytest.mark.parametrize("reason", ["paused", "no schedule", "disabled", "no report"])
async def test_dispatch_skips_competitors_not_to_be_scanned(
    competitor, current_user, db_session, job_queue, session_factory, reason: str
):
    [schedule] = (await db_session.exec(select(Schedule))).all()
    if reason == "paused":
        schedule.status = "paused"
        db_session.add(schedule)
    elif reason == "no schedule":
        await db_session.delete(schedule)
    elif reason == "disabled":
        current_user.is_active = False
        db_session.add(current_user)
    else:
        [report] = (await db_session.exec(select(Report))).all()
        await db_session.delete(report)
    await db_session.commit()

    await ScheduledResearchService().dispatch(job_queue, session_factory, NOW)

    assert await scan_jobs(session_factory) == []


async def test_dispatch_starts_only_the_scans_that_fit_this_group(
    competitor, db_session, job_queue, session_factory, monkeypatch
):
    monkeypatch.setattr(settings, "SCHEDULE_GROUP_SIZE", 2)
    for number in range(4):
        row = Competitor(
            user_id=competitor.user_id,
            name=f"Rival {number}",
            main_url="https://rival.example",
        )
        db_session.add(row)
        await db_session.flush()
        db_session.add(
            Report(user_id=competitor.user_id, competitor_id=row.id, content="r")
        )
    await db_session.commit()
    totals = []

    for minutes in (0, 1, 5, 10, 15):
        await ScheduledResearchService().dispatch(
            job_queue, session_factory, NOW + minutes * MINUTE
        )
        totals.append(len(job_queue.messages))

    assert totals == [2, 2, 4, 5, 5]


async def test_dispatch_due_research_goes_before_scans(
    competitor, db_session, job_queue, session_factory, monkeypatch
):
    monkeypatch.setattr(settings, "SCHEDULE_GROUP_SIZE", 1)
    [schedule] = (await db_session.exec(select(Schedule))).all()
    schedule.next_run_at = NOW
    db_session.add(schedule)
    await db_session.commit()

    await ScheduledResearchService().dispatch(job_queue, session_factory, NOW)

    [job] = await rows(session_factory, Job)
    assert job.job_type == "scheduled"


async def test_scan_searches_without_the_cache(competitor, scan, worker):
    """Cached results last as long as the time between two scans."""
    fresh = NoSearch()
    worker.clients = replace(worker.clients, fresh_search=fresh)

    await scan()

    assert "Acme news" in fresh.queries
    assert worker.clients.search.queries == []


class LongAddress(NoSearch):
    """Finds one page whose address is too long for a database index."""

    url = f"https://news.example/{secrets.token_hex(3000)}"

    async def search(self, query, *args, **kwargs):
        self.queries.append(query)
        return [{"url": self.url, "title": "Acme", "snippet": ""}]


async def test_scan_source_with_a_very_long_address_is_remembered(
    competitor, scan, worker, session_factory
):
    worker.clients = replace(worker.clients, fresh_search=LongAddress())

    await scan()
    await scan(NOW + DAY)

    assert [job.status for job in await scan_jobs(session_factory)] == ["completed"] * 2
    assert detector_calls(worker) == 1


async def test_research_with_a_very_long_address_saves_its_report(
    competitor, job_queue, session_factory
):
    # Different text at each address, or the long one is dropped as a repeat.
    await research(
        competitor,
        job_queue,
        session_factory,
        search=LongAddress(),
        extractor=FakeExtractor(),
    )

    reports = await rows(session_factory, Report)
    assert len(reports) == 2
    assert any(LongAddress.url in report.content for report in reports)


class RewordingLLM(PriceLLM):
    """Describes the same change differently each time it is asked."""

    async def call_change_detector(self, system_prompt: str, sources: str):
        output = await super().call_change_detector(system_prompt, sources)
        number = self.roles.count("changes")
        for change in output.changes:
            change.summary = f"Wording {number}: the team plan is now $20."
        return output


async def test_scan_after_research_read_a_cached_page_alerts_only_once(
    competitor, scan, worker, site, job_queue, session_factory
):
    """Research may read a page from before the change the scan has seen."""
    worker.llm = RewordingLLM()
    worker.clients = replace(worker.clients, llm=worker.llm)
    site.page = page(20)
    await scan()
    await research(competitor, job_queue, session_factory, page_text=page(10))
    worker.delivered = len(job_queue.messages)

    await scan(NOW + DAY)

    assert len(await rows(session_factory, Alert)) == 1
    assert detector_calls(worker) == 1


async def test_dispatch_competitor_that_cannot_be_scanned_blocks_no_other(
    competitor, db_session, job_queue, session_factory, monkeypatch
):
    other = Competitor(
        user_id=competitor.user_id, name="Bolt", main_url="https://bolt.example"
    )
    db_session.add(other)
    await db_session.flush()
    db_session.add(Report(user_id=other.user_id, competitor_id=other.id, content="r"))
    await db_session.commit()
    latest = ReportRepository.latest_content

    async def fail_for_first(self, competitor_id, session):
        if competitor_id == competitor.id:
            raise RuntimeError("unreadable")
        return await latest(self, competitor_id, session)

    monkeypatch.setattr(ReportRepository, "latest_content", fail_for_first)

    await ScheduledResearchService().dispatch(job_queue, session_factory, NOW)

    assert [job.competitor_id for job in await scan_jobs(session_factory)] == [other.id]
    assert len(job_queue.messages) == 1
