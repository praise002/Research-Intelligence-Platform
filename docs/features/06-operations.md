# Operations

**Last updated:** 2026-12-19
**Specs:** [007 Operate](../specs/007-operate.md), [009 Audit logs](../specs/009-audit-logs.md)

This document explains how ARCIP is run: what admins can see, how one piece of work is followed and
costed, how report quality is measured, what happens to old data and to a user's own data, and where
hosting stands. The spec is the contract; this is the explanation.

## Contents

1. [A story](#a-story)
2. [What it covers and leaves out](#what-it-covers-and-leaves-out)
3. [How it works](#how-it-works)
4. [Data model](#data-model)
5. [Service layer](#service-layer)
6. [API reference](#api-reference)
7. [Security](#security)
8. [Third-party services](#third-party-services)
9. [Edge cases](#edge-cases)
10. [Known gaps](#known-gaps)
11. [Status](#status)

## A story

Tunde looks after ARCIP, and has a superuser account that signs in apart from users.

One morning Ada says that Monday's report on Brightdesk never arrived. Tunde lists the job logs,
filtered to failed jobs since Monday, and finds one. Its row shows when it started and ended and what
its model calls cost. Tunde searches the logs for the job's ID and sees the request or timer that
created it, each step, and the error that ended it. With Sentry and LangSmith switched on, the same ID
finds the error report and the model calls.

Later Tunde opens the review list. Ada has rated a report two stars and written that it mixed up two
companies. Tunde reads that report, and ARCIP records in its audit log that Tunde did.

Before changing a prompt, Tunde runs the evaluation command. It writes fresh reports from the same
saved sources as last time and has a model score them, so the old and new prompts can be compared.

In March, model cost for the month passes the set amount, and one email reaches the address kept for
such alerts.

Bola decides to leave. Bola downloads an export of their data and asks for the account to be deleted.
Bola is signed out at once and no more email arrives. Two weeks later Bola changes their mind, signs in
with Google, and the account is back, with its schedule paused. Had Bola not returned within 30 days,
everything the account owned would have been erased.

## What it covers and leaves out

| Covered | Not covered |
|---|---|
| Job logs for admins, with filters and cost | Admin accounts and actions: see [07 Admin](07-admin.md) |
| A review list of low-scoring and low-rated reports | Changing, hiding or resending a report |
| Audit logs of what users and admins did | A log users can read; failed sign-ins |
| One ID across logs, Sentry and LangSmith | Dashboards beyond Sentry and LangSmith |
| Cost per job and per month, with one alert | A limit that stops spending; prices for searches and Firecrawl credits |
| Database time limits and error reports | A circuit breaker |
| Scoring reports for faithfulness and relevance | Scoring recall of known facts, source precision or alerts; evaluations on each change |
| Daily removal of expired data | Choosing a retention period per user |
| Export and deletion of your own account | Deleting data held by other services |
| | Hosting: see [Status](#status) |

## How it works

### Admins

Admin accounts, what they can see and do, and the audit logs are in [07 Admin](07-admin.md).

### Following one piece of work

The **correlation ID** of research is its job ID.

```
request (X-Request-ID)
        |  log "research.job.created": request_id + correlation_id
        v
queued job -> steps -> report or alerts -> email
        |
        +-- every log line:        correlation_id
        +-- Sentry events:         tag correlation_id
        +-- LangSmith traces:      metadata correlation_id
```

Emails are logged under the ID of the job that made the record. Page discovery uses the competitor's
ID. A job started by the timer has no request ID.

### Failures

A database that does not accept a connection within `DB_CONNECT_TIMEOUT_SECONDS` (10), or a statement
that runs longer than `DB_COMMAND_TIMEOUT_SECONDS` (30), fails the request or the step. Migrations
have no statement limit. Calls to other services have their own time limits and limited retries.

When `SENTRY_DSN` is set and `ENVIRONMENT` is not `local`, the API and the worker send to Sentry:

- every error the app logs, grouped by event name, including a job that fails for good
  (`research.job.failed`);
- unhandled exceptions.

Local variables are not sent.

### Cost

Each attempt of each step adds its model calls, tokens, dollars, searches and Firecrawl credits to its
job and to the month's total, whether the attempt succeeds or not. Dollars cover model calls only, at
the prices in `LLM_PRICES`; a call to a model without a price is counted separately. The monthly total
names no user, so deleting jobs does not lower it.

Every 15 minutes, with the sweep for unsent emails, ARCIP checks whether the model cost of the month
(UTC) has reached `COST_ALERT_THRESHOLD` (400). If so, one email goes to `ADMIN_ALERT_EMAIL`, naming
the amount, the threshold, `MONTHLY_BUDGET_USD`, the unpriced calls, the searches and the credits. A
failed email is tried again at the next check. With no address set, the crossing is only logged and
reported to Sentry.

### Evaluations

Evaluations are run by hand and spend API credits, so each command asks first.

| Command | Does |
|---|---|
| `python -m scripts.capture_golden <competitor-id>` | Collects a saved competitor's sources and keeps them as a snapshot |
| `python -m scripts.evaluate --label <name>` | Writes a report from each snapshot with the current prompts and models, and scores it |

Run them in the API container (`docker compose exec api ...`). `--yes` skips the question; capture
needs `--replace` to overwrite a snapshot. Evaluation needs LangSmith switched on.

Two scores run from 0 to 1, given by `EVALUATOR_MODEL` using openevals' prompts:

| Score | Question | Bar for the average |
|---|---|---|
| Faithfulness | Is the report supported by the saved sources? | `EVAL_FAITHFULNESS_THRESHOLD` (0.90) |
| Relevance | Does it answer what was asked about this competitor? | `EVAL_RELEVANCE_THRESHOLD` (0.85) |

A run passes only if every report is scored and both averages reach their bars. Each LangSmith
experiment records the prompt and model versions, and a dataset's name changes when its sources do,
so experiments in one dataset compare like with like.

Snapshots are files in `evals/golden_dataset/snapshots`. They hold text from other people's websites,
so git ignores them. Each can list known facts for a person to confirm; **no run scores them yet.**

The first run (2026-11-29; Notion, Giga and Zendesk) scored faithfulness 0.87, **below its bar**, and
relevance 0.93. The judge found speculation, claims broader than their sources and, in one report, a
different product with the same name. The in-app factuality check had passed all three.

### Retention

Every day at 03:00 UTC:

| Removed | When | Setting |
|---|---|---|
| Reports and their ratings | Older than 12 months. Each competitor's newest report stays, because alert scans compare with it | `REPORT_RETENTION_MONTHS` |
| Alerts | Older than 12 months | `ALERT_RETENTION_MONTHS` |
| Audit log rows | Older than 2 years, fixed | |
| Finished jobs | Ended more than 90 days ago. Their reports and alerts stay | `JOB_RETENTION_DAYS` |
| Cached searches and source vectors | Older than a day | `SEMANTIC_CACHE_TTL` for searches |
| Accounts waiting to be erased | 30 days after the request | `ACCOUNT_DELETION_GRACE_DAYS` |

Unfinished jobs are never removed. Monthly cost totals are kept.

### Export

`GET /api/v1/profile/export` returns one JSON file: your profile, schedule, competitors and their
pages, research jobs, reports with ratings, and alerts. It leaves out quality scores, costs and the
working state of unfinished jobs.

### Deleting an account

`DELETE /api/v1/profile` acts at once:

- the account is disabled and every device is signed out;
- the schedule is paused and unfinished jobs are cancelled;
- emails not yet sent are dropped.

After `ACCOUNT_DELETION_GRACE_DAYS` (30) the daily cleanup erases the account, everything it owns, and
its keys in Redis. Until then, **signing in restores it**; the schedule stays paused, and
cancelled jobs and dropped emails do not come back. The sign-in answer carries `restored: true`
(spec 019), so a client can tell the person; nothing is emailed.

## Data model

| Table or field | Holds | Defined in |
|---|---|---|
| `Job`: `model_calls`, `input_tokens`, `output_tokens`, `cost_usd`, `unpriced_calls`, `search_calls`, `firecrawl_credits` | What one job used | [research/models.py](../../src/research/models.py) |
| `MonthlyUsage`: `month`, the same totals, `alerted_at`, `alert_lease_until` | What one month used, and whether it was alerted | [costs/models.py](../../src/costs/models.py) |
| `AuditLog`, `AdminAuditLog` | What users and admins did | [audit/models.py](../../src/audit/models.py) |
| `AdminUser` | Admin accounts | [admin/models.py](../../src/admin/models.py) |
| `User`: `is_active`, `deletion_requested_at` | Disabled and pending deletion | [auth/models.py](../../src/auth/models.py) |

## Service layer

| Part | Role |
|---|---|
| [AdminService](../../src/admin/service.py) | Job logs, the review list and reading the audit logs |
| [audit/recorder.py](../../src/audit/recorder.py) | Writes audit rows |
| [monitoring.py](../../src/monitoring.py) | Correlation IDs and Sentry |
| [ResearchStepService](../../src/research/runner.py) | Records each attempt's cost |
| [BudgetAlertService](../../src/costs/service.py) | The monthly alert |
| [evals/](../../src/evals/runner.py) | Snapshots, scoring and the evaluation run |
| [AccountService](../../src/privacy/service.py) | Export and deletion requests |
| [RetentionService](../../src/privacy/retention.py) | The daily cleanup and erasure |

## API reference

Paths start with `/api/v1`. Routes need an access token, sent as `Authorization: Bearer <token>`.

| Method and path | Needs | Query or result |
|---|---|---|
| `GET /api/v1/profile/export` | user | The export, as a download |
| `DELETE /api/v1/profile` | user | 202 with `deletion_requested_at` and `erase_after` |

The queue calls these routes, which users cannot; each needs the queue's signature, otherwise 401. In
development Celery does the work without them.

| Method and path | Body | Does |
|---|---|---|
| `POST /api/v1/jobs/retention` | `{}` | The daily cleanup |
| `POST /api/v1/jobs/report-sweep` | `{}` | Queues unsent emails and sends a due cost alert |

`GET /health` answers `{"status": "ok"}` while the app runs; it does not check the database.

## Security

- Admin access is described in [07 Admin](07-admin.md#security).
- Users never see quality scores or costs.
- A deletion needs only a valid access token. Signing in again within 30 days undoes it.
- Sentry receives log values and error messages, but no local variables.
- LangSmith, when on, receives the text that research reads and writes.

## Third-party services

| Service | Used for | Settings |
|---|---|---|
| Sentry | Error reports | `SENTRY_DSN` |
| LangSmith | Traces and evaluation experiments | `LANGCHAIN_TRACING_V2`, `LANGCHAIN_API_KEY`, `LANGCHAIN_PROJECT` |
| openevals | Evaluation prompts and scoring | |
| Resend or an SMTP server | The cost alert | See [04 Reports](04-reports.md#third-party-services) |
| QStash | Timers in production | See [03 Research](03-research.md) |

`SENTRY_DSN` must be empty or a web address, or the app does not start.

## Edge cases

| Situation | What happens |
|---|---|
| The cost of an attempt cannot be saved | It is logged; the research goes on |
| A job is deleted with its competitor | Its cost stays in the month |
| The month ends just after the threshold is crossed | The next check still alerts for the month just ended |
| The judge fails on a report | It is shown as not scored, and the run fails |
| A report could not be graded | It is listed for review only if rated low |
| A job is running when its owner deletes the account | Its result is not saved |
| An email is being sent at that moment | It still goes |
| Someone signs in more than 30 days after asking to delete | Refused until the cleanup erases the account; after that, a new, empty account is created |
| An account disabled by an admin | Signing in does not enable it. It is erased only if a deletion is also waiting |
| The cleanup runs twice | The second run removes nothing more |

## Known gaps

The full list for review, with numbers, is in [Known gaps](../KNOWN_GAPS.md).

- **Little has run for real:** no event in a real Sentry project, no cost alert, no real research since
  costs began to be stored, no scheduled cleanup in production.
- **Failed jobs store no reason,** and job logs cannot be filtered by user.
- **Searches and Firecrawl credits have no price,** so they raise no alert.
- **Faithfulness is below its bar,** from one run. The judge shares a provider with the writer, and the
  bars have not been compared with human judgement.
- **Erasure covers the database and Redis only.** Traces, error reports, email records, logs and
  backups follow each service's own rules.
- **A large export** could exceed the host's response limit.
- **No email confirms** a deletion request, a restore or an erasure.

## Status

| Part | State |
|---|---|
| Job logs, tracing, cost, failure handling | Built and tested locally |
| Evaluation of faithfulness and relevance, review list | Built; one real run |
| Known-fact recall, source precision, alert evaluation | **Not built** (postponed) |
| Retention, export, deletion | Built and tested locally |
| Preparing to host: smaller install, CI run on GitHub | **Not done.** [A CI workflow](../../.github/workflows/ci.yml) is written and has never run |
| Hosting on Vercel with Neon and Upstash | **Not done.** [vercel.json](../../vercel.json) and [migrate.sh](../../scripts/migrate.sh) exist, untried |

Before production works, QStash needs three timers: `schedule-dispatch` every 5 minutes,
`report-sweep` every 15 minutes and `retention` daily. None is set up.
