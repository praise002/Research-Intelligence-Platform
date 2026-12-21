"""
ResearchState — the shared baton passed between every LangGraph node.

Each node reads what previous nodes wrote, adds its own output,
and passes the updated state forward. Think of it as a running
notebook for one research job — every node adds a page.

Field ownership by node:
    new_state               → trigger_source, request_type (mapped from it in code)
    generate_queries        → queries
    collect_sources         → raw_sources
    validate_sources        → validated_sources, is_sufficient, loop_count
    summarise_sources       → validated_sources (adds each summary)
    synthesise              → synthesis_output
    format_report           → report_content
    check_factuality        → factuality_verdict, report_content (if corrected)
    evaluate_report         → quality_score, evaluator_feedback, needs_retry
    finalise_report         → report_content (adds the warnings), warnings

TWO INDEPENDENT LOOPS — do not confuse:
    Loop 1 (data collection): source_validator ↔ query_generator
        tracked by loop_count, capped at settings.MAX_RESEARCH_LOOPS (3)
    Loop 2 (report quality): evaluator ↔ synthesiser ↔ report_formatter
        tracked by eval_retry_count, capped at settings.MAX_EVAL_RETRIES (2)
"""

import operator
import uuid
from typing import Annotated, NotRequired, TypedDict

from src.research.enums import JobType, TriggerSource

JOB_TYPES = {
    TriggerSource.api: JobType.on_demand,
    TriggerSource.schedule: JobType.scheduled,
    TriggerSource.alert: JobType.alert_scan,
}


class Queries(TypedDict):
    """
    Structured output from call_query_generator().
    Three channels because each needs a different search tool:
      web    → web search, then page extraction
      news   → news search
      social → review sites, Reddit, Hacker News, Bluesky
    """

    web: list[str]  # 2 queries — general web search
    news: list[str]  # 1 query  — news and press coverage
    social: list[str]  # 2 queries — social media sentiment


class Source(TypedDict):
    """
    A single piece of scraped content from one URL.
    Populated by collect_sources, then cleaned by the input guards in
    validate_sources.
    """

    url: str
    source_type: str  # "website" | "news" | "social" | "review"
    content: str  # text extracted from the page
    credibility_score: float  # 0.0–1.0, set by source_validator
    summary: str  # set by summarise_sources, empty until then
    # A short post from a source already limited to English; guarded accordingly
    is_post: NotRequired[bool]
    # One of the user's own product's sources, not the competitor's (spec 015)
    own: NotRequired[bool]


class ProductContext(TypedDict):
    """The user's product the competitor is tracked against (spec 015)."""

    id: uuid.UUID
    name: str
    website: str | None
    description: str | None


class Change(TypedDict):
    """One important change an alert scan found."""

    signal_type: str  # a SignalType
    summary: str
    source_url: str


class ResearchState(TypedDict):
    """
    Full state passed between all nodes in the LangGraph graph.
    Every field starts as None or empty — nodes populate them
    as the pipeline progresses.

    LangGraph requires TypedDict because it needs to merge partial state updates from each node.
    Each node returns only the fields it changed — LangGraph merges
    those into the running state automatically.
    CRITICAL: two separate loop counters exist. Never check loop_count
    when you mean eval_retry_count or vice versa — they track entirely
    different loops at entirely different stages of the pipeline.
    """

    # ── Set by the CALLER before the graph starts ───
    # How the job was started; request_type is mapped from it in code
    trigger_source: TriggerSource

    # Job identity — set once at pipeline entry, never changed
    competitor_id: uuid.UUID  # which competitor is being researched
    competitor_name: str  # used in prompts and cache keys
    competitor_url: str  # main URL for discovery
    saved_pages: list[str]  # the competitor's own pages, most useful first
    # The product it is tracked against. Its pages are read in the first round
    # and kept apart from the competitor's sources: they are never validated,
    # counted or cited as the competitor's (R-PRD-13).
    product: NotRequired[ProductContext]
    product_sources: NotRequired[list[Source]]
    user_id: uuid.UUID  # who triggered this job
    job_id: uuid.UUID  # = correlation_id — same UUID in LangSmith, logs, Sentry
    correlation_id: str  # str(job_id) — pre-stringified for logging convenience

    request_type: JobType  # scheduled | on_demand | alert_scan

    # Query generation — populated by query_generator node
    queries: Queries  # web, news, social query lists

    # Data collection — populated by data_fetcher node
    raw_sources: list[Source]  # this round's, already through the input guards
    seen_urls: list[str]  # every address tried, so no round repeats one

    # Validation — populated by source_validator node
    validated_sources: list[Source]  # credible, deduplicated sources only
    is_sufficient: bool  # True if >= 5 validated sources exist

    # Loop 1 counter — DATA COLLECTION loop only.
    # source_validator returns {"loop_count": 1} which ADDS to this total
    # (via operator.add reducer) rather than overwriting it.
    # When loop_count >= MAX_RESEARCH_LOOPS, proceed to synthesiser
    # regardless of is_sufficient.
    loop_count: Annotated[int, operator.add]

    # Retry context for query_generator on next loop iteration.
    # Built by source_validator from: previous queries tried + validated count.
    # Example: "Previous queries: [...]. Sources that passed validation: 1."
    # Empty string on first attempt — non-empty means this is a retry pass.
    validation_feedback: str

    # ── Set by synthesiser
    # RAW analysis only — no markdown headers, no SWOT structure.
    # Just the evidenced findings. report_formatter turns this into the
    # final structured report in the NEXT step.
    synthesis_output: str

    # ── Set by report_formatter
    # Final structured report with SWOT headers, Trends, Sources list.
    # This is what evaluator grades and what gets delivered to the user.
    report_content: str

    # ── Set by check_factuality
    # "clean" | "contradicts_source" | "fabricated", empty until checked
    factuality_verdict: str  # also "unchecked" when the check itself failed

    # ── Set by evaluator
    quality_score: float  # average of 4 dimensions, 1.0–5.0

    # One sentence on the biggest weakness — injected into synthesise prompt
    # as <previous_feedback> block on retry. Empty on first attempt.
    evaluator_feedback: str

    # Loop 2 counter — REPORT QUALITY loop only.
    # evaluator returns {"eval_retry_count": 1} which ADDS to this total.
    # When eval_retry_count >= MAX_EVAL_RETRIES, proceed to delivery
    # regardless of quality_score.
    eval_retry_count: Annotated[int, operator.add]

    is_graded: bool  # False when no model could grade the report
    needs_retry: bool  # True sends the report back to synthesis
    output_failures: list[str]  # rule-based checks the latest report failed

    # ── Alert scans only
    last_report: NotRequired[str]
    known_alerts: NotRequired[list[str]]  # already sent, newest first
    seen_sources: NotRequired[dict[str, str]]  # address key to fingerprint
    new_fingerprints: NotRequired[dict[str, str]]  # saved when the scan is
    changes: NotRequired[list[Change]]

    # ── Shown at the top of the final report
    # Non-empty if source_count < MIN_SOURCE_COUNT — prepended to delivered report.
    # Does NOT block delivery — report is sent with this warning, not instead of it.
    warnings: list[str]


def new_state(
    *,
    competitor_id: uuid.UUID,
    competitor_name: str,
    competitor_url: str,
    user_id: uuid.UUID,
    job_id: uuid.UUID,
    trigger_source: TriggerSource,
    saved_pages: list[str] | None = None,
    product: ProductContext | None = None,
) -> ResearchState:
    """The state a run starts from."""
    state = ResearchState(
        trigger_source=trigger_source,
        request_type=JOB_TYPES[trigger_source],
        competitor_id=competitor_id,
        competitor_name=competitor_name,
        competitor_url=competitor_url,
        saved_pages=saved_pages or [],
        user_id=user_id,
        job_id=job_id,
        correlation_id=str(job_id),
        queries=Queries(web=[], news=[], social=[]),
        raw_sources=[],
        seen_urls=[],
        validated_sources=[],
        is_sufficient=False,
        loop_count=0,
        validation_feedback="",
        synthesis_output="",
        report_content="",
        factuality_verdict="",
        quality_score=0.0,
        evaluator_feedback="",
        eval_retry_count=0,
        is_graded=False,
        needs_retry=False,
        output_failures=[],
        warnings=[],
    )
    if product is not None:
        state["product"] = product
    return state
