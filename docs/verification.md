# Verification Report

**Scope:** uncommitted changes: spec 009 audit logs (009.1 to 009.3) and their docs
**Date:** 2026-12-19
**Blockers:** 0
**Major:** 0
**Minor:** 5
**Verdict:** PASS
**Not verified:** dependency audit (`pip-audit` is not installed); the migration on the dev or a hosted database (tried on throwaway ones only); the cleanup on a real schedule

## Findings
| # | Severity | Location | Finding | Why it matters | Remediation |
|---|---|---|---|---|---|
| 1 | minor | `src/auth/service.py` `logout`, `src/admin/auth_service.py` `logout`, `src/research/service.py` `run_all` | Sign-out and run-now rows have no target | AC-AUD-1 asks for actor and target; filtering by target misses these | Name the account as target, or say so in the spec |
| 2 | minor | `tests/integration/auth/test_audit.py` | No test for `auth.registered` when Google claims an unverified account | The path could stop recording unnoticed | Add a test |
| 3 | minor | migration `b5c8d2e1f4a6` | The identity-blanking update is allowed on `admin_audit_log` too, where nothing needs it | Someone with database access can blank an admin's IP | Limit the exception to `audit_log` |
| 4 | minor | `src/research/service.py` `_start`; sign-out methods | The row is committed after the job is queued, or after Redis ends the session | If that commit fails the action happens without a row (R-AUD-1) | Accept and record, or write the row first |
| 5 | minor | `src/auth/service.py` `record_login`, `src/admin/auth_service.py` `login` | The login row is committed before the session is created | If Redis fails, a failed sign-in has a row (AC-AUD-2) | Commit after the session is opened |

Known, not counted: G-136 to G-139 in `KNOWN_GAPS.md`. The minor findings of the spec 008 report are
unchanged by this work.

## Requirement map
| ID | Requirement | Test that proves it | Status |
|---|---|---|---|
| R-AUD-1 | Same transaction, one row | `test_rolled_back_action_leaves_no_row`, the action tests | verified, see finding 4 |
| R-AUD-2 | No secrets or free text | `test_password_account_journey_is_recorded`, `test_admin_sign_in_actions_are_recorded`, `test_rating_is_recorded_without_its_comment` | verified |
| R-AUD-3 | Only column names | `test_only_column_names_are_accepted` | verified |
| R-AUD-4 / AC-AUD-4 | Append-only | `test_database_refuses_to_change_a_row` | verified |
| R-AUD-5 / AC-AUD-5 | 2-year cleanup | `test_cleanup_removes_rows_older_than_two_years` | verified |
| R-AUD-6 / AC-AUD-6 | Routes and filters | `test_logs_are_listed_newest_first_and_paged`, `test_filters_narrow_the_log`, `test_unknown_filter_is_422`, `test_user_token_cannot_read_the_logs` | verified |
| AC-AUD-1 | Each action has its row | `audit/test_user_actions.py`, `audit/test_admin_audit.py`, `auth/test_audit.py` | verified, see findings 1 and 2 |
| AC-AUD-2 | Failed or no-op writes none | `test_refused_requests_are_not_recorded`, `test_refused_sign_ins_are_not_recorded`, `test_research_that_cannot_be_queued_is_not_recorded`, `test_refused_deactivation_is_not_recorded` | verified, see finding 5 |
| AC-AUD-3 | No password, code or token stored | the two journey tests | verified |
| Erasure | Email blanked | `test_erasing_an_account_blanks_its_email` | verified |

## Commands run
```
venv/bin/pytest -q        1040 passed, 1 warning in 223.56s (0:03:43)
bash scripts/lint.sh      All checks passed!  290 files already formatted
venv/bin/ruff check src tests   All checks passed!
alembic upgrade, downgrade -1, upgrade, check (throwaway Postgres)   No new upgrade operations detected.
scripts/smoke.py (throwaway API, worker, Postgres, Redis)   0 failure(s)
```

HTTP checks on the same throwaway stack: user and admin actions wrote their rows; filters narrowed
and bad ones answered 422; a user token got 401; update, delete and truncate were refused; erasure
left 15 rows with no email; the cleanup removed a 25-month-old row and kept a 23-month-old one; no
password, code or comment in either table; no traceback or password in the API log. A search of
changed files for secrets found nothing.
