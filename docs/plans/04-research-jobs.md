# Research on demand and background jobs

| | |
|---|---|
| **Status** | **Built, retrospective plan written 2026-11-29 for review.** One real run through the local worker; **never run through real QStash** |
| **Source** | Spec [004](../specs/004-research-jobs.md) |
| **Story** | [features/03-research.md](../features/03-research.md) |
| **Goal** | A user starts research and it runs reliably in the background |
| **Depends on** | [03-research-pipeline](03-research-pipeline.md) |
| **Not in this step** | Cancelling a running job; admin views ([08](08-admin.md)) |

## How it works

- A **job row** is the source of truth; a **checkpoint** holds an unfinished job's state, step number and lease.
- Steps: `gather` (one search round), `summarise`, `write`, `check`, `evaluate`: 5 to 13 messages a job. Alert scans use one `scan` step.
- A message names a job and step number. A row lock and a 300-second lease let only one delivery run it, so repeats change nothing.
- 3 attempts a step, 60 seconds apart, 270 seconds each. A run with no usable sources fails at once.
- Both queues (Celery in development, QStash in production) call one dispatcher.

## Decisions (made)

D13, D27, D28, D30, D31.

## Data model

| Table | Main columns |
|---|---|
| `job` | `user_id`, `competitor_id`, `job_type`, `status`, `started_at`, `completed_at`, `queue_message_id` (unused) |
| `jobcheckpoint` | `job_id`, `step`, `sequence`, `state` (JSON), `published`, `release_at`, `attempts`, `lease_token`, `lease_until` |
| Redis | `rate_limit:research:{user}` (24 hours from the first run) |

## Endpoints (`/api/v1`)

| Method | Path | Auth | What |
|---|---|---|---|
| POST | `/research/trigger` | user | 202 with a job ID; 10 a day |
| GET | `/research/jobs` | user | Own jobs, newest first |
| GET | `/research/jobs/{id}` | user | One job's status |
| POST | `/jobs/research-step`, `/discovery`, `/report-delivery`, `/alert-delivery`, `/report-sweep`, `/schedule-dispatch` | QStash signature | Queue deliveries |

## Edge cases

| Case | Behaviour |
|---|---|
| Delivered twice | Nothing changes |
| Step already running | 503 with `Retry-After` |
| Worker killed on every attempt | The next delivery marks the job failed |
| Next step saved but never queued | Redelivering the current message queues it |
| Queue down at trigger | Job marked failed; the daily run is still counted (G-39) |
| Process dies between saving and queuing a new job | Stays `pending` for ever (G-36) |

## Tasks

| # | Task | Slice | Built | Tests |
|---|---|---|---|---|
| T1 | Trigger, daily limit, status | 004.1 | Yes | `test_trigger.py` |
| T2 | Signed endpoints, Celery worker | 004.2 | Yes; **QStash only against stand-ins** | `test_job_endpoints.py`, `test_qstash_client.py` |
| T3 | Resumable steps | 004.3 | Yes | `test_steps.py`, `test_celery_worker.py` |
| T4 | Discovery as a job | 004.4 | Yes | `test_discovery_job.py` |

## Review findings

| ID | Severity | Finding | Evidence |
|---|---|---|---|
| F-07 | Medium | **A failed job keeps no reason, and no job keeps its cost.** Both are only logged, and a failed attempt's cost is not even logged. The user sees "failed" and is not told by email. Admin logs and the budget alert need both stored | read, `research/models.py`, `runner.py` |
| F-09 | Medium | Production behaviour is unproven: QStash `Retry-After` (G-35), no sweep of stuck jobs (G-36), the real dispatcher through a signed endpoint (G-38) | known gaps |
| F-17 | Low | `job.queue_message_id` is never set | read |

## Proposed fixes (need approval)

| # | Fix | Where it fits |
|---|---|---|
| P1 | Store `error_code`, a safe message and cost on the job | [08](08-admin.md), [09](09-observability-cost.md) |
| P2 | The existing sweep also republishes or fails jobs stuck pending or running | before hosting |

## Change log

| Date | What changed |
|---|---|
| 2026-11-29 | Written from spec 004 and a read of the research and job code |
