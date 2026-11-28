# Research pipeline

**Last updated:** 2026-11-28
**Specs:** [003 Research pipeline](../specs/003-research-pipeline.md) (built) ·
[004 Research jobs](../specs/004-research-jobs.md) (not built)

This document explains how ARCIP researches a competitor and checks what it writes. The spec is the
contract; this is the explanation.

## Contents

1. [A story](#a-story)
2. [What it covers and leaves out](#what-it-covers-and-leaves-out)
3. [How it works](#how-it-works)
4. [Data model](#data-model)
5. [Service layer](#service-layer)
6. [API reference and commands](#api-reference-and-commands)
7. [Security](#security)
8. [Third-party services](#third-party-services)
9. [Edge cases](#edge-cases)
10. [Known gaps](#known-gaps)
11. [Status](#status)

## A story

Ada runs marketing at a small software company. A rival, call it Brightdesk, has been turning up in
lost deals. Ada has added Brightdesk in ARCIP, which saved its most useful web pages. Ada cannot
start research from the app yet, so they ask Tunde, a developer on the team, who runs one command.

For a few minutes ARCIP works on its own:

- It reads Brightdesk's own pricing and product pages.
- It writes search queries, then searches the web, the news, review sites and Reddit, and looks at
  Hacker News and Bluesky.
- It throws away pages about other things that happen to be called Brightdesk, and repeats of the
  same article.
- It summarises what is left, analyses it, and writes a report: a short summary, strengths,
  weaknesses, opportunities and threats, trends, and a numbered list of sources.
- It checks the report against its sources and grades it. A weak report is rewritten.

Tunde sends Ada the report. At the top is a warning: some claims may not be supported by the
sources. Ada follows the citation numbers to the pages behind the two claims they care most about
before repeating them to the sales team. That is how the report is meant to be used: a fast first
draft with its evidence attached, not a verdict.

## What it covers and leaves out

| Covered | Not yet |
|---|---|
| Research for one saved competitor, run by a developer | Starting research from the app (spec 004) |
| Sources from the competitor's pages, web search, news, reviews, Reddit, Hacker News, Bluesky | X, LinkedIn and other social networks (not planned) |
| Checks on sources and on the report | Saving reports in the database, reading and rating them (spec 005) |
| Cost of model calls for each run | Emailing reports (spec 005) |
| LangSmith traces, when switched on | Schedules and alerts (spec 006), evaluation datasets (spec 007) |

## How it works

The pipeline is a LangGraph graph, defined in [graph.py](../../src/agent/graph.py). Each step is in
[nodes.py](../../src/agent/nodes.py).

```
generate queries -> collect sources -> validate sources
       ^                                     |
       +------- too few sources -------------+
                                             v
       summarise -> synthesise -> format -> check facts -> grade
                        ^                                     |
                        +------------ weak report ------------+
                                                              v
                                                          finalise
```

### 1. Queries

A small model writes search queries for web, news and social channels. Two more searches are written
in code and always run: one over G2, Capterra and Trustpilot, one over Reddit.

### 2. Collection

- Up to `SAVED_PAGE_LIMIT` (5) of the competitor's saved pages come first, ranked by
  [pipes.py](../../src/competitors/pipes.py).
- Search results are fetched and turned into text. If a page cannot be read directly, a backup
  service (Firecrawl) is tried.
- A review or community page that refuses readers is represented by its search excerpt, and labelled
  as one.
- Every fetched text passes the [input guards](#security) before it goes any further.

### 3. Validation

| Check | How |
|---|---|
| Credibility | Fixed rules on the address ([scoring.py](../../src/agent/scoring.py)): the competitor's own site 1.0, established press and review sites 0.9, others 0.6, video and document-sharing sites 0.2. Below `CREDIBILITY_SCORE_THRESHOLD` (0.5) is dropped |
| Relevance | One small-model call lists sources about something else. Saved pages are not questioned |
| Repeats | Each source becomes a vector; one at least `SOURCE_DEDUP_THRESHOLD` (0.92) similar to a kept source is dropped |

At most `TARGET_SOURCE_COUNT` (15) are kept. With fewer than `MIN_SOURCE_COUNT` (5), the pipeline
writes new queries and searches again, for at most `MAX_RESEARCH_LOOPS` (3) rounds. If every round
finds nothing usable, the run fails and no report is written.

### 4. Writing

Each source is summarised. A larger model analyses the summaries, then formats the analysis into the
report. Code, not the model, writes the list of sources, and removes citation numbers that have no
source and web addresses that were never collected.

### 5. Checking

- **Facts:** a second call compares the report with the summaries. If a claim is unsupported, the
  report gets one correction. The correction note is used once and not stored.
- **Rules:** the report needs at least `MIN_REPORT_WORDS` (500) words, citations, and its sections.
- **Grade:** another model scores coverage, accuracy, actionability and structure from 1 to 5. The
  average must reach `QUALITY_SCORE_THRESHOLD` (4.0). `openevals` runs this rubric.

A low grade or a failed rule sends the report back to be rewritten with the feedback, at most
`MAX_EVAL_RETRIES` (2) times.

### 6. Warnings

The report is always returned once it is written. Anything the reader should know goes at the top:
failed searches or unreadable pages, too few sources, failed rules, unsupported claims, a check that
could not run, or a report below the quality bar. The score itself is never shown in the report.

### Caches

| What | Where | Kept for |
|---|---|---|
| The same search again | Redis | 24 hours for date-limited searches (`NEWS_CACHE_TTL`), 7 days otherwise (`WEBSITE_CACHE_TTL`) |
| A page's text | Redis | 7 days for websites, 24 hours for other types |
| A similar search about the same competitor (at least `SEMANTIC_CACHE_THRESHOLD`, 0.90) | Postgres with pgvector | 24 hours (`SEMANTIC_CACHE_TTL`), first round only |

## Data model

Defined in [models.py](../../src/research/models.py).

| Store | Holds |
|---|---|
| `SourceEmbedding` table | One vector per kept source, grouped by run. Rows older than a day are removed by later runs |
| `QueryCacheEntry` table | A query, its vector and its results, grouped by competitor |
| Redis `search:*`, `page:*` | Cached searches and pages |
| Redis `firecrawl:credits_used` | Backup-service credits spent so far |

The run's working data lives in memory ([state.py](../../src/agent/state.py)). A `Job` table exists
but research does not write to it yet.

## Service layer

| Part | Role |
|---|---|
| [ResearchService](../../src/research/service.py) | Loads a saved competitor, runs the graph, totals model usage |
| [clients.py](../../src/agent/clients.py) | The interfaces the graph depends on, so it can run offline with [fakes.py](../../src/agent/fakes.py) |
| [research/clients.py](../../src/research/clients.py) | Wires up the real services |
| [caching.py](../../src/research/caching.py), [dedup.py](../../src/research/dedup.py) | Caches and the repeat check |
| [repository.py](../../src/research/repository.py) | Database access for the two vector tables |
| [prompts/](../../src/agent/prompts/) | One function per prompt |
| [llm_client.py](../../src/providers/llm_client.py) | Model calls: retries, fallback model, output validation, cost |

## API reference and commands

There are **no HTTP routes** for research yet. These commands are run by a developer:

| Command | Does | Spends credits |
|---|---|---|
| `docker compose exec api python -m scripts.research <competitor-id>` | Full research on a saved competitor; saves the report under `rough/reports/` | Yes |
| `docker compose exec api python -m scripts.collect_sources "<name>" <url>` | Only the collection and validation steps | Yes |
| `venv/bin/python -m scripts.demo_research` | The whole graph on made-up data; add `--low-score` to watch retries | No |
| `venv/bin/python -m scripts.check_llm` | One short call to each model role | Yes |

[research.py](../../scripts/research.py) and
[collect_sources.py](../../scripts/collect_sources.py) accept `--firecrawl-limit` (default 5).

## Security

- **Fetching:** only public addresses are contacted, checked again on every redirect
  ([safe_http.py](../../src/providers/safe_http.py)). `robots.txt` is respected
  ([robots.py](../../src/providers/robots.py)): a site that refuses or cannot be reached for it is
  not read. Page size and time are limited.
- **Untrusted text** ([input_guards.py](../../src/agent/input_guards.py)): lines that look like
  instructions to a model are removed; email addresses, phone numbers and user handles are redacted;
  non-English pages and very short text are dropped; long text is cut. This is pattern matching and
  will not catch every attempt.
- **Prompts:** instructions and fetched text are kept apart, and fetched text cannot close the tag
  that holds it.
- **Traces:** when tracing is on, LangSmith receives the run's working data, including guarded page
  text, prompts, reports and internal IDs. It is off unless `LANGCHAIN_TRACING_V2` is true and
  `LANGCHAIN_API_KEY` is set ([tracing.py](../../src/tracing.py)).

## Third-party services

| Service | Used for | Setting |
|---|---|---|
| OpenAI | Writing, grading, embeddings | `OPENAI_API_KEY` |
| Google Gemini | Optional alternative for any model role; no role uses it by default | `GEMINI_API_KEY` (still required at startup) |
| Serper | Web search | `SERPER_API_KEY` |
| Firecrawl | Backup page reading; one-time credits, stopped at `FIRECRAWL_CREDIT_LIMIT` | `FIRECRAWL_API_KEY` |
| Hacker News, Bluesky | Community posts, no key | none |
| LangSmith | Traces | `LANGCHAIN_API_KEY`, `LANGCHAIN_PROJECT` |

Default models ([config.py](../../src/config.py)):

| Role | Setting | Default |
|---|---|---|
| Queries, summaries, relevance, fact check | `QUERY_GENERATOR_MODEL` | `gpt-5.4-nano` |
| Analysis and formatting | `SYNTHESIS_MODEL` | `gpt-5.4-mini` |
| Grading | `EVALUATOR_MODEL` | `gpt-6.1-terra` |
| Backup when a model is unavailable | `FALLBACK_MODEL` | `gpt-4o-mini` |
| Embeddings | `EMBEDDING_MODEL` | `text-embedding-3-small` |

Prices used for cost totals are in `LLM_PRICES` and must be kept current by hand.

## Edge cases

| Situation | What happens |
|---|---|
| A search, page or community source fails | The run continues and the report carries a warning |
| The relevance or repeat check fails | All sources are kept and the report says the check did not happen |
| The model gives empty or malformed output | It is asked again (`LLM_OUTPUT_ATTEMPTS`) |
| A model is temporarily unavailable | Retried, then the backup model |
| The grader or fact checker is unavailable | The report is returned with a warning that it was not checked |
| The writing model and its backup both fail | The run fails |
| No usable sources after all rounds | The run fails |

## Known gaps

- **Ordinary-word names.** A competitor whose name is also a common word attracts unrelated pages.
  The relevance check removes many, but it is a small model and can be wrong. In one real run a
  network fault stopped the check and several unrelated companies reached the report, with a warning.
- **Fact warnings.** Both full real runs ended with the "may not be supported" warning after their
  one correction. Whether the checker is too strict or the writing overreaches has not been studied.
- **Quality scores are untested.** The 4.0 bar has not been compared with human judgement.
- **Run time.** The second full run took about four and a half minutes, with a few failed
  connections along the way. Spec 004 must split the work, as one hosted step is limited to
  300 seconds.
- **Cost.** Model cost is totalled per run but not stored. Search and backup credits are not in it.
- **Lost results.** Some search results are redirect links that cannot be read or cited.
- **Cache savings are small,** because the model writes different queries each time.
- **English only.**

## Status

Spec 003 is built. It is tested offline with fake services, and has been run for real from end to
end: the second full run kept 9 sources, made 29 model calls costing about 7 US cents, and was traced
in LangSmith. Research cannot yet be started, saved or read through the API.
