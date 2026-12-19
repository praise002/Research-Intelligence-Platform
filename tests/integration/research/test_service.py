"""AC-PIP-7: one command researches a saved competitor and totals the cost."""

import uuid

import pytest

from src.agent.clients import ResearchClients
from src.agent.fakes import (
    FakeDeduplicator,
    FakeExtractor,
    FakeLLM,
    FakeSearch,
)
from src.exceptions import NotFound
from src.providers.usage import record_usage
from src.research.service import ResearchService


class PricedLLM(FakeLLM):
    def _record(self, role, system_prompt, user_message):
        super()._record(role, system_prompt, user_message)
        record_usage(role, input_tokens=100, output_tokens=10, cost_usd=0.001)


def clients(llm) -> ResearchClients:
    return ResearchClients(
        llm=llm,
        search=FakeSearch(),
        extractor=FakeExtractor(),
        deduplicator=FakeDeduplicator(),
    )


@pytest.fixture
async def competitor(db_session, current_user):
    from src.competitors.models import Competitor

    row = Competitor(
        user_id=current_user.id, name="Acme", main_url="https://acme.example"
    )
    db_session.add(row)
    await db_session.commit()
    return row


async def test_research_saved_competitor_returns_report_and_total_cost(
    db_session, competitor
):
    llm = PricedLLM()

    run = await ResearchService().research(competitor.uuid, clients(llm), db_session)

    assert "## Executive Summary" in run.state["report_content"]
    assert run.state["competitor_name"] == "Acme"
    assert run.state["competitor_url"] == "https://acme.example"
    assert run.state["user_id"] == competitor.user_uuid
    calls = len(llm.roles)
    assert run.usage.calls == calls
    assert run.usage.input_tokens == 100 * calls
    assert run.usage.output_tokens == 10 * calls
    assert run.usage.cost_usd == pytest.approx(0.001 * calls)
    assert run.usage.unpriced_calls == 0


async def test_research_unknown_competitor_raises_not_found(db_session):
    llm = FakeLLM()

    with pytest.raises(NotFound):
        await ResearchService().research(uuid.uuid4(), clients(llm), db_session)

    assert llm.roles == []


async def test_research_starts_from_the_competitors_most_useful_saved_pages(
    db_session, competitor
):
    from src.competitors.models import CompetitorSource

    paths = ["careers", "blog/news", "about", "pricing"]
    db_session.add_all(
        CompetitorSource(
            competitor_id=competitor.id,
            url=f"https://acme.example/{path}",
            source_type="website",
        )
        for path in paths
    )
    await db_session.commit()
    competitor_id = competitor.uuid
    db_session.expunge_all()

    run = await ResearchService().research(
        competitor_id, clients(FakeLLM()), db_session
    )

    assert run.state["saved_pages"] == [
        f"https://acme.example/{path}" for path in ("pricing", "blog/news", "about")
    ]
