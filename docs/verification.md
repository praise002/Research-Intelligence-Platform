# Verification Report

**Scope:** uncommitted changes: the five spec 009 minor-finding fixes, spec 010 (admin users and
costs), spec 011 (plan limits), their migrations, tests and docs
**Date:** 2026-12-19
**Blockers:** 0
**Major:** 0
**Minor:** 7
**Verdict:** PASS
**Not verified:** dependency audit (`pip-audit` not installed); real email, Google sign-in and search
or model calls; the Google callback for a disabled user over HTTP (covered at service level only);
`scripts/smoke.py` does not call the new routes (they were called by a separate script). Tests for
specs 010 and 011 were written with the code and not seen failing first.

## Findings

| # | Severity | Location | Finding | Why it matters | Remediation |
|---|---|---|---|---|---|
| 1 | minor | `src/research/service.py` `_start` | No test for a partial queue failure in "run now" (R-LIM-4); only the single-run refund is tested | A wrong refund count would go unnoticed | Add a test where the second publish fails |
| 2 | minor | `tests/integration/admin/test_users.py` | AC-ADM-4's "their schedule is paused" is asserted after disable, not after enable | The criterion is only partly proven | Assert the schedule in the enable test |
| 3 | minor | `src/auth/password_service.py` `forgot`, `reset` | A disabled user can still ask for a code and change their password. No session is given | A disabled account is still writable | Skip disabled accounts, as the admin reset does |
| 4 | minor | `src/auth/service.py` `sign_in_with_google` | For a disabled, unverified account, Google sign-in links Google and removes the password before refusing | The account changes although access is refused | Refuse disabled accounts before claiming |
| 5 | minor | `src/auth` sign-in paths | A sign-in running at the same moment as a disable can leave a session. It is refused while disabled, but would work again after enable | Narrow window | Revoke sessions on enable too |
| 6 | minor | `src/admin/users_service.py` `cancel_deletion` | An account disabled by hand (no `disabled_at`) that is also waiting to be erased becomes active when the deletion is cancelled | Only for database-edited accounts | Set `disabled_at` when editing by hand |
| 7 | minor | `migrations/versions/2026-12-19_b5c8d2e1f4a6_add_audit_logs.py` | Edited after its commit (not pushed) | Breaks the append-only rule; a database that ran the committed version keeps the old trigger. The dev database ran the edited one | None needed unless another database ran `e2e3d5d` |

Known and listed in `docs/KNOWN_GAPS.md`, not counted: G-141 to G-147.

Seen once: the first admin login on the throwaway stack exceeded a 5-second client timeout while the
test suite was running on the same machine. Later logins took 0.55 to 1.16 seconds, including the
first after a restart.

## Security pass

- A01: every new admin route requires a superuser; a user token gets 401. `PATCH /profile` cannot set
  `plan`. Usage is read only for the signed-in user.
- A03: user search uses escaped, parameterised `LIKE`; null bytes are refused.
- A04: the competitor cap holds under concurrent requests (row lock); run counts are atomic.
- A07: disabled accounts are refused by password, Google, refresh and email verification.
- A09: reasons, codes and passwords are not logged; audit rows do not copy the reason.
- No secrets found in changed or untracked files.

## Requirement map

| ID | Requirement | Test that proves it | Status |
|---|---|---|---|
| AC-ADM-1 | Search and status filters | `test_list_searches_and_filters`, `test_an_account_disabled_by_hand_can_be_enabled` | Verified |
| AC-ADM-2 | Disable stops access and work | `test_disable_stops_access_and_work`, `test_google_sign_in_of_a_disabled_user_is_refused` | Verified |
| AC-ADM-3 | Disabled and waiting: not restored, erased on time | `test_disabled_and_waiting_is_not_restored_and_is_erased_on_time` | Verified |
| AC-ADM-4 | Enable allows sign-in; schedule paused | `test_enable_lets_the_user_sign_in_again` | Partly (finding 2) |
| AC-ADM-5 | Admin deletion restored or erased | `test_admin_deletion_is_restored_by_signing_in`, `..._is_erased_after_the_grace_period` | Verified |
| AC-ADM-6 | One audit row per change, none when refused | `test_repeats_are_refused_and_write_no_row`, revoke and reset tests | Verified |
| AC-ADM-7 | User token gets 401 | `test_a_user_token_is_refused` | Verified |
| AC-ADM-8 | Cost totals match | `test_costs_match_the_stored_usage` | Verified |
| AC-ADM-9 | Cancelled deletion is not erased | `test_cancelled_deletion_is_not_erased`, `test_cancelling_leaves_a_disabled_account_disabled` | Verified |
| AC-LIM-1 | Free cap of 3, more when paid | `test_free_cap_on_competitors_and_more_when_paid` | Verified |
| AC-LIM-2 | Concurrent additions add one | `test_concurrent_additions_take_one_last_place` | Verified |
| AC-LIM-3 | Over-cap account keeps competitors | `test_an_account_over_its_cap_keeps_its_competitors` | Verified |
| AC-LIM-4 | 6th free run 429, paid accepted | `test_daily_runs_follow_the_plan` | Verified |
| AC-LIM-5 | Unqueued run not counted | `test_a_run_that_cannot_be_queued_is_not_counted` | Verified (finding 1) |
| AC-LIM-6 | Usage matches | `test_usage_matches_what_was_used`, `test_usage_fails_when_the_count_cannot_be_read` | Verified |
| AC-LIM-7 | Reset allows a run | `test_an_admin_reset_lets_the_user_run_again` | Verified |
| 009 fixes | Targets on sign-in rows; no login row without a session; Google claim recorded; admin rows unblankable; research recorded with its job | `tests/integration/audit`, `tests/integration/auth/test_audit.py` | Verified |

## Commands run

- `venv/bin/pytest -q`: `1106 passed, 1 warning in 325.25s`
- `venv/bin/ruff check src tests`: `All checks passed!`
- Throwaway Postgres: `alembic upgrade head`, `downgrade a4b7c1d9e2f3`, `upgrade head`, `check`:
  `No new upgrade operations detected.`
- Throwaway stack (API, worker, Postgres, Redis, dummy keys): 34 HTTP checks of the new routes,
  `failures: 0`; `scripts/smoke.py`: `0 failure(s)`; no tracebacks and no passwords in the logs;
  containers removed.

**Process deviations this run:** the HTTP checks and smoke test used a throwaway stack, not the dev
containers. The new tests were read as written earlier in the same session.
