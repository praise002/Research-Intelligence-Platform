# Verification Report

**Scope:** all uncommitted changes (spec 005, slices 005.1-005.5, and the fixes to the first run's nine findings). Earlier specs were run through the test suite but not re-audited
**Date:** 2026-11-29 (second run)
**Blockers:** 0
**Major:** 0
**Minor:** 3
**Verdict:** PASS
**Not verified:** a real email (SMTP or Resend) and how it looks in a mail client; real QStash, including a sweep schedule; a tick of the development worker's own 15-minute timer; a report from real research opened through the API; Vercel, Neon and Upstash; CI on GitHub; a dependency audit (no tool installed); the `Check yourself` step of each slice

The tests and code were written in the same session as this check, so this is not an independent review.

## Findings

| # | Severity | Location | Finding | Why it matters | Remediation |
|---|---|---|---|---|---|
| 1 | minor | `src/reports/delivery.py`, `src/jobs/dispatch.py` | No automated test for truly concurrent deliveries, for giving up on a delivery whose last attempt died, or for the sweep run through the real dispatcher. All three behaved correctly in one-off probes (5 concurrent deliveries sent 1 email) | A later change could break them unnoticed | Turn the probes into tests |
| 2 | minor | `src/reports/delivery.py` `queue_stranded` | A report older than 15 minutes that is between normal retries (for example after a queue backlog) can be queued a second time (read) | Its remaining attempts can be used closer together than 60 seconds; the limit of 3 still holds | Record the last attempt time and sweep on that |
| 3 | minor | production setup | Nothing calls the sweep in production: the QStash schedule does not exist (G-42) | Lost report emails are not recovered there | Create it with hosting (007.7) |

Known and unchanged: from spec 004, stuck research jobs are not swept; a retried gather step can drop a
source; no test calls the real dispatcher through a signed endpoint; a run is counted before it is
queued; a failed discovery cannot be requested again; the development worker runs as root and does not
reload. Also: QStash `Retry-After` is unconfirmed; a failed address lookup is reported as an unsafe
address (G-46); the local environment logs SQL values; unused large packages against Vercel's size
limit (007.5); source relevance (007.3).

Not part of this change: untracked skill folders under `.agents/skills/` and `.claude/skills/`. Leave
them out of the spec 005 commits.

## First run's findings

| # | Finding | Now | Proof |
|---|---|---|---|
| 1 | Control characters in a competitor name stopped its emails | fixed | `test_deliver_name_with_a_control_character_is_sent`, `test_add_competitor_removes_control_characters_from_the_name` |
| 2 | A report email that could not be queued was lost | fixed for development; production is finding 3 | `test_queue_stranded_sends_a_report_whose_job_could_not_queue_it` |
| 3 | A delivery that died might not be retried | covered by the sweep; QStash itself unconfirmed | `test_queue_stranded_takes_up_a_delivery_that_died` |
| 4 | Logs could hold the recipient's address | fixed | `test_deliver_failure_log_leaves_out_the_address`, `test_deliver_account_email_failure_is_not_raised` |
| 5 | A name could repeat the report in its email | fixed | `test_deliver_name_like_the_body_marker_does_not_repeat_the_report` |
| 6 | Rating a deleted report gave a 500 | fixed | `test_add_feedback_on_a_report_deleted_meanwhile_is_not_found` |
| 7 | A late message could email an old report | fixed | `test_run_step_late_message_does_not_email_an_old_report` |
| 8 | Outdated model description | fixed | read |
| 9 | Stray command in the design spec | fixed | `git diff` is empty for it |

## Security (OWASP categories touched)

| Category | Result |
|---|---|
| A01 Access control | Another user's report is 404 for reading and rating; lists and search are limited to the owner. The delivery and sweep endpoints refuse unsigned calls |
| A02, secrets | Pattern scan of changed and untracked files (skill folders excluded): no hits |
| A03 Injection | Search text is a bound value. Email escapes raw HTML, leaves script links as text and loads no images |
| A04 Insecure design | One rating per report; one email under concurrent deliveries; attempts capped, also with the sweep |
| A05 Misconfiguration | Two new settings with safe defaults |
| A06 Components | `pip check` finds no broken requirements; no vulnerability audit |
| A08 Migrations | Three new migrations; upgrade, downgrade of all three, upgrade and `alembic check` pass on an empty database |
| A09 Logging | Send failures log only the error type |
| A10 SSRF | No new server-side fetch |

## Requirement map

| ID | Requirement | Test that proves it | Status |
|---|---|---|---|
| R-REP-1 | One report per completed job, with source count and score | `test_run_step_whole_job_saves_one_report`, `test_run_step_every_delivery_repeated_creates_one_report` | verified |
| R-REP-2 | Emailed with warnings; delivery time recorded | `test_deliver_sends_warnings_without_the_score`, `test_celery_worker_runs_a_job_to_its_report` | verified with a stand-in mail server |
| R-REP-3 | A failed email is retried and never loses the report | `test_deliver_failed_email_keeps_the_report_and_is_retried`, `test_deliver_gives_up_after_its_attempts_and_keeps_the_report`, `test_sweep.py` | verified with a stand-in |
| R-REP-4 | Users list, read and search their own reports | `test_list_reports_excludes_other_users`, `test_get_report_returns_content`, `test_search_reports_excludes_other_users` | verified |
| R-REP-5 | One rating with an optional comment | `test_add_feedback_saves_it_and_shows_it_on_the_report`, `test_add_feedback_concurrent_ratings_save_one` | verified |
| R-REP-6 | `quality_score` never returned | `test_responses_never_contain_quality_score` | verified |
| AC-REP-1 | A completed job leads to one report and one email | `test_completed_job_leads_to_one_report_and_one_email` | verified with a stand-in |
| AC-REP-2 | Paginated, newest first, no bodies | `test_list_reports_newest_first_without_content`, `test_list_reports_paginates` | verified |
| AC-REP-3 | Search returns only the user's matches | `test_search_reports_returns_only_matches_newest_first`, `test_search_reports_excludes_other_users` | verified |
| AC-REP-4 | Another user's report is 404 | `test_get_report_of_another_user_is_404`, `test_feedback_on_another_users_report_is_404` | verified |
| AC-REP-5 | Second rating 409; outside 1-5 422 | `test_add_feedback_twice_is_409_and_keeps_the_first`, `test_add_feedback_invalid_body_is_422` | verified |
| AC-REP-6 | No response contains `quality_score` | `test_responses_never_contain_quality_score` | verified |
| AC-REP-7 | Fetched text is escaped in the email | `test_deliver_escapes_fetched_text`, `test_deliver_escapes_the_competitor_name` | verified |

Tests reach no external service: outbound connections are refused by `tests/conftest.py`, and the
mail server is replaced in every test that sends.

## Commands run

`venv/bin/pytest -q`

```
636 passed in 153.94s (0:02:33)
```

`venv/bin/ruff check src tests`, then `bash scripts/lint.sh`

```
All checks passed!
All checks passed!
194 files already formatted
```

`scripts/smoke.py` against the local app and the recreated worker, without research:

```
0 failure(s)
```

A sweep message sent to the running worker: `succeeded`, with nothing pending to queue.

HTTP checks with a report saved straight into the local database for two temporary users, both deleted
afterwards:

```
200 list            200 search hit     200 search miss      200 read own
404 read other      404 rate other     422 rate 6           201 rate
409 rate again      200 get rating
```

No response contained `quality_score` or `email_pending`.

Migrations on a throwaway database: `upgrade head`, `downgrade a4c9e6f3b8d2`, `upgrade head`, then
`alembic check`:

```
No new upgrade operations detected.
```
