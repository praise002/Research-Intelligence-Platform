"""
AC-JOB-7: a full run through a real Celery worker and the test Redis. Only the
research services and the mail server are fake.
"""

import asyncio
from contextlib import asynccontextmanager

import pytest
from celery.contrib.testing.worker import start_worker
from fastapi_mail import FastMail
from sqlmodel import select

from src.agent.clients import ResearchClients
from src.agent.fakes import FakeDeduplicator, FakeExtractor, FakeLLM, FakeSearch
from src.competitors.models import Competitor
from src.config import settings
from src.exceptions import AgentError
from src.reports.models import Report
from src.research.enums import JobStatus
from src.research.models import Job
from src.research.service import ResearchService


class FailsOnce(FakeLLM):
    failed = False

    async def call_synthesis(self, system_prompt: str, sources: str) -> str:
        if not self.failed:
            self.failed = True
            raise AgentError("model down")
        return await super().call_synthesis(system_prompt, sources)


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list:
    """The mail server is faked; the worker would otherwise try to reach one."""
    messages: list = []

    async def send_message(_mailer, message, *args, **kwargs) -> None:
        messages.append(message)

    monkeypatch.setattr(FastMail, "send_message", send_message)
    return messages


@pytest.fixture
def worker(monkeypatch: pytest.MonkeyPatch, redis_client, sent):
    """A worker in a thread, building its dispatcher as the real one does."""
    from src.jobs import dispatch
    from src.tasks.celery_app import app

    llm = FailsOnce()

    @asynccontextmanager
    async def fake_clients(redis):
        yield ResearchClients(
            llm=llm,
            search=FakeSearch(),
            extractor=FakeExtractor(),
            deduplicator=FakeDeduplicator(),
        )

    monkeypatch.setattr(dispatch, "live_research_clients", fake_clients)
    monkeypatch.setattr(settings, "JOB_RETRY_DELAY_SECONDS", 0)
    with start_worker(app, pool="solo", perform_ping_check=False):
        yield llm


async def test_celery_worker_runs_a_job_to_its_report(
    worker, sent, committing_user, committing_session, redis_client
):
    from src.providers.redis_client import RedisClient
    from src.tasks.celery_app import CeleryQueue

    competitor = Competitor(
        user_id=committing_user.id, name="Acme", main_url="https://acme.example"
    )
    committing_session.add(competitor)
    await committing_session.commit()

    job = await ResearchService().trigger(
        competitor.uuid,
        committing_user.id,
        RedisClient(redis_client),
        CeleryQueue(),
        committing_session,
    )

    async with asyncio.timeout(30):
        while True:
            current = await committing_session.get(Job, job.id, populate_existing=True)
            await committing_session.commit()
            if current.status in (JobStatus.completed, JobStatus.failed):
                break
            await asyncio.sleep(0.2)

    assert current.status == JobStatus.completed
    reports = await committing_session.exec(
        select(Report).where(Report.job_id == job.id)
    )
    [report] = reports.all()
    assert "## Executive Summary" in report.content
    assert worker.failed  # one step failed and was delivered again

    async with asyncio.timeout(30):
        while report.delivered_at is None:
            await asyncio.sleep(0.2)
            await committing_session.refresh(report)
            await committing_session.commit()
    assert len(sent) == 1
