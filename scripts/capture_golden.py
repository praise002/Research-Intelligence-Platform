"""
Collect one saved competitor's sources with the real services and keep them as a
golden snapshot. Spends search and model credits, so it asks first.

    docker compose exec api python -m scripts.capture_golden <competitor-id>

The snapshot holds text from other people's pages: read it before committing it.
"""

import argparse
import asyncio
import sys
import uuid
from datetime import UTC, datetime

from src.agent.enums import ResearchStep
from src.agent.steps import FIRST_STEP, run_step
from src.competitors.repository import CompetitorRepository
from src.config import settings
from src.custom_logging import setup_logging
from src.db.database import async_engine, session_factory
from src.evals.dataset import SNAPSHOTS, Snapshot
from src.evals.pipes import confirmed, slugify
from src.exceptions import ARCIPError
from src.providers.redis_client import create_redis
from src.providers.usage import measure_usage
from src.research.clients import live_research_clients
from src.research.enums import TriggerSource
from src.research.pipes import initial_state


async def main(competitor_id: uuid.UUID, assume_yes: bool, replace: bool) -> int:
    setup_logging()
    async_engine.echo = False
    async with session_factory() as session:
        competitor = await CompetitorRepository().get_by_uuid(competitor_id, session)
    if competitor is None:
        print("Competitor not found.")
        return 1
    slug = slugify(competitor.name)
    path = SNAPSHOTS / f"{slug}.json"
    if path.exists() and not replace:
        print(f"{path.name} exists. Use --replace to overwrite it and its facts.")
        return 1
    question = f"Collect sources for {competitor.name}? This spends API credits."
    if not confirmed(question, assume_yes):
        print("Nothing was run.")
        return 1

    redis = create_redis(settings.REDIS_URL)
    state = initial_state(competitor, uuid.uuid4(), TriggerSource.api)
    try:
        with measure_usage() as usage:
            async with live_research_clients(redis) as clients:
                step = FIRST_STEP
                while step == ResearchStep.gather:
                    state, step = await run_step(step, state, clients)
        snapshot = Snapshot(
            slug=slug,
            competitor_name=competitor.name,
            competitor_url=competitor.main_url,
            captured_at=datetime.now(UTC),
            sources=state["validated_sources"],
        )
    except (ARCIPError, ValueError) as exc:
        print(f"Capture failed: {exc}")
        return 1
    finally:
        await redis.aclose()
        await async_engine.dispose()

    SNAPSHOTS.mkdir(parents=True, exist_ok=True)
    path.write_text(snapshot.model_dump_json(indent=2) + "\n")
    for source in snapshot.sources:
        print(f"  {source.source_type:8} {source.url}")
    print(
        f"{len(snapshot.sources)} sources saved to {path.name}. "
        f"Model cost: ${usage.cost_usd:.4f}, searches: {usage.search_calls}, "
        f"Firecrawl credits: {usage.firecrawl_credits}."
    )
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("competitor_id", type=uuid.UUID)
    parser.add_argument("--yes", action="store_true", help="do not ask")
    parser.add_argument("--replace", action="store_true")
    arguments = parser.parse_args()
    sys.exit(
        asyncio.run(main(arguments.competitor_id, arguments.yes, arguments.replace))
    )
