"""R-OPS-5: what every attempt costs is kept per job and per month."""

# The job fixtures are imported from the research tests and named as arguments.
# ruff: noqa: F401, F811

from datetime import UTC, date, datetime

import httpx
import pytest
from httpx import AsyncClient
from sqlmodel import select

from src.agent.fakes import FakeLLM, FakeSearch
from src.costs.models import MonthlyUsage
from src.exceptions import AgentError
from src.jobs.exceptions import JobStepFailed
from src.providers.usage import measure_usage, record_search, record_usage
from src.research.models import Job
from tests.integration.research.test_steps import Worker, competitor, start


def this_month() -> date:
    return datetime.now(UTC).date().replace(day=1)


class PricedLLM(FakeLLM):
    """The first call of a job costs one cent; later steps cost nothing."""

    broken = False

    async def call_query_generator(self, system_prompt: str, competitor_context: str):
        record_usage("query", input_tokens=100, output_tokens=20, cost_usd=0.01)
        record_usage("embedding", input_tokens=5, output_tokens=0, cost_usd=None)
        if self.broken:
            raise AgentError("model down")
        return await super().call_query_generator(system_prompt, competitor_context)


class CountedSearch(FakeSearch):
    async def search(self, *args, **kwargs):
        record_search()
        return await super().search(*args, **kwargs)


async def totals(session_factory, job_id) -> tuple[Job, MonthlyUsage | None]:
    async with session_factory() as session:
        job = (await session.exec(select(Job).where(Job.uuid == job_id))).first()
        return job, await session.get(MonthlyUsage, this_month())


async def test_run_step_stores_the_cost_on_the_job_and_the_month(
    start, job_queue, session_factory
):
    job_id = await start()
    search = CountedSearch()
    worker = Worker(job_queue, session_factory, llm=PricedLLM(), search=search)

    await worker.deliver_next()

    job, month = await totals(session_factory, job_id)
    for row in (job, month):
        assert row.model_calls == 2
        assert row.input_tokens == 105
        assert row.output_tokens == 20
        assert row.cost_usd == pytest.approx(0.01)
        assert row.unpriced_calls == 1
        assert row.search_calls > 0
        assert row.firecrawl_credits == 0


async def test_run_step_adds_failed_attempts_to_the_totals(
    start, job_queue, session_factory
):
    job_id = await start()
    llm = PricedLLM()
    llm.broken = True
    worker = Worker(job_queue, session_factory, llm=llm)
    with pytest.raises(JobStepFailed):
        await worker.deliver(job_id, 0)
    llm.broken = False

    await worker.deliver(job_id, 0)

    job, month = await totals(session_factory, job_id)
    assert job.model_calls == month.model_calls == 4
    assert job.cost_usd == month.cost_usd == pytest.approx(0.02)


async def test_month_keeps_the_cost_of_a_deleted_job(
    start, job_queue, session_factory, competitor, db_session
):
    job_id = await start()
    await Worker(job_queue, session_factory, llm=PricedLLM()).deliver_next()

    await db_session.delete(await db_session.get(type(competitor), competitor.id))
    await db_session.commit()

    job, month = await totals(session_factory, job_id)
    assert job is None
    assert month.cost_usd == pytest.approx(0.01)


async def test_run_step_goes_on_when_the_cost_cannot_be_saved(
    start, job_queue, session_factory, monkeypatch
):
    from src.costs.repository import MonthlyUsageRepository

    async def fail(*_args) -> None:
        raise RuntimeError("no")

    monkeypatch.setattr(MonthlyUsageRepository, "add", fail)
    job_id = await start()

    await Worker(job_queue, session_factory, llm=PricedLLM()).deliver_next()

    job, month = await totals(session_factory, job_id)
    assert month is None
    assert job.model_calls == 0  # neither total is changed without the other
    assert len(job_queue.messages) == 2  # the next step was queued


async def test_serper_counts_each_answered_search():
    from src.exceptions import ServiceError
    from src.providers.serper_client import SerperClient

    def answer(request: httpx.Request) -> httpx.Response:
        refused = b"refused" in request.content
        return httpx.Response(400 if refused else 200, json={"organic": []})

    client = SerperClient(transport=httpx.MockTransport(answer))
    with measure_usage() as usage:
        await client.search("acme")
        with pytest.raises(ServiceError):
            await client.search("refused")
    await client.close()

    assert usage.search_calls == 1


@pytest.mark.parametrize(
    "outcome, credits",
    [("scraped", 1), ("no answer", 1), ("refused", 0)],
    ids=["scraped", "no_answer", "refused"],
)
async def test_firecrawl_counts_the_credits_it_keeps(
    redis_client, monkeypatch, outcome: str, credits: int
):
    from src.config import settings
    from src.providers.firecrawl_client import FirecrawlClient

    def answer(request: httpx.Request) -> httpx.Response:
        if outcome == "no answer":
            raise httpx.ConnectError("down", request=request)
        status = 200 if outcome == "scraped" else 500
        return httpx.Response(status, json={"data": {"markdown": "Prices"}})

    monkeypatch.setattr(settings, "FIRECRAWL_API_KEY", "test")
    client = FirecrawlClient(redis_client, transport=httpx.MockTransport(answer))
    with measure_usage() as usage:
        await client.scrape("https://acme.example")
    await client.close()

    assert usage.firecrawl_credits == credits


async def test_admin_job_logs_show_cost(
    auth_client: AsyncClient,
    admin_client: AsyncClient,
    start,
    job_queue,
    session_factory,
):
    await start()
    await Worker(job_queue, session_factory, llm=PricedLLM()).deliver_next()

    response = await admin_client.get("/api/v1/admin/logs")

    [job] = response.json()["data"]
    assert job["cost_usd"] == pytest.approx(0.01)
    assert job["model_calls"] == 2
    assert job["unpriced_calls"] == 1


async def test_users_do_not_see_cost(
    auth_client: AsyncClient, start, job_queue, session_factory
):
    job_id = await start()
    await Worker(job_queue, session_factory, llm=PricedLLM()).deliver_next()

    response = await auth_client.get(f"/api/v1/research/jobs/{job_id}")

    assert "cost_usd" not in response.text
