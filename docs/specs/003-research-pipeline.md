# Spec 003: Research pipeline

**Status:** Approved 2026-11-28
**Depends on:** spec 002

## Goal

Given a competitor, produce an evidence-backed report: collect, check, summarise, analyse, format and grade.

## Out of scope

HTTP endpoints, background jobs, saving and emailing reports (specs 004 and 005); alert scans (spec 006).

## Requirements

| ID | Requirement |
|---|---|
| R-PIP-1 | A LangGraph graph runs: queries, collection, validation, summaries, synthesis, formatting, factuality check, evaluation |
| R-PIP-2 | Every external service sits behind an injected client with a fake, so the graph runs offline |
| R-PIP-3 | Search uses Serper; pages are extracted with `trafilatura`, then Firecrawl when that fails; robots.txt is respected |
| R-PIP-4 | Social and opinion data come from review sites and Reddit through search, Hacker News and Bluesky; a failed source never fails the run |
| R-PIP-5 | Input guards run on all fetched text before any model sees it; fetched URLs pass the safe HTTP check |
| R-PIP-6 | Sources are scored for credibility and deduplicated with pgvector; search and page results are cached |
| R-PIP-7 | Too few sources triggers a new query round, at most `MAX_RESEARCH_LOOPS` |
| R-PIP-8 | Prompts are `build_<use_case>_prompt()` functions; model output is validated with Pydantic and retried when malformed |
| R-PIP-9 | The evaluator grades the formatted report; a low score returns to synthesis with feedback to synthesis and formatting, at most `MAX_EVAL_RETRIES` |
| R-PIP-10 | Tokens and cost are recorded for every model call; traces go to LangSmith |
| R-PIP-11 | Output checks and the factuality check add visible warnings; a correction hint is used once and never stored |
| R-PIP-12 | Competitor page discovery keeps the most useful pages, chosen by simple rules without a model |
| R-PIP-13 | Sources that are not about the competitor are dropped, judged by the cheap model in one call per round; if the check fails the sources are kept with a warning |
| R-PIP-14 | The competitor's saved pages (at most `SAVED_PAGE_LIMIT`, most useful first) are collected before search results, under the same fetch rules and guards |

## Acceptance criteria

| ID | Criterion |
|---|---|
| AC-PIP-1 | With fakes, one run returns a report with summary, SWOT, trends and numbered sources |
| AC-PIP-2 | A failing search, extractor or social source still yields a report, with a warning |
| AC-PIP-3 | Injected instructions and personal data in a fetched page never reach a model prompt |
| AC-PIP-4 | Two near-identical sources count once; a repeated query within the cache time makes no external call |
| AC-PIP-5 | Both loops stop at their limits, and the report is still returned |
| AC-PIP-6 | Every citation in the report points to a collected source |
| AC-PIP-7 | One real run for one competitor completes, with its cost shown (asks first: spends credits) |
| AC-PIP-8 | From a long sitemap, pricing and product pages are kept even when listed late; careers, contact, login and legal pages are not saved |
| AC-PIP-9 | A source the relevance check names does not reach the report |
| AC-PIP-10 | A competitor's saved pages appear among the sources even when search finds nothing about it |

## Design notes and open questions

- The configured GPT-5 models reportedly reject `max_tokens` and `temperature`; fix and confirm with one real call first (verification finding).
- Embeddings for pgvector: OpenAI `text-embedding-3-small` (D16).
- Compose needs a pgvector Postgres image and a migration enabling the extension.
- Firecrawl credits are treated as one-time: record usage and stop at a configured limit.
- Remove the YAML prompts when their functions replace them. Add only the packages used.

## Tasks

Slices 003.x in [the checklist](../checklist.md), which tracks progress.
