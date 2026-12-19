# Verification Report

**Scope:** uncommitted changes: three fixes for disabled accounts (spec 010), their tests and spec
wording
**Date:** 2026-12-19
**Blockers:** 0
**Major:** 0
**Minor:** 2
**Verdict:** PASS
**Not verified:** the Google sign-in fix over HTTP (no real Google account; covered at service
level); dependency audit (`pip-audit` not installed).

## Findings

| # | Severity | Location | Finding | Why it matters | Remediation |
|---|---|---|---|---|---|
| 1 | minor | `src/auth/password_service.py` `register`, `resend_code` | A disabled account that never verified its email can still be re-registered or sent a code; verification is then refused | A disabled account is still writable | Treat it as `forgot` does |
| 2 | minor | `src/auth/password_service.py` `verify_email` | It checks `disabled_at` only, so an unverified account disabled by editing the database is marked verified before being refused | Only for database-edited accounts | Use `User.is_disabled` |

Still open from the previous report (spec 010 and 011):

- No test for a partial queue failure in "run now" (R-LIM-4).
- "Schedule paused" is asserted after disable, not after enable (AC-ADM-4).
- A hand-disabled account that is waiting to be erased becomes active when the deletion is
  cancelled.
- The audit log migration was edited after its commit (not pushed).

## Security pass

- A01, A07: a disabled account can no longer request, check or use a password reset; Google sign-in
  refuses it before linking or removing anything; enabling ends leftover sessions, and a Redis
  failure there leaves the account disabled.
- Forgot-password answers the same for disabled and unknown addresses.
- No secrets found in changed files; no passwords or tracebacks in the logs.

## Requirement map

| ID | Requirement | Test that proves it | Status |
|---|---|---|---|
| R-ADM-2 | No password reset for a disabled user | `test_a_disabled_user_cannot_reset_their_password` | Verified |
| R-ADM-2 | A refused Google sign-in changes nothing | `test_google_sign_in_changes_nothing_on_a_disabled_account` | Verified |
| R-ADM-3 | Enabling ends leftover sessions | `test_enable_ends_a_session_left_over` | Verified |

## Commands run

- `venv/bin/pytest -q`: `1109 passed, 1 warning in 329.54s`
- `venv/bin/ruff check src tests`: `All checks passed!`
- Throwaway stack (API, worker, Postgres, Redis, dummy keys): 9 checks of the fixed behaviour,
  `failures: 0`; `scripts/smoke.py`: `0 failure(s)`; containers removed. No migration in this change.

**Process deviations this run:** HTTP checks used a throwaway stack, not the dev containers.
