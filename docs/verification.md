# Verification Report

**Scope:** spec 017 (report delivery status and resend, slices 017.1 to 017.4), as uncommitted changes on `stabilise-001`
**Date:** 2026-12-25
**Blockers:** 0
**Major:** 0
**Minor:** 1 (findings 1 and 2 fixed 2026-12-25)
**Verdict:** PASS
**Not verified:** a real resend. Nothing was run against Resend, QStash or a real mail server, and the running app was not called over HTTP, because a resend sends a real email and the skill says to ask first. The route is tested through the app with a stand-in queue and a stand-in mail send.

## Findings

| # | Severity | Location | Finding | Why it matters | Remediation |
|---|---|---|---|---|---|
| 1 | minor (fixed) | `scripts/smoke.py` | The smoke script has no line for `delivery_status` or `POST /reports/{id}/resend`; the `implement` skill asks each behaviour-changing slice to add one | A boot-and-serve check will not notice the route breaking | Add a line that reads `delivery_status` on a listed report. Leave the resend itself out, since it queues a real email |
| 2 | minor (fixed) | `tests/integration/reports/test_resend.py:62` | `test_resend_ends_sent_when_the_mail_works` takes a `monkeypatch` argument it never uses | Noise | Remove the argument |
| 3 | minor | `src/reports/dependencies.py:44` | `limit_resends` counts before ownership is checked, so asks for unknown or other users' report IDs use the caller's own five | Harmless (the caller only limits themselves) but it also counts refused 409s (G-162) | Known and recorded as G-162. Count only asks that reach the report if it matters |

Known, not counted: G-160 (no email or push), G-161 (alerts cannot be resent), G-163 (no real resend tried).

## Requirement map

| ID | Requirement | Test that proves it | Status |
|---|---|---|---|
| R-RSD-1, AC-RSD-1 | `delivery_status` is `sent`, `pending` or `not_sent`, in the list and on its own | `test_delivery_status.py::test_report_shows_delivery_status_in_list_and_on_its_own` (3 cases); `test_reports.py::test_list_reports_newest_first_without_content` pins the list's fields | Verified |
| AC-RSD-2 | After 3 failed sends the report reads `not_sent` | `test_report_given_up_on_reads_not_sent` (three real `deliver` calls with a failing send) | Verified |
| R-RSD-2, AC-RSD-3 | Resend answers 202 and `pending`, resets state, queues one message; with the mail working it ends `sent` | `test_resend_queues_the_report_and_marks_it_pending`, `test_resend_ends_sent_when_the_mail_works` | Verified |
| R-RSD-3, AC-RSD-5 | Two requests together give one 202, one message | `test_resend_of_two_requests_together_queues_one_message` (4 requests, separate real sessions, row lock) | Verified |
| R-RSD-4, AC-RSD-4 | `sent` and `pending` reports answer 409 `report_not_resendable` and queue nothing | `test_resend_refuses_a_report_that_is_sent_or_pending` (2 cases, body and `err_code` checked) | Verified |
| R-RSD-5, AC-RSD-6 | Another user's or unknown report is 404 | `test_resend_of_another_users_or_unknown_report_is_not_found` | Verified |
| R-RSD-6, AC-RSD-7 | Queue down: 202, `pending`, the sweep queues it | `test_resend_with_the_queue_down_still_answers_and_leaves_it_to_the_sweep` | Verified |
| R-RSD-7 | Same job, attempts, lease, timeout and key | No new code: `ReportDeliveryService` is unchanged, and the resend test runs it | Verified by reading the diff and the delivery test |
| R-RSD-8, AC-RSD-8 | One `report.resent` audit row with no report text; a refused resend leaves none | `test_resend_is_recorded_in_the_audit_log_without_report_text` | Verified |
| R-RSD-9, AC-RSD-9 | The sixth resend in an hour is 429 and changes nothing | `test_resend_asked_too_often_returns_429_and_changes_nothing`, `test_resend_limit_is_kept_per_user_for_an_hour` (key and one-hour TTL) | Verified |
| R-RSD-10, AC-RSD-10 | A report saved before delivery existed can be resent | `test_resend_works_for_a_report_saved_before_delivery_existed` | Verified |
| R-RSD-11 | No migration | `git status` shows no new migration or model column | Verified |
| AC-RSD-11 | `quality_score` is in no response | `test_delivery_status_never_exposes_quality_score` | Verified |

## Review of the diff

- **A01 Access control:** the route uses `Owned` (`valid_report_id`), so another user's report is 404. The resend takes its user from the locked report, not the request.
- **A03 Injection, A10 SSRF:** no new query text, no new fetch.
- **A04 Insecure design:** the state change runs under `SELECT ... FOR UPDATE`, and the limit is counted atomically in Redis. A rollback on the 409 path releases the lock. The dedup ID changes each second, so a later resend is not dropped by the queue. A message that arrives twice is safe: the delivery claim holds a lease.
- **A09 Logging:** the new warning `report.resend.queue_unavailable` carries only the report's UUID.
- **Secrets:** no secret-shaped values in changed or untracked files.
- **Logic checked by reading:** `request_resend` re-reads the status under the lock, so the owner check and the state check cannot be passed by a stale object. After `commit` the object is still readable because the app's session does not expire on commit; the tests show the response is built from it.

## Commands run

```
venv/bin/pytest -q
1344 passed, 1 warning in 338.19s (0:05:38)

ruff check src tests
All checks passed!
```

The one warning is LangSmith's beta notice. `tests/integration/reports` run before `tests/integration/audit` fails an audit count test, because committing tests leave append-only audit rows; the normal order passes. This predates the spec (the feedback concurrency test does the same).
