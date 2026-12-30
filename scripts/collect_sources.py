"""
Collect and check sources for one competitor with the real services: the data
collection part of the research graph. Spends API credits, so it is run by hand
only. Run it twice to see the caches at work.

    docker compose exec api python -m scripts.collect_sources \\
        "Notion" https://www.notion.com --firecrawl-limit 5
"""

import argparse
import asyncio
import uuid

from src.agent.graph import route_after_validation
from src.agent.nodes import ResearchNodes
from src.agent.state import new_state
from src.config import settings
from src.custom_logging import setup_logging
from src.db.database import async_engine
from src.providers.firecrawl_client import CREDITS_KEY
from src.providers.redis_client import create_redis
from src.research.clients import live_research_clients
from src.research.enums import TriggerSource


async def main(name: str, url: str, firecrawl_limit: int) -> None:
    setup_logging()
    async_engine.echo = False  # SQL would bury the result
    redis = create_redis(settings.REDIS_URL)
    used_before = int(await redis.get(CREDITS_KEY) or 0)
    settings.FIRECRAWL_CREDIT_LIMIT = min(
        settings.FIRECRAWL_CREDIT_LIMIT, used_before + firecrawl_limit
    )
    state = new_state(
        # The same address means the same competitor, so runs share its caches.
        competitor_id=uuid.uuid5(uuid.NAMESPACE_URL, url),
        competitor_name=name,
        competitor_url=url,
        user_id=uuid.uuid4(),
        job_id=uuid.uuid4(),
        trigger_source=TriggerSource.api,
    )
    try:
        async with live_research_clients(redis) as clients:
            nodes = ResearchNodes(clients)
            while True:
                state.update(await nodes.generate_queries(state))
                state.update(await nodes.collect_sources(state))
                update = await nodes.validate_sources(state)
                update["loop_count"] += state["loop_count"]  # the graph adds it
                state.update(update)
                if route_after_validation(state) != "generate_queries":
                    break

        print(f"\nQueries: {state['queries']}\n")
        for number, source in enumerate(state["validated_sources"], start=1):
            start = " ".join(source["content"].split())[:90]
            print(
                f"[{number}] {source['source_type']:7} "
                f"{source['credibility_score']:.1f} "
                f"{len(source['content']):>6} chars  {source['url']}\n    {start}"
            )
        used = int(await redis.get(CREDITS_KEY) or 0) - used_before
        print(
            f"\nRounds: {state['loop_count']}. Tried {len(state['seen_urls'])} "
            f"addresses, kept {len(state['validated_sources'])}. "
            f"Firecrawl credits: {used}"
        )
        for warning in state["warnings"]:
            print(f"Warning: {warning}")
    finally:
        await redis.aclose()
        await async_engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("name")
    parser.add_argument("url")
    parser.add_argument("--firecrawl-limit", type=int, default=5)
    arguments = parser.parse_args()
    asyncio.run(main(arguments.name, arguments.url, arguments.firecrawl_limit))
