# Research pipeline

**Last updated:** 2026-11-29
**Specs:** [003 Research pipeline](../specs/003-research-pipeline.md) (built) ·
[004 Research jobs](../specs/004-research-jobs.md) (built)

This document explains how research is requested, how it runs in the background, and how ARCIP
researches a competitor and checks what it writes. The specs are the contract; this is the
explanation.

## Contents

1. [A story](#a-story)
2. [What it covers and leaves out](#what-it-covers-and-leaves-out)
3. [How it works](#how-it-works)
4. [Background jobs](#background-jobs)
5. [Data model](#data-model)
6. [Service layer](#service-layer)
7. [API reference and commands](#api-reference-and-commands)
8. [Security](#security)
9. [Third-party services](#third-party-services)
10. [Edge cases](#edge-cases)
11. [Known gaps](#known-gaps)
12. [Status](#status)

## A story

Ada runs marketing at a small software company. A rival, call it Brightdesk, has been turning up in
lost deals. Ada adds Brightdesk in ARCIP, which answers at once and finds its most useful web pages
a moment later. Ada then requests research. ARCIP replies straight away with a job number, and the
job shows as pending, then running.

For a few minutes ARCIP works on its own:

- It reads Brightdesk's own pricing and product pages.
- It writes search queries, then searches the web, the news, review sites and Reddit, and looks at
  Hacker News and Bluesky.
- It throws away pages about other things that happen to be called Brightdesk, and repeats of the
  same article.
- It summarises what is left, analyses it, and writes a report: a short summary, strengths,
  weaknesses, opportunities and threats, trends, and a numbered list of sources.
- It checks the report against its sources and grades it. A weak report is rewritten.

Halfway through, a model service stops answering. The job waits a minute and carries on from the
last finished step, without searching again. Soon it shows as completed.

The finished report is saved and emailed to Ada, and Ada can open it in ARCIP
(see [04 Reports](04-reports.md)). At the top is a warning: some claims may not be supported by the
sources. Ada follows the citation numbers to the pages behind the two claims they care most about
before repeating them to the sales team. That is how the report is meant to be used: a fast first
draft with its evidence attached, not a verdict.

## What it covers and leaves out

| Covered | Not yet |
|---|---|
| Requesting research through the API and reading its status | Reading, searching and rating reports: see [04 Reports](04-reports.md) |
| Sources from the competitor's pages, web search, news, reviews, Reddit, Hacker News, Bluesky | X, LinkedIn and other social networks (not planned) |
| Checks on sources and on the report | Emailing reports: see [04 Reports](04-reports.md) |
| Running in the background, with retries, and saving the report | Cancelling a job (not planned yet) |
| Model cost, stored per job; LangSmith traces, when switched on | Schedules and alerts (see [05](05-schedules-alerts.md)), cost alerts and evaluations (see [06](06-operations.md)) |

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
- In the first round of a requested run (not an alert scan) up to `PRODUCT_PAGE_LIMIT` (3) pages of the
  competitor's product's own website are read the same way and kept apart, with the first
  `PRODUCT_PAGE_CHARS` (1500) characters of each as their summary. They are never judged, counted or
  cited as the competitor's. See [08 Products](08-products.md).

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
source and web addresses that were never collected. The product's description and pages are numbered
after the competitor's sources and marked "(your product)" in all three prompts; see
[08 Products](08-products.md#in-the-report).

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
failed searches or unreadable pages, a product website that could not be read, a product with nothing
described, too few sources, failed rules, unsupported claims, a check that
could not run, or a report below the quality bar. The score itself is never shown in the report.

### Caches

| What | Where | Kept for |
|---|---|---|
| The same search again | Redis | 24 hours for date-limited searches (`NEWS_CACHE_TTL`), 7 days otherwise (`WEBSITE_CACHE_TTL`) |
| A page's text | Redis | 7 days for websites, 24 hours for other types |
| A similar search about the same competitor (at least `SEMANTIC_CACHE_THRESHOLD`, 0.90) | Postgres with pgvector | 24 hours (`SEMANTIC_CACHE_TTL`), first round only |

## Background jobs

### Requesting a run

1. The competitor must belong to the user; otherwise the answer is "not found".
2. A user has 5 runs on the free plan and 30 on paid (`FREE_RUNS_PER_DAY`, `PAID_RUNS_PER_DAY`) in
   any day that starts with their first one. The
   count is kept in Redis and cannot be passed by requests sent together. If it cannot be checked,
   nothing is created.
3. The job and its starting point are saved, the first message is queued, and the job number is
   returned. If the queue cannot be reached, the job is marked failed and the request fails. The run
   is not counted.

A job is `pending`, then `running`, then `completed` or `failed`. A job started by a timer can also be
`cancelled`, if its [schedule is paused](05-schedules-alerts.md#pausing) while it waits its turn.

### Queues

| Where | Queue | Who runs the step |
|---|---|---|
| Development | Celery, with Redis as its broker | The `worker` service in [compose.yaml](../../compose.yaml) |
| Production | Upstash QStash | The app itself, through its [job endpoints](#job-endpoints) |

`JOB_QUEUE` selects one and follows `ENVIRONMENT` when empty. Production cannot use Celery.

### Steps

A hosted request may last 300 seconds, so the graph runs in parts
([steps.py](../../src/agent/steps.py)). Each message runs one part, saves the state and queues the
next.

| Step | Does | Times per job |
|---|---|---|
| gather | One round of queries, collection and validation | 1 to 3 |
| summarise | Summaries | 1 |
| write | Analysis and report | 1 to 3 |
| check | Fact check | 1 to 3 |
| evaluate | Grade; on the last round, add warnings | 1 to 3 |

That is 5 to 13 messages for a job, plus retries.

### Repeats and failures

- A message names the job and a step number. It runs only if that is the job's next step, so a
  second delivery changes nothing.
- While a step runs it holds a lease for `JOB_LEASE_SECONDS` (300); another delivery of the same
  step is asked to come back later.
- A step has `JOB_STEP_TIMEOUT_SECONDS` (270). A failed step keeps the last saved state and is
  delivered again after `JOB_RETRY_DELAY_SECONDS` (60).
- After `JOB_STEP_ATTEMPTS` (3) attempts the job is marked failed. A run that finds no usable source
  fails at once.
- If the next message cannot be queued, delivering the current one again queues it.
- A finished job saves exactly one report, in the same transaction that marks it completed.

## Data model

Defined in [research/models.py](../../src/research/models.py) and
[reports/models.py](../../src/reports/models.py).

| Store | Holds |
|---|---|
| `Job` table | One requested run: user, competitor, type, status, times and what it used. Removed 90 days after it ends |
| `JobCheckpoint` table | An unfinished job's next step, step number, saved state, attempts and lease. Removed when the job ends |
| `Report` table | The finished report, its source count and score, linked to its job; see [04 Reports](04-reports.md) |
| `SourceEmbedding` table | One vector per kept source, grouped by run. Rows older than a day are removed by later runs and the daily cleanup |
| `QueryCacheEntry` table | A query, its vector and its results, grouped by competitor |
| Redis `search:*`, `page:*` | Cached searches and pages |
| Redis `firecrawl:credits_used` | Backup-service credits spent so far |
| Redis `rate_limit:research:*` | Each user's runs today |

The working data of a run is described in [state.py](../../src/agent/state.py).

## Service layer

| Part | Role |
|---|---|
| [ResearchService](../../src/research/service.py) | Requests and reads jobs; runs one-off research for the command |
| [ResearchStepService](../../src/research/runner.py) | Runs one queued step and decides what happens to the job |
| [jobs/](../../src/jobs/) | Messages, the queue interface, the signed endpoints and the dispatcher |
| [qstash_client.py](../../src/providers/qstash_client.py), [celery_app.py](../../src/tasks/celery_app.py) | The two queues |
| [clients.py](../../src/agent/clients.py) | The interfaces the graph depends on, so it can run offline with [fakes.py](../../src/agent/fakes.py) |
| [research/clients.py](../../src/research/clients.py) | Wires up the real services |
| [caching.py](../../src/research/caching.py), [dedup.py](../../src/research/dedup.py) | Caches and the repeat check |
| [repository.py](../../src/research/repository.py) | Database access for jobs, checkpoints and vectors |
| [prompts/](../../src/agent/prompts/) | One function per prompt |
| [llm_client.py](../../src/providers/llm_client.py) | Model calls: retries, fallback model, output validation, cost |

## API reference and commands

### Routes for users

All need an access token (see [01-identity](01-identity.md)).

| Method and path | Body or query | Returns |
|---|---|---|
| `POST /api/v1/research/trigger` | `competitor_id` | 202 with `job_id` and `status` |
| `GET /api/v1/research/jobs` | `limit` (1 to 100, default 20), `offset` | The user's jobs, newest first, with `meta` |
| `GET /api/v1/research/jobs/{job_id}` | | `status`, `competitor_id`, `job_type` and times |

| `err_code` | Status | Meaning |
|---|---|---|
| `not_found` | 404 | No such competitor or job, or it belongs to someone else |
| `rate_limit_exceeded` | 429 | No runs left today |
| `service_error` | 500 | The queue or the limit check is unavailable |

### Job endpoints

Only QStash calls these.

| Method and path | Body |
|---|---|
| `POST /api/v1/jobs/research-step` | `job_id`, `sequence` |
| `POST /api/v1/jobs/discovery` | `competitor_id` |

200 means the message is dealt with. 401 (`invalid_signature`) means the call was not signed. 500
(`job_step_failed`) and 503 (`job_step_busy`, with `Retry-After`) ask for another delivery.

### Commands

These are run by a developer:

| Command | Does | Spends credits |
|---|---|---|
| `docker compose exec api python -m scripts.research <competitor-id>` | Full research on a saved competitor; saves the report under `rough/reports/` | Yes |
| `docker compose exec api python -m scripts.collect_sources "<name>" <url>` | Only the collection and validation steps | Yes |
| `venv/bin/python -m scripts.demo_research` | The whole graph on made-up data; add `--low-score` to watch retries | No |
| `venv/bin/python -m scripts.check_llm` | One short call to each model role | Yes |
| `docker compose restart worker` | Loads code changes into the worker | No |

[research.py](../../scripts/research.py) and
[collect_sources.py](../../scripts/collect_sources.py) accept `--firecrawl-limit` (default 5).

## Security

- **Ownership:** research and job status are limited to the signed-in user.
- **Spending:** the daily limit is applied before a job is created.
- **Job endpoints:** each call must carry a QStash signature, made with the current or next signing
  key, unexpired, and matching both the address (`JOBS_BASE_URL`) and the body. Without keys every
  call is refused.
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
| Upstash QStash | The production job queue | `QSTASH_TOKEN`, `QSTASH_CURRENT_SIGNING_KEY`, `QSTASH_NEXT_SIGNING_KEY`, `JOBS_BASE_URL` |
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
| A step fails or runs too long | It is delivered again from the saved state; after the last attempt the job is failed |
| The same message arrives twice | The second changes nothing |
| The competitor is deleted during a run | The job is deleted with it and later messages do nothing |
| Research is requested before page discovery finishes | The run starts without saved pages |

## Known gaps

- **Ordinary-word names.** A competitor whose name is also a common word attracts unrelated pages.
  The relevance check removes many, but it can be wrong. In one real run a network fault stopped the
  check and several unrelated companies reached the report, with a warning. Since spec 016 the check is
  also shown the first 600 characters of the competitor's own first-ranked page, and drops a source about
  a different company with the same name; it keeps a source it cannot settle. Built and tested on fake
  models only; not yet measured on real inputs (016.2).
- **Fact warnings.** Both full real runs ended with the "may not be supported" warning after their
  one correction. Whether the checker is too strict or the writing overreaches has not been studied.
- **Quality scores are untested.** The 4.0 bar has not been compared with human judgement.
- **A job can be left unfinished** if the database or queue stays down until the queue gives up. It
  then shows as pending or running for good; nothing sweeps such jobs yet.
- **QStash is untested.** Publishing and signature checks are tested only against stand-ins.
- **Repeated work.** A retried step pays for its model calls again.
- **Cost.** Searches and backup credits are counted but not priced.
- **Lost results.** Some search results are redirect links that cannot be read or cited.
- **Cache savings are small,** because the model writes different queries each time.
- **English only.**

## Status

Specs 003 and 004 are built and not deployed. Tests use fake AI services, with a real database, Redis
and Celery worker. One real run through the local worker (2026-11-29, on Notion) completed in about
two minutes: 8 step messages including one rewrite, a longest step of about 30 seconds, 15 sources,
about 7 US cents in model calls, and one saved report. Production's queue, QStash, has not been used.
