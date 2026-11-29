# Observability, cost and failure handling

| | |
|---|---|
| **Status** | **Partly built (logging, tracing, per-call cost logs). Proposed plan for the rest, 2026-11-29, waiting for review** |
| **Source** | Spec [007](../specs/007-operate.md) R-OPS-2, 5, 8; AC-OPS-2, 4; findings E-14 to E-16 |
| **Goal** | One ID follows a job; monthly cost is known and warned about; outages fail fast and are reported |
| **Depends on** | [08-admin](08-admin.md) (migration order) |
| **Not in this step** | Hosted dashboards beyond Sentry and LangSmith |

## Where it stands

| Piece | Today |
|---|---|
| Request ID | On every request log; not carried into jobs |
| Job ID | Used as `correlation_id` in logs and LangSmith metadata |
| Sentry | Initialised only in the API process, outside local; no tags |
| Cost | Logged per call and per finished step; **not stored** (F-07). Search and Firecrawl use not totalled |
| Budget | `MONTHLY_BUDGET_USD` and `COST_ALERT_THRESHOLD` are set and unused |
| Metrics | `prometheus_client` installed, unused |
| Failure handling | Timeouts and retries on providers; no circuit breaker |

## Decisions (proposed)

| # | Decision | Why |
|---|---|---|
| OBS-D1 | The dispatcher binds `job_id` (or record ID) to structlog and as a Sentry tag for every delivery; the Celery worker also starts Sentry | One ID finds logs, error and trace (AC-OPS-2) |
| OBS-D2 | Add `job.model_calls`, `input_tokens`, `output_tokens`, `cost_usd`, `search_calls`, `firecrawl_credits`, added after every attempt, failed ones included | Answers cost per job and per month from the database |
| OBS-D3 | A daily timer sums the month; the first crossing of the threshold emails `ADMIN_ALERT_EMAIL`, once per month (Redis key). Email replaces the design's Slack | Reuses mail; no new service |
| OBS-D4 | Sentry and LangSmith only; remove Prometheus | A serverless app cannot be scraped reliably |
| OBS-D5 | No circuit breaker | Neon's pooler and short function runs remove most of its value; revisit with load |
| OBS-D6 | A job that fails for good, and an email given up, raise one Sentry event | Today they are only log lines |

## Data model

| Change | Detail |
|---|---|
| `job` | The cost columns in OBS-D2 |

## Endpoints

None new. [08](08-admin.md) shows cost per job.

## Edge cases

| Case | Behaviour |
|---|---|
| Model with no price | Counted as zero, with the existing warning; the budget alert says the total is incomplete |
| Alert email fails | Retried at the next daily check |
| Tracing unavailable | The job is unaffected |

## Tasks

| # | Task | Size | Built |
|---|---|---|---|
| T1 | Approve OBS-D1 to D6 | small | |
| T2 | ID binding in the dispatcher; Sentry in the worker | small | |
| T3 | Migration and cost accumulation | medium | |
| T4 | Budget check, email, timer (Celery beat and QStash) | medium | |
| T5 | Sentry events for final failures | small | |
| T6 | Tests: one ID in logs and trace metadata; threshold sends once; failed attempts counted | medium | |

Checklist slice: 007.2.

## Open questions for the owner

- OBS-D1 to D6, and the address for budget alerts.

## Verification

Nothing new built yet.

## Change log

| Date | What changed |
|---|---|
| 2026-11-29 | Draft |
