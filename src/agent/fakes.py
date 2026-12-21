"""
Offline stand-ins for every external service, with fixed, made-up data. Used by
the tests and `scripts/demo_research.py`.
"""

import re
import uuid

from src.agent.clients import CommunityPost
from src.agent.schemas import (
    ChangesOutput,
    EvaluationOutput,
    FactualityOutput,
    QueryGeneratorOutput,
    RelevanceOutput,
)
from src.agent.state import Source

FAKE_PAGE = (
    "This is made-up sample text from {url}. The company changed the price of "
    "its team plan this month, and customers say that setup is quick but that "
    "support replies are slow."
)

FAKE_REPORT = """## Executive Summary
Sample report: the competitor changed its team pricing while support complaints
continue [1].

## SWOT Analysis
### Strengths
Setup is described as quick [1].

### Weaknesses
Support replies are described as slow [1].

### Opportunities
Your company could compete on faster support [1].

### Threats
The new team pricing may draw your price-sensitive customers [1].

## Trends
Pricing changes and support complaints appear in the sample sources [1].

""" + "\n".join(
    f"Made-up sample sentence {n} gives this report a realistic length so that "
    "the output checks have something to read [1]."
    for n in range(1, 31)
)


class FakeLLM:
    """Records each call, so a test can see what a model would have received."""

    def __init__(self) -> None:
        self.roles: list[str] = []
        self.prompts: list[str] = []

    def _record(self, role: str, system_prompt: str, user_message: str) -> None:
        self.roles.append(role)
        self.prompts.append(f"{system_prompt}\n{user_message}")

    async def call_query_generator(
        self, system_prompt: str, competitor_context: str
    ) -> QueryGeneratorOutput:
        self._record("query_generator", system_prompt, competitor_context)
        return QueryGeneratorOutput(
            web=["sample pricing", "sample features"],
            news=["sample news"],
            social=["sample reviews", "sample discussion"],
        )

    async def call_relevance_check(
        self, system_prompt: str, sources: str
    ) -> RelevanceOutput:
        self._record("relevance", system_prompt, sources)
        return RelevanceOutput(unrelated=[])

    async def call_change_detector(
        self, system_prompt: str, sources: str
    ) -> ChangesOutput:
        self._record("changes", system_prompt, sources)
        return ChangesOutput(changes=[])

    async def call_summariser(self, system_prompt: str, source_content: str) -> str:
        self._record("summariser", system_prompt, source_content)
        return "Sample summary: team pricing changed and support is described as slow."

    async def call_synthesis(self, system_prompt: str, sources: str) -> str:
        self._record("synthesis", system_prompt, sources)
        return "Team pricing changed, and customers report slow support [1]."

    async def call_formatter(self, system_prompt: str, analysis: str) -> str:
        self._record("formatter", system_prompt, analysis)
        return FAKE_REPORT

    async def call_factuality_check(
        self, system_prompt: str, report: str
    ) -> FactualityOutput:
        self._record("factuality", system_prompt, report)
        return FactualityOutput(verdict="clean")

    async def call_evaluator(self, system_prompt: str, report: str) -> EvaluationOutput:
        self._record("evaluator", system_prompt, report)
        return EvaluationOutput(
            coverage=4,
            accuracy=5,
            actionability=4,
            structure=4,
            feedback="Add specific next actions.",
        )


class FakeSearch:
    """Two results per query, at addresses derived from the query."""

    def __init__(self) -> None:
        self.queries: list[str] = []
        self.date_ranges: list[str | None] = []
        self.scopes: list[str | None] = []

    async def search(
        self,
        query: str,
        max_results: int = 5,
        date_range: str | None = "month",
        scope: str | None = None,
    ) -> list[dict]:
        self.queries.append(query)
        self.date_ranges.append(date_range)
        self.scopes.append(scope)
        slug = re.sub(r"\W+", "-", query.lower()).strip("-")
        return [
            {
                "url": f"https://example.com/{slug}/{n}",
                "title": f"Sample result {n}",
                "snippet": "",
            }
            for n in range(1, 3)
        ][:max_results]


_DEFAULT = object()


class FakeExtractor:
    """Returns `page` for every address; the default is sample text."""

    def __init__(self, page: str | None | object = _DEFAULT) -> None:
        self.page = page
        self.urls: list[str] = []

    async def extract(self, url: str, source_type: str = "website") -> str | None:
        self.urls.append(url)
        if self.page is _DEFAULT:
            return FAKE_PAGE.format(url=url)
        return self.page  # type: ignore[return-value]


class FakeProductSite:
    """The addresses of a product's site: `urls`, or an error when told to fail."""

    def __init__(
        self, urls: list[str] | None = None, error: Exception | None = None
    ) -> None:
        self.urls = ["https://product.example/pricing"] if urls is None else urls
        self.error = error
        self.calls: list[tuple[uuid.UUID, str]] = []

    async def pages(self, product_id: uuid.UUID, website: str) -> list[str]:
        self.calls.append((product_id, website))
        if self.error:
            raise self.error
        return self.urls


class FakeCommunity:
    """One post, at an address derived from the source's name."""

    def __init__(self, name: str = "Hacker News") -> None:
        self.name = name
        self.names: list[str] = []

    async def search(self, competitor_name: str, limit: int) -> list[CommunityPost]:
        self.names.append(competitor_name)
        slug = self.name.lower().replace(" ", "-")
        text = (
            f"Made-up {self.name} post: the team says that the new pricing is hard "
            "to follow and that they are comparing this tool with another one."
        )
        return [CommunityPost(url=f"https://{slug}.example/1", text=text)][:limit]


class FakeDeduplicator:
    """Treats only identical text as a repeat."""

    def __init__(self) -> None:
        self.seen: dict[uuid.UUID, set[str]] = {}

    async def unique(self, run_id: uuid.UUID, sources: list[Source]) -> list[Source]:
        seen = self.seen.setdefault(run_id, set())
        kept = []
        for source in sources:
            if source["content"] not in seen:
                seen.add(source["content"])
                kept.append(source)
        return kept
