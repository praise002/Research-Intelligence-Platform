"""
ResearchState — the shared baton passed between every LangGraph node.

Each node reads what previous nodes wrote, adds its own output,
and passes the updated state forward. Think of it as a running
notebook for one research job — every node adds a page.

Field ownership by node:
    [caller / Celery task]  → trigger_source (set BEFORE graph starts)
    router_node             → request_type (classified FROM trigger_source)
    query_generator         → queries
    data_fetcher            → raw_sources
    source_validator        → validated_sources, is_sufficient, loop_count, validation_feedback
    synthesiser             → synthesis_output
    report_formatter        → report_content
    evaluator               → quality_score, evaluator_feedback, eval_retry_count
 
TWO INDEPENDENT LOOPS — do not confuse:
    Loop 1 (data collection): source_validator ↔ query_generator
        tracked by loop_count, capped at settings.MAX_RESEARCH_LOOPS (3)
    Loop 2 (report quality): evaluator ↔ synthesiser ↔ report_formatter
        tracked by eval_retry_count, capped at settings.MAX_EVAL_RETRIES (2)
"""
import operator

import uuid
from typing import TypedDict, Annotated

from src.research.models import JobType


class Queries(TypedDict):
    """
    Structured output from call_query_generator().
    Three channels because each needs a different search tool:
      web    → Tavily /search + /extract
      news   → Tavily /search with topic="news"
      social → Apify (X, Reddit, LinkedIn)
    """
    web: list[str]      # 2 queries — general web search
    news: list[str]     # 1 query  — news and press coverage
    social: list[str]   # 2 queries — social media sentiment


class Source(TypedDict):
    """
    A single piece of scraped content from one URL.
    Populated by data_fetcher, cleaned by input guardrails,
    scored and deduplicated by source_validator.
    """
    url: str
    source_type: str        # "website" | "news" | "social"
    content: str            # raw markdown from Tavily / Apify
    credibility_score: float  # 0.0–1.0, set by source_validator
    summary: str            # set by synthesizer node, empty until then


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
    # It is the router_node's INPUT 
    trigger_source: str
    
    # Job identity — set once at pipeline entry, never changed
    competitor_id: uuid.UUID        # which competitor is being researched
    competitor_name: str            # used in prompts and cache keys
    competitor_url: str             # main URL for discovery
    user_id: uuid.UUID              # who triggered this job
    job_id: uuid.UUID               # = correlation_id — same UUID in LangSmith, logs, Sentry
    correlation_id: str             # str(job_id) — pre-stringified for logging convenience
    
    request_type: JobType           # WF1 (scheduled) | WF2 (on_demand) | WF3 (alert_scan)

    # Query generation — populated by query_generator node
    queries: Queries                # web, news, social query lists
    
    # Data collection — populated by data_fetcher node
    raw_sources: list[Source]       # everything fetched, before validation
    
    # Validation — populated by source_validator node
    validated_sources: list[Source]  # credible, deduplicated sources only
    is_sufficient: bool              # True if >= 5 validated sources exist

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
 
    # Per-source summaries, produced by summarizer before the merge step.
    # Each dict: {"url": str, "summary": str}
    source_summaries: list[dict]
 
    # ── Set by report_formatter 
    # Final structured report with SWOT headers, Trends, Sources list.
    # This is what evaluator grades and what gets delivered to the user.
    report_content: str
 
    # ── Set by evaluator 
    quality_score: float        # average of 4 dimensions, 1.0–5.0
 
    # One sentence on the biggest weakness — injected into synthesise prompt
    # as <previous_feedback> block on retry. Empty on first attempt.
    evaluator_feedback: str
 
    # Loop 2 counter — REPORT QUALITY loop only.
    # evaluator returns {"eval_retry_count": 1} which ADDS to this total.
    # When eval_retry_count >= MAX_EVAL_RETRIES, proceed to delivery
    # regardless of quality_score.
    eval_retry_count: Annotated[int, operator.add]
 
    # ── Set by output_guards (called from report_formatter) 
    # Non-empty if source_count < MIN_SOURCE_COUNT — prepended to delivered report.
    # Does NOT block delivery — report is sent with this warning, not instead of it.
    warnings: list[str]