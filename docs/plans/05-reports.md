# Reports: saving, email, search and ratings

| | |
|---|---|
| **Status** | **Built and verified 2026-11-29 (3 minor findings), retrospective plan for review.** No real report email sent yet |
| **Source** | Spec [005](../specs/005-reports.md); [verification](../verification.md) |
| **Story** | [features/04-reports.md](../features/04-reports.md) |
| **Goal** | Finished reports are saved, emailed, readable, searchable and rated |
| **Depends on** | [04-research-jobs](04-research-jobs.md) |
| **Not in this step** | Editing a rating, resending an email, deleting or exporting reports |

## How it works

1. The last job step saves one report per job, in the same transaction that completes the job.
2. A queued job emails it: 3 attempts, 60 seconds apart; Resend in production with an idempotency key, SMTP locally.
3. A sweep every 15 minutes queues reports still `email_pending` that nothing is sending.
4. Fetched text is escaped; raw HTML, unsafe links and images do not render.
5. Search is Postgres full text over the report content, newest first.

## Decisions

D8, D28, D32, D33 made. **To confirm:** G-06 (3 attempts then unsent), G-07 (older reports never emailed), G-08 (images removed), G-18 (newest first, not by relevance), G-25 (2,000-character comments).

## Data model

| Table | Main columns |
|---|---|
| `report` | `user_id`, `competitor_id`, `job_id` (unique), `content`, `quality_score` (never returned), `sources_count`, `status`, `email_pending`, `delivery_attempts`, `delivery_lease_until`, `delivered_at`; indexes for search and pending email |
| `feedback` | `report_id` (unique), `user_id`, `rating`, `comment` |

## Endpoints (`/api/v1/reports`)

| Method | Path | What |
|---|---|---|
| GET | `` | List without bodies; `q` searches |
| GET | `/{id}` | Markdown, with the rating |
| POST | `/{id}/feedback` | Rate once, 1 to 5 |
| GET | `/{id}/feedback` | The rating |

## Edge cases

| Case | Behaviour |
|---|---|
| Another user's report | 404 |
| Second rating, also at once | 409 |
| Report deleted while rating | 404 |
| Email keeps failing | Report kept, `delivered_at` empty, only a log line (G-10) |
| Sent but not recorded | Retried; possible duplicate over SMTP (G-11) |

## Tasks

| # | Task | Slice | Built | Tests |
|---|---|---|---|---|
| T1 | Save, list, read | 005.1 | Yes | `test_reports.py` |
| T2 | Email and sweep | 005.2 | Yes; **no real email** (G-01) | `test_delivery.py`, `test_sweep.py` |
| T3 | Search | 005.3 | Yes | `test_search.py` |
| T4 | Ratings | 005.4 | Yes | `test_feedback.py` |
| T5 | Real report opened and email checked in a mail client | — | **No** (G-03, G-13) | — |

## Review findings

| ID | Severity | Finding | Evidence |
|---|---|---|---|
| F-18 | Low | `report.status` is only ever `completed`; the other values are unused | read |
| — | Known | Test gaps for concurrent delivery (G-47); a pending report can be queued twice between retries (G-48); the API returns unescaped Markdown, so a web app must not run its HTML (G-29) | verification |

## Open questions for the owner

- Confirm G-06, G-07, G-08, G-18 and G-25.
- Allow changing a rating (G-24)? Add resend (G-10)? See [13-backlog](13-backlog.md).

## Change log

| Date | What changed |
|---|---|
| 2026-11-29 | Written from spec 005, the verification report and a read of the code |
