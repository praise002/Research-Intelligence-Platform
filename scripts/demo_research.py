"""
Run the research graph with fake clients and print the report. Nothing external
is called and the content is made up.

    venv/bin/python -m scripts.demo_research
    venv/bin/python -m scripts.demo_research --low-score   # watch the retries
"""

import asyncio
import sys
import uuid

from src.agent.clients import ResearchClients
from src.agent.fakes import (
    FakeCommunity,
    FakeDeduplicator,
    FakeExtractor,
    FakeLLM,
    FakeSearch,
)
from src.agent.graph import run_research
from src.agent.schemas import EvaluationOutput
from src.agent.state import new_state
from src.research.enums import TriggerSource


class HarshLLM(FakeLLM):
    """Fails every report, so the retry loop runs to its limit."""

    async def call_evaluator(self, system_prompt, report):
        await super().call_evaluator(system_prompt, report)
        print(f"attempt {self.roles.count('evaluator')}: scored 2.0, below the bar")
        return EvaluationOutput(
            coverage=2,
            accuracy=2,
            actionability=2,
            structure=2,
            feedback="Add specific next actions.",
        )


async def main(llm: FakeLLM) -> None:
    state = new_state(
        competitor_id=uuid.uuid4(),
        competitor_name="Example Ltd",
        competitor_url="https://example.com",
        user_id=uuid.uuid4(),
        job_id=uuid.uuid4(),
        trigger_source=TriggerSource.api,
    )
    clients = ResearchClients(
        llm=llm,
        search=FakeSearch(),
        extractor=FakeExtractor(),
        deduplicator=FakeDeduplicator(),
        community=(FakeCommunity("Hacker News"), FakeCommunity("Bluesky")),
    )
    result = await run_research(state, clients)
    print(f"\n{result['report_content']}\n")
    print(
        f"sources: {len(result['validated_sources'])}  "
        f"factuality: {result['factuality_verdict']}  "
        f"score: {result['quality_score']}  "
        f"retries: {result['eval_retry_count']}"
    )


if __name__ == "__main__":
    asyncio.run(main(HarshLLM() if "--low-score" in sys.argv else FakeLLM()))
