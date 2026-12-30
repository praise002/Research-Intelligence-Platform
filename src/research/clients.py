"""The real clients of the research graph, wired together and closed after use."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from redis.asyncio import Redis

from src.agent.clients import ResearchClients
from src.competitors.discovery import SiteDiscovery
from src.db.database import session_factory
from src.products.site import ProductSiteReader
from src.providers.community import BlueskySource, HackerNewsSource
from src.providers.embedding_client import EmbeddingClient
from src.providers.firecrawl_client import FirecrawlClient
from src.providers.llm_client import LLMClient
from src.providers.page_extractor import WebPageExtractor
from src.providers.redis_client import RedisClient
from src.providers.serper_client import SerperClient
from src.research.caching import CachedExtractor, CachedSearch
from src.research.dedup import VectorDeduplicator


@asynccontextmanager
async def live_research_clients(redis: Redis) -> AsyncIterator[ResearchClients]:
    """`redis` belongs to the caller and is left open."""
    llm, embedder, serper = LLMClient(), EmbeddingClient(), SerperClient()
    firecrawl = FirecrawlClient(redis)
    pages = WebPageExtractor(firecrawl)
    community = (HackerNewsSource(), BlueskySource())
    cache = RedisClient(redis)
    try:
        yield ResearchClients(
            llm=llm,
            search=CachedSearch(serper, cache, embedder, session_factory),
            extractor=CachedExtractor(pages, cache),
            deduplicator=VectorDeduplicator(embedder, session_factory),
            community=community,
            fresh_search=serper,
            fresh_extractor=pages,
            product_site=ProductSiteReader(SiteDiscovery(), cache),
        )
    finally:
        for client in (llm, embedder, serper, firecrawl, pages, *community):
            await client.close()
