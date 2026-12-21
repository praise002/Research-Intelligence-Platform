"""
The external services the research graph uses (R-PIP-2). Each is injected, so
the graph runs with the fakes in `agent/fakes.py` as well as real clients.
"""

import uuid
from dataclasses import dataclass
from typing import Protocol

from src.agent.schemas import (
    ChangesOutput,
    EvaluationOutput,
    FactualityOutput,
    QueryGeneratorOutput,
    RelevanceOutput,
)
from src.agent.state import Source


class ResearchLLM(Protocol):
    async def call_query_generator(
        self, system_prompt: str, competitor_context: str
    ) -> QueryGeneratorOutput: ...

    async def call_relevance_check(
        self, system_prompt: str, sources: str
    ) -> RelevanceOutput: ...

    async def call_change_detector(
        self, system_prompt: str, sources: str
    ) -> ChangesOutput: ...

    async def call_summariser(self, system_prompt: str, source_content: str) -> str: ...

    async def call_synthesis(self, system_prompt: str, sources: str) -> str: ...

    async def call_formatter(self, system_prompt: str, analysis: str) -> str: ...

    async def call_factuality_check(
        self, system_prompt: str, report: str
    ) -> FactualityOutput: ...

    async def call_evaluator(
        self, system_prompt: str, report: str
    ) -> EvaluationOutput: ...


class SearchClient(Protocol):
    async def search(
        self,
        query: str,
        max_results: int = 5,
        date_range: str | None = "month",
        scope: str | None = None,
    ) -> list[dict]:
        """
        {url, title, snippet} dicts. `scope` allows a cache to reuse the results
        of a similar query with the same scope.
        """
        ...


class ProductSite(Protocol):
    async def pages(self, product_id: uuid.UUID, website: str) -> list[str]:
        """Up to three addresses of the product's site. Raises ServiceError."""
        ...


class PageExtractor(Protocol):
    async def extract(self, url: str, source_type: str = "website") -> str | None:
        """The page's text, or None when there is none to use."""
        ...


class Embedder(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class Deduplicator(Protocol):
    async def unique(self, run_id: uuid.UUID, sources: list[Source]) -> list[Source]:
        """Those that repeat no source of this run. Raises ServiceError."""
        ...


@dataclass(frozen=True)
class CommunityPost:
    url: str
    text: str


class CommunitySource(Protocol):
    name: str  # used in the warning when it fails

    async def search(self, competitor_name: str, limit: int) -> list[CommunityPost]:
        """Recent posts about the competitor. Raises ServiceError when it fails."""
        ...


@dataclass(frozen=True)
class ResearchClients:
    llm: ResearchLLM
    search: SearchClient
    extractor: PageExtractor
    deduplicator: Deduplicator
    community: tuple[CommunitySource, ...] = ()
    # For alert scans, which need pages and results as they are now: `search`
    # and `extractor` may answer from a cache.
    fresh_search: SearchClient | None = None
    fresh_extractor: PageExtractor | None = None
    # Without it, a product's site is not read.
    product_site: ProductSite | None = None
