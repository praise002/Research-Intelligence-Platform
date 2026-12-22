"""
The research steps. Each reads the state and returns only the fields it changed.
Clients are injected, so no node knows whether they are real.
"""

import asyncio
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import zip_longest

from src.agent.changes import accepted_changes, fingerprint
from src.agent.citations import remove_unsupported_citations
from src.agent.clients import (
    CommunitySource,
    PageExtractor,
    ResearchClients,
    SearchClient,
)
from src.agent.input_guards import (
    check_prompt_injection,
    redact_pii,
    run_all_input_guards,
)
from src.agent.output_guards import run_all_output_guards
from src.agent.pipes import reference_for
from src.agent.prompts.changes import build_changes_prompt
from src.agent.prompts.evaluation import build_evaluation_prompt
from src.agent.prompts.factuality import build_factuality_prompt
from src.agent.prompts.queries import build_queries_prompt
from src.agent.prompts.relevance import build_relevance_prompt
from src.agent.prompts.report import build_report_prompt
from src.agent.prompts.summaries import build_summary_prompt
from src.agent.prompts.synthesis import build_synthesis_prompt
from src.agent.schemas import FactualityOutput
from src.agent.scoring import credibility
from src.agent.state import ResearchState, Source
from src.alerts.pipes import address_key
from src.config import settings
from src.custom_logging import get_logger
from src.exceptions import AgentError, ResearchJobError, ServiceError
from src.research.enums import JobType

log = get_logger(__name__)

# Shown in the report; the score itself never is.
UNSUPPORTED_WARNING = "Some claims in this report may not be supported by its sources."
UNCHECKED_WARNING = "The report's claims could not be checked against its sources."
UNGRADED_WARNING = "This report's quality could not be assessed."
LOW_QUALITY_WARNING = "This report did not meet our quality bar; treat it with care."


@dataclass(frozen=True)
class Channel:
    source_type: str
    query_limit: int  # a model that writes more cannot spend more
    date_range: str | None
    # Opinion sites often refuse readers; the search excerpt then stands in.
    use_excerpt: bool = False


CHANNELS = {
    "web": Channel("website", 2, None),  # a pricing page may be old and current
    "news": Channel("news", 1, "month"),
    "social": Channel("social", 2, "year", use_excerpt=True),
}
# Searches run for every competitor, written here and not by a model.
OPINION_SEARCHES = (
    (
        Channel("review", 1, "year", use_excerpt=True),
        "{name} reviews site:g2.com OR site:capterra.com OR site:trustpilot.com",
    ),
    (Channel("social", 1, "year", use_excerpt=True), "{name} site:reddit.com"),
)
RELEVANCE_CHARS = 400  # enough to tell what a source is about
SCAN_SOURCE_CHARS = 6000  # of each source an alert scan compares
# A link that only redirects through the search engine cannot be cited.
REDIRECT_LINK = "https://www.google.com/goto"


@dataclass(frozen=True)
class Candidate:
    url: str
    source_type: str
    content: str | None = None  # already known, so nothing is fetched
    excerpt: str | None = None  # used when the page cannot be read
    is_post: bool = False  # a community post, in English


SOURCES_SECTION = re.compile(
    r"^#{1,6}[ \t]*Sources\b.*", re.IGNORECASE | re.MULTILINE | re.DOTALL
)


def _candidate(result: dict, channel: Channel) -> Candidate:
    url, snippet = result["url"], result.get("snippet", "").strip()
    excerpt = None
    if channel.use_excerpt and snippet and not url.startswith(REDIRECT_LINK):
        excerpt = f"Search result excerpt: {result.get('title', '')}\n{snippet}"
    return Candidate(url, channel.source_type, excerpt=excerpt)


def _source(candidate: Candidate, content: str) -> Source:
    source = Source(
        url=candidate.url,
        source_type=candidate.source_type,
        content=content,
        credibility_score=0.0,
        summary="",
    )
    if candidate.is_post:
        source["is_post"] = True
    return source


def _scored(state: ResearchState) -> list[Source]:
    """This round's sources that can be trusted enough, with their scores."""
    scored = [
        Source(
            **{
                **source,
                "credibility_score": credibility(
                    source["url"], state["competitor_url"]
                ),
            }
        )
        for source in state["raw_sources"]
    ]
    return [
        source
        for source in scored
        if source["credibility_score"] >= settings.CREDIBILITY_SCORE_THRESHOLD
    ]


PRODUCT_UNREADABLE_WARNING = (
    "Your product's website could not be read, so what the report says "
    "about your product is limited."
)


def own_sources(state: ResearchState) -> list[Source]:
    """
    The user's own product as sources (spec 015): the typed description first,
    then the pages read from its website. They never count as the competitor's.
    """
    product = state.get("product")
    if not product:
        return []
    found: list[Source] = []
    description = redact_pii(check_prompt_injection(product["description"] or ""))
    if description.strip():
        found.append(
            Source(
                url=f"Your description of {product['name']}",
                source_type="website",
                content=description,
                credibility_score=1.0,
                summary=description,
                own=True,
            )
        )
    found.extend(
        Source(**{**source, "own": True}) for source in state.get("product_sources", [])
    )
    return found


def cited_sources(state: ResearchState) -> list[Source]:
    """Every source a citation may point at: the competitor's, then the user's."""
    return [*state["validated_sources"], *own_sources(state)]


def numbered_summaries(sources: list[Source]) -> str:
    """The numbering here is the one every citation refers to."""
    return "\n\n".join(
        f"[{number}] ({source['source_type']})"
        f"{' (your product)' if source.get('own') else ''} "
        f"{source['url']}\n{source['summary']}"
        for number, source in enumerate(sources, start=1)
    )


def add_sources_section(report: str, sources: list[Source]) -> str:
    """Lists the collected sources in code, replacing any list the model wrote."""
    body = SOURCES_SECTION.sub("", report).rstrip()
    lines = [(number, source) for number, source in enumerate(sources, start=1)]
    theirs = "\n".join(f"[{n}] {s['url']}" for n, s in lines if not s.get("own"))
    yours = "\n".join(f"[{n}] {s['url']}" for n, s in lines if s.get("own"))
    section = f"{body}\n\n## Sources\n{theirs}"
    return f"{section}\n\n### Your product\n{yours}" if yours else section


def _own_numbers(state: ResearchState) -> tuple[str | None, set[int]]:
    """The product's name and the numbers its sources carry in the report."""
    start = len(state["validated_sources"])
    count = len(own_sources(state))
    return _product_name(state), set(range(start + 1, start + count + 1))


def _product_name(state: ResearchState) -> str | None:
    """The product's name, only when there is something known about it."""
    product = state.get("product")
    return product["name"] if product and own_sources(state) else None


def _product_unreadable(warnings: list[str]) -> bool:
    """A site that failed to read already has its own warning."""
    return PRODUCT_UNREADABLE_WARNING in warnings


NO_PRODUCT_WARNING = (
    "Describe your product (a website or a short description) so the report "
    "can say where the competitor is weaker or stronger than it."
)


class ResearchNodes:
    def __init__(self, clients: ResearchClients) -> None:
        self.clients = clients

    async def generate_queries(self, state: ResearchState) -> dict:
        prompt = build_queries_prompt(
            competitor_name=state["competitor_name"],
            competitor_url=state["competitor_url"],
            request_type=state["request_type"],
            year=datetime.now(UTC).year,
            retry_context=state["validation_feedback"],
        )
        output = await self.clients.llm.call_query_generator(prompt.system, prompt.user)
        return {"queries": output.model_dump()}

    async def plan_scan(self, state: ResearchState) -> dict:
        """A scan's one search of its own is written here, not by a model."""
        queries = {"web": [], "news": [f"{state['competitor_name']} news"]}
        return {"queries": {**queries, "social": []}}

    async def detect_changes(self, state: ResearchState) -> dict:
        """
        The short path of an alert scan (R-SCH-4). Only sources that are new or
        changed are compared with the last report, by a cheap model.
        """
        sources = _scored(state)
        if not sources:
            raise ResearchJobError("No usable sources were found for this competitor")
        seen = state.get("seen_sources", {})
        texts = {s["url"]: s["content"][:SCAN_SOURCE_CHARS] for s in sources}
        changed = [
            source
            for source in sources
            if seen.get(address_key(source["url"])) != fingerprint(texts[source["url"]])
        ][: settings.TARGET_SOURCE_COUNT]
        # Remembered once judged; those over the limit wait for the next scan.
        judged = {s["url"]: fingerprint(texts[s["url"]]) for s in changed}
        relevant = await self._relevant(state, changed, [])
        if not relevant:
            return {"changes": [], "new_fingerprints": judged}
        known = state.get("known_alerts", [])
        prompt = build_changes_prompt(
            competitor_name=state["competitor_name"],
            report=state.get("last_report", ""),
            known_alerts=known,
            sources=[(s["url"], texts[s["url"]]) for s in relevant],
        )
        output = await self.clients.llm.call_change_detector(prompt.system, prompt.user)
        changes = accepted_changes(
            output,
            [source["url"] for source in relevant],
            known,
            settings.MAX_ALERTS_PER_SCAN,
        )
        return {"changes": changes, "new_fingerprints": judged}

    async def collect_sources(self, state: ResearchState) -> dict:
        """
        A failed search, page or community source is a warning, not an error.
        A later round runs only the model's new queries and tries new addresses.
        """
        name = state["competitor_name"]
        first_round = state["loop_count"] == 0
        # A later round wants different results, not a similar query's.
        scope = str(state["competitor_id"]) if first_round else None
        seen = set(state["seen_urls"])
        searches = [
            (channel, query)
            for key, channel in CHANNELS.items()
            for query in [q for q in state["queries"][key] if q.strip()][
                : channel.query_limit
            ]
        ]
        if first_round:
            searches += [
                (channel, template.format(name=name))
                for channel, template in OPINION_SEARCHES
            ]
        sources = self.clients.community if first_round else ()
        search, extractor = self.clients.search, self.clients.extractor
        if state["request_type"] == JobType.alert_scan:
            search = self.clients.fresh_search or search
            extractor = self.clients.fresh_extractor or extractor
        results, community = await asyncio.gather(
            asyncio.gather(
                *(
                    self._search(search, query, channel, scope)
                    for channel, query in searches
                )
            ),
            asyncio.gather(*(self._posts(source, name) for source in sources)),
        )

        ranked = [
            [_candidate(result, channel) for result in found or []]
            for (channel, _), found in zip(searches, results, strict=True)
        ]
        ranked += [posts or [] for posts in community]
        # One result from each list in turn, so a later limit keeps every channel.
        own = state["saved_pages"][: settings.SAVED_PAGE_LIMIT] if first_round else []
        # The competitor's own pages go first, so no limit can crowd them out.
        candidates: dict[str, Candidate] = {
            url: Candidate(url, "website") for url in own if url not in seen
        }
        for row in zip_longest(*ranked):
            for candidate in filter(None, row):
                if candidate.url and candidate.url not in seen:
                    candidates.setdefault(candidate.url, candidate)

        pages = await asyncio.gather(
            *(self._read(candidate, extractor) for candidate in candidates.values())
        )
        fetched_sources = [
            _source(candidate, content)
            for candidate, (content, _) in zip(candidates.values(), pages, strict=True)
            if content
        ]
        # Guarded before it enters the state, so neither a model nor a trace
        # ever sees the text as fetched.
        raw_sources = run_all_input_guards(fetched_sources)

        warnings = list(state["warnings"])
        if failed := results.count(None):
            warnings.append(
                f"{failed} of {len(searches)} searches failed, "
                "so findings may be incomplete."
            )
        warnings += [
            f"{source.name} could not be searched."
            for source, posts in zip(sources, community, strict=True)
            if posts is None
        ]
        fetched = [read for _, read in pages if read is not None]
        if unread := fetched.count(False):
            excerpts = sum(read is False and bool(text) for text, read in pages)
            detail = (
                f"; {excerpts} are represented by search excerpts" if excerpts else ""
            )
            warnings.append(
                f"{unread} of {len(fetched)} pages could not be read{detail}."
            )
        update: dict = {
            "raw_sources": raw_sources,
            "seen_urls": [*state["seen_urls"], *candidates],
        }
        if first_round and state["request_type"] != JobType.alert_scan:
            product_sources, product_warnings = await self._read_product(state)
            update["product_sources"] = product_sources
            warnings += product_warnings
        update["warnings"] = list(dict.fromkeys(warnings))
        return update

    async def _read_product(
        self, state: ResearchState
    ) -> tuple[list[Source], list[str]]:
        """
        The text of a few pages of the user's own site, kept out of the
        competitor's sources (R-PRD-13). A site that cannot be read is a
        warning, never a failure (R-PRD-12).
        """
        product, site = state.get("product"), self.clients.product_site
        if not product or not product["website"] or site is None:
            return [], []
        warning = PRODUCT_UNREADABLE_WARNING
        try:
            urls = await site.pages(product["id"], product["website"])
        except ServiceError:
            log.warning("research.product_site.unreadable")
            return [], [warning]
        texts = await asyncio.gather(
            *(self.clients.extractor.extract(url, "website") for url in urls)
        )
        read = [
            _source(Candidate(url, "website"), text)
            for url, text in zip(urls, texts, strict=True)
            if text
        ]
        # The same guards as any fetched text, before a model sees it.
        cleaned = run_all_input_guards(read)
        sources = [
            Source(
                **{
                    **source,
                    "summary": source["content"][: settings.PRODUCT_PAGE_CHARS],
                }
            )
            for source in cleaned
        ]
        return sources, [] if sources else [warning]

    async def _search(
        self, search: SearchClient, query: str, channel: Channel, scope: str | None
    ) -> list[dict] | None:
        try:
            return await search.search(
                query, date_range=channel.date_range, scope=scope
            )
        except ServiceError:
            return None

    async def _posts(
        self, source: CommunitySource, name: str
    ) -> list[Candidate] | None:
        try:
            posts = await source.search(name, settings.COMMUNITY_RESULTS)
        except ServiceError:
            return None
        # Both community sources are English: one by nature, one by request.
        return [
            Candidate(post.url, "social", content=post.text, is_post=True)
            for post in posts
        ]

    async def _read(
        self, candidate: Candidate, extractor: PageExtractor
    ) -> tuple[str | None, bool | None]:
        """(content, whether the page was read); None when nothing was fetched."""
        if candidate.content is not None:
            return candidate.content, None
        page = await extractor.extract(candidate.url, candidate.source_type)
        return page or candidate.excerpt, bool(page)

    async def validate_sources(self, state: ResearchState) -> dict:
        """Drops weak, off-topic and repeated sources."""
        warnings = list(state["warnings"])
        credible = _scored(state)
        relevant = await self._relevant(state, credible, warnings)
        try:
            new = await self.clients.deduplicator.unique(state["job_id"], relevant)
        except ServiceError:
            warnings.append("Sources could not be checked for duplicates.")
            new = relevant

        sources = [*state["validated_sources"], *new][: settings.TARGET_SOURCE_COUNT]
        is_sufficient = len(sources) >= settings.MIN_SOURCE_COUNT
        last_round = state["loop_count"] + 1 >= settings.MAX_RESEARCH_LOOPS
        if not sources and last_round:
            raise ResearchJobError("No usable sources were found for this competitor")

        feedback = ""
        if not is_sufficient:
            tried = [
                query for queries in state["queries"].values() for query in queries
            ]
            feedback = (
                f"Previous queries: {tried}. "
                f"Sources that passed validation: {len(sources)}."
            )
        return {
            "validated_sources": sources,
            "is_sufficient": is_sufficient,
            "loop_count": 1,
            "validation_feedback": feedback,
            "warnings": list(dict.fromkeys(warnings)),
        }

    async def _relevant(
        self, state: ResearchState, sources: list[Source], warnings: list[str]
    ) -> list[Source]:
        """
        Drops what a cheap model finds is about something else (R-PIP-13). The
        competitor's saved pages are its own and are not questioned.
        """
        own = set(state["saved_pages"])
        trusted = [source for source in sources if source["url"] in own]
        sources = [source for source in sources if source["url"] not in own]
        if not sources:
            return trusted
        prompt = build_relevance_prompt(
            competitor_name=state["competitor_name"],
            competitor_url=state["competitor_url"],
            sources=[(s["url"], s["content"][:RELEVANCE_CHARS]) for s in sources],
            reference=reference_for(
                state["saved_pages"], [*state["validated_sources"], *trusted]
            ),
        )
        try:
            result = await self.clients.llm.call_relevance_check(
                prompt.system, prompt.user
            )
        except AgentError:
            warnings.append(
                "Sources could not be checked for relevance to this competitor."
            )
            return [*trusted, *sources]
        unrelated = set(result.unrelated)
        kept = []
        for number, source in enumerate(sources, start=1):
            if number in unrelated:
                log.info("research.source.unrelated", url=source["url"])
            else:
                kept.append(source)
        return [*trusted, *kept]

    async def summarise_sources(self, state: ResearchState) -> dict:
        """
        A source that cannot be summarised is dropped with a warning. The run
        fails only when none can be.
        """

        async def summarise(source: Source) -> Source | None:
            prompt = build_summary_prompt(
                competitor_name=state["competitor_name"],
                url=source["url"],
                source_type=source["source_type"],
                content=source["content"],
            )
            try:
                summary = await self.clients.llm.call_summariser(
                    prompt.system, prompt.user
                )
            except AgentError:
                log.warning("research.source.not_summarised", url=source["url"])
                return None
            return {**source, "summary": summary}

        results = await asyncio.gather(*map(summarise, state["validated_sources"]))
        sources = [source for source in results if source]
        if not sources:
            raise AgentError("No source could be summarised")
        warnings = list(state["warnings"])
        if lost := len(results) - len(sources):
            warnings.append(
                f"{lost} of {len(results)} sources could not be summarised "
                "and are left out."
            )
        return {"validated_sources": sources, "warnings": warnings}

    async def synthesise(self, state: ResearchState) -> dict:
        prompt = build_synthesis_prompt(
            competitor_name=state["competitor_name"],
            sources=numbered_summaries(cited_sources(state)),
            feedback=state["evaluator_feedback"],
            product_name=_product_name(state),
        )
        analysis = await self.clients.llm.call_synthesis(prompt.system, prompt.user)
        return {"synthesis_output": analysis}

    async def format_report(self, state: ResearchState) -> dict:
        return {"report_content": await self._write_report(state)}

    async def _write_report(self, state: ResearchState, correction: str = "") -> str:
        sources = cited_sources(state)
        prompt = build_report_prompt(
            competitor_name=state["competitor_name"],
            analysis=state["synthesis_output"],
            sources=numbered_summaries(sources),
            min_words=settings.MIN_REPORT_WORDS,
            feedback=state["evaluator_feedback"],
            correction=correction,
            product_name=_product_name(state),
        )
        report = await self.clients.llm.call_formatter(prompt.system, prompt.user)
        body, removed = remove_unsupported_citations(
            SOURCES_SECTION.sub("", report), [s["url"] for s in sources]
        )
        if removed:
            log.warning("research.report.citations_removed", count=removed)
        return add_sources_section(body, sources)

    async def check_factuality(self, state: ResearchState) -> dict:
        """
        An unsupported claim gets one correction. The hint is used here and
        never put in the state (R-PIP-11).
        """
        report = state["report_content"]
        try:
            result = await self._verify(report, state)
        except AgentError:
            return {"factuality_verdict": "unchecked"}

        if result.verdict != "clean" and result.correction_hint:
            try:
                report = await self._write_report(state, result.correction_hint)
                result = await self._verify(report, state)
            except AgentError:
                log.warning("research.report.correction_failed")
                # What was last verified still stands for what is kept.
                if report != state["report_content"]:
                    return {
                        "report_content": report,
                        "factuality_verdict": "unchecked",
                    }
        return {"report_content": report, "factuality_verdict": result.verdict}

    async def _verify(self, report: str, state: ResearchState) -> FactualityOutput:
        prompt = build_factuality_prompt(
            report=report,
            sources=numbered_summaries(cited_sources(state)),
            has_product=bool(own_sources(state)),
        )
        return await self.clients.llm.call_factuality_check(prompt.system, prompt.user)

    async def evaluate_report(self, state: ResearchState) -> dict:
        """
        Grades the formatted report (D4). A low score or a failed output check
        asks for another attempt while any are left (R-PIP-9).
        """
        failures, _ = run_all_output_guards(
            state["report_content"],
            len(state["validated_sources"]),
            *_own_numbers(state),
        )
        prompt = build_evaluation_prompt(report=state["report_content"])
        try:
            result = await self.clients.llm.call_evaluator(prompt.system, prompt.user)
        except AgentError:
            result = None

        score = result.overall if result else 0.0
        passed = not failures and (
            result is None or score >= settings.QUALITY_SCORE_THRESHOLD
        )
        needs_retry = not passed and state["eval_retry_count"] < (
            settings.MAX_EVAL_RETRIES
        )
        feedback = [result.feedback] if result else []
        return {
            "quality_score": score,
            "is_graded": result is not None,
            "output_failures": failures,
            "needs_retry": needs_retry,
            "evaluator_feedback": " ".join(feedback + failures),
            "eval_retry_count": 1 if needs_retry else 0,
        }

    async def finalise_report(self, state: ResearchState) -> dict:
        """Puts everything the reader should know at the top of the report."""
        _, source_warnings = run_all_output_guards(
            state["report_content"], len(state["validated_sources"])
        )
        warnings = [*state["warnings"], *source_warnings, *state["output_failures"]]
        if not own_sources(state) and not _product_unreadable(warnings):
            warnings.append(NO_PRODUCT_WARNING)
        if state["factuality_verdict"] == "unchecked":
            warnings.append(UNCHECKED_WARNING)
        elif state["factuality_verdict"] != "clean":
            warnings.append(UNSUPPORTED_WARNING)
        if not state["is_graded"]:
            warnings.append(UNGRADED_WARNING)
        elif state["quality_score"] < settings.QUALITY_SCORE_THRESHOLD:
            warnings.append(LOW_QUALITY_WARNING)

        report = state["report_content"]
        if warnings:
            shown = "\n>\n".join(f"> **Warning:** {warning}" for warning in warnings)
            report = f"{shown}\n\n{report}"
        return {"report_content": report, "warnings": warnings}
