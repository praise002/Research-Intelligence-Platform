# Research pipeline: sources, report and quality checks

| | |
|---|---|
| **Status** | **Built, retrospective plan written 2026-11-29 for review.** Run for real a few times; report quality not measured ([10](10-evaluation.md)) |
| **Source** | Spec [003](../specs/003-research-pipeline.md); `DESIGN_SPEC.md` flow, caching, guardrails |
| **Story** | [features/03-research.md](../features/03-research.md) |
| **Goal** | Given a competitor, produce an evidence-backed report: collect, check, summarise, analyse, format and grade |
| **Depends on** | [02-competitors](02-competitors.md) |
| **Not in this step** | Running it in the background ([04](04-research-jobs.md)), saving and email ([05](05-reports.md)), alert scans ([07](07-alerts.md)) |

## How it works

| Stage | What happens | Where |
|---|---|---|
| Queries | The cheap model writes web, news and social queries; code adds a review-site and a Reddit search | `agent/nodes.py` |
| Collect | Saved pages first, then Serper results, Hacker News and Bluesky. Pages: robots.txt, safe HTTP, `trafilatura`, then Firecrawl | `providers/` |
| Input guards | Injection lines dropped, emails, phones and handles redacted, English only, size limits. Before any model or trace | `agent/input_guards.py` |
| Validate | Rule-based credibility (0.5 minimum), one relevance call, pgvector duplicates (0.92) | `agent/scoring.py`, `research/dedup.py` |
| Search loop | Under 5 sources: new queries, 3 rounds at most. No sources at all: the run fails | `agent/graph.py` |
| Write | One summary per source, analysis, then the report; code removes citations to uncollected sources and writes the Sources list | `agent/citations.py` |
| Check | Claims checked against the summaries; one correction | `check_factuality` |
| Grade | Rule checks plus a four-part rubric; under 4.0 rewrites, 2 retries at most; warnings head the report | `evaluate_report` |

**Reliability of model calls:** retries on transient errors, then a backup model; unusable output asked for twice; tokens and cost logged per call; LangSmith traces when enabled.

**Caching:** exact repeats in Redis (website 7 days, dated searches and news 24 hours); a similar query about the same competitor in pgvector (0.90, 24 hours, first round only). A broken cache is skipped.

## Decisions (made)

D3 to D7, D12, D15 to D27. Details in [REFACTOR_TODO](../REFACTOR_TODO.md). Current models: synthesis `gpt-5.4-mini`, evaluator `gpt-6.1-terra`, cheap `gpt-5.4-nano`, backup `gpt-4o-mini`.

## Data model

| Table | Purpose |
|---|---|
| `sourceembedding` | Sources a run has kept, for duplicates; removed after a day |
| `querycacheentry` | Search results reusable by a similar query |
| Redis | `search:*`, `page:*`, `firecrawl:credits_used` |

No endpoints of its own.

## Edge cases

| Case | Behaviour |
|---|---|
| A search, page or community source fails | A warning in the report |
| A page refuses readers | Search excerpt for opinion sites; nothing fetched against robots.txt |
| Relevance or duplicate check unavailable | Sources kept, with a warning |
| No model can grade | Report delivered with "quality could not be assessed" |

## Tasks

| # | Task | Slice | Built |
|---|---|---|---|
| T1 | Model client, cost logging | 003.1 | Yes |
| T2 | Graph on fake clients | 003.2 | Yes |
| T3 | Search and page reading | 003.4 | Yes; Firecrawl never called for real in 003 |
| T4 | Review and community sources | 003.5 | Yes |
| T5 | Scoring, relevance, duplicates, caches, search loop | 003.6 | Yes |
| T6 | Factuality, grading, retry, output checks | 003.7 | Yes |
| T7 | Real run from a command | 003.8 | Yes (about 7 US cents a run) |

Tests: `tests/unit/agent/`, `tests/unit/providers/`, `tests/integration/research/test_caching.py`, `test_dedup.py`.

## Review findings

| ID | Severity | Finding | Evidence |
|---|---|---|---|
| F-03 | Medium | **Reports can be built from week-old pages.** Website pages are cached for 7 days, so a daily report can show an old price that an alert already reported as changed. The related repeat alert (the report storing the old page as "seen") has a fix in the working tree; the stale report text remains | read (`research/caching.py`) |
| F-06 | Medium | **"Trends" has no memory.** The design promises patterns over time ("cutting prices every quarter"), but synthesis sees only this run's sources, never earlier reports | read |
| F-15 | Low | The backup model is also OpenAI, so an OpenAI outage stops both; the design asked for another provider | read, `config.py` |
| F-16 | Low | Personal names are not redacted (the design lists names); emails, phones and handles are | read |
| — | Known | The unsupported-claims warning ended both real runs; the 4.0 bar is uncalibrated; unrelated companies slip in | E-1 to E-13 in [spec 007](../specs/007-operate.md) |

## Proposed fixes (need approval)

| # | Fix | Size |
|---|---|---|
| P1 | Scheduled runs skip the website cache, or cache saved pages for 24 hours | small |
| P2 | Give synthesis the previous report, marked as history, and require dated claims for trends | medium; evaluate first |
| P3 | Backup model on Gemini | small |

## Open questions for the owner

- F-03: which matters more, search cost or freshness?
- F-06: build trends over time, or remove the promise?

## Change log

| Date | What changed |
|---|---|
| 2026-11-29 | Written from spec 003 and a read of the agent, provider and research code |
