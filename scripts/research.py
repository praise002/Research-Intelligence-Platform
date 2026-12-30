"""
Research one saved competitor with the real services and print the report, its
cost and whether it was traced. Spends API credits, so it is run by hand only.

    docker compose exec api python -m scripts.research <competitor-id>

The report is also written to rough/reports/, which git ignores.
"""

import argparse
import asyncio
import sys
import uuid
from pathlib import Path

from langchain_core.tracers.langchain import wait_for_all_tracers

from src.config import settings
from src.custom_logging import setup_logging
from src.db.database import async_engine, session_factory
from src.exceptions import ARCIPError
from src.providers.firecrawl_client import CREDITS_KEY
from src.providers.redis_client import create_redis
from src.research.clients import live_research_clients
from src.research.service import ResearchService
from src.tracing import configure_tracing

REPORTS = Path(__file__).resolve().parent.parent / "rough" / "reports"


async def main(competitor_id: uuid.UUID, firecrawl_limit: int) -> int:
    traced = configure_tracing()
    setup_logging()
    async_engine.echo = False  # SQL would bury the result
    redis = create_redis(settings.REDIS_URL)
    used_before = int(await redis.get(CREDITS_KEY) or 0)
    settings.FIRECRAWL_CREDIT_LIMIT = min(
        settings.FIRECRAWL_CREDIT_LIMIT, used_before + firecrawl_limit
    )
    try:
        async with live_research_clients(redis) as clients, session_factory() as db:
            run = await ResearchService().research(competitor_id, clients, db)
        credits = int(await redis.get(CREDITS_KEY) or 0) - used_before
    except ARCIPError as exc:
        print(f"\nResearch failed: {exc.message}")
        return 1
    finally:
        await redis.aclose()
        await async_engine.dispose()
        wait_for_all_tracers()

    state, usage = run.state, run.usage
    REPORTS.mkdir(parents=True, exist_ok=True)
    path = REPORTS / f"{state['job_id']}.md"
    path.write_text(state["report_content"] + "\n")
    print(f"\n{state['report_content']}\n")
    print(
        f"sources: {len(state['validated_sources'])}  "
        f"search rounds: {state['loop_count']}  "
        f"report retries: {state['eval_retry_count']}  "
        f"factuality: {state['factuality_verdict']}  "
        f"score: {state['quality_score']}"
    )
    unpriced = (
        f" (+{usage.unpriced_calls} calls without a price)"
        if usage.unpriced_calls
        else ""
    )
    print(
        f"model calls: {usage.calls}  tokens in/out: "
        f"{usage.input_tokens}/{usage.output_tokens}  "
        f"model cost: ${usage.cost_usd:.4f}{unpriced}  "
        f"Firecrawl credits: {credits}  (search credits not included)"
    )
    where = (
        f"LangSmith project {settings.LANGCHAIN_PROJECT!r}, run {state['job_id']}"
        if traced
        else "off (set LANGCHAIN_TRACING_V2=true and LANGCHAIN_API_KEY)"
    )
    print(f"trace: {where}")
    print(f"saved: {path.relative_to(REPORTS.parent.parent)}")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("competitor_id", type=uuid.UUID)
    parser.add_argument("--firecrawl-limit", type=int, default=5)
    arguments = parser.parse_args()
    sys.exit(asyncio.run(main(arguments.competitor_id, arguments.firecrawl_limit)))
