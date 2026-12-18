# Verification Report

**Scope:** all uncommitted changes on `stabilise-001`: spec 007 (slices 007.1 to 007.4 and 007.6) and
spec 008 (password sign-in, admin accounts, identity gaps)
**Date:** 2026-12-19
**Blockers:** 0
**Major:** 1
**Minor:** 6
**Verdict:** PASS
**Not verified:** real Google sign-in; a real code, report, alert or cost email; a new evaluation run
(AC-OPS-3 rests on the run of 2026-11-29 recorded in the checklist); real Sentry, LangSmith and QStash;
AC-OPS-7 (CI and preview deployment, slices 007.5 and 007.7); a dependency audit (`pip-audit` is not
installed); the `Check yourself` steps

The code, tests and this check come from the same working sessions, so it is not an independent
review. Spec 007 tests were judged from their names and assertion lines, not read in full. Spec 008
tests were written with the code, not seen failing first.

## Findings

| # | Severity | Location | Finding | Why it matters | Remediation |
|---|---|---|---|---|---|
| 1 | major | `src/auth/password_service.py` `register` | If someone registers your address first and you register while no new code can be sent (within 2 minutes, or after 4 sends in an hour), the code in your inbox still verifies their password. Entering it activates an account they can sign in to. A later registration by them can also send you a code for their password | Account pre-hijacking. It needs timing and you entering the code; a password reset removes their access | Require the password in `verify-email` and check it against the stored hash. It changes R-AUTH-2 and the API, so it needs approval |
| 2 | minor | `tests/integration/auth/` | No test for: a Google user setting a password (R-AUTH-13), a code expiring, or the rate limits on user register, login and code routes (R-AUTH-9) | A later change could break them unnoticed | Add the three tests |
| 3 | minor | `scripts/create_superuser.py` | No automated test of the script; the service behind it is tested | Argument handling could break | Add a test |
| 4 | minor | `src/admin/auth_service.py` | A deactivated admin cannot be reactivated, and the email cannot be reused | Needs database access | Add `--reactivate` |
| 5 | minor | `src/auth/redis.py` `_VERIFY_CODE` | Five wrong guesses lock an address's codes for an hour, and anyone can make them | Someone can delay another person's sign-up or reset | Lock per address and caller, or shorten |
| 6 | minor | `docs/specs/007-operate.md` AC-OPS-1 | Says a non-admin gets 403; since spec 008 a user token gets 401 | The specs disagree | Reword AC-OPS-1 |
| 7 | minor | `scripts/smoke.py` | Expected 403 for a user on the review list (found and fixed in this run) | The smoke test failed | Fixed |

## Requirement map

Test files are under `tests/`.

| ID | Proof | Status |
|---|---|---|
| AC-AUTH-1 | `integration/auth/test_password.py` register, verify, login, unverified refusal; HTTP run | verified |
| AC-AUTH-2 | same file: five wrong codes, code works once | verified, except expiry (finding 2) |
| AC-AUTH-3 | same file: reset ends sessions, token works once; HTTP run | verified |
| AC-AUTH-4 | same file: identical answers | verified |
| AC-AUTH-5 | same file: weak passwords | verified |
| AC-AUTH-6 | `integration/auth/test_identity_gaps.py` | verified with a stand-in for Google |
| AC-ADM-1, 2 | `integration/admin/test_admin_auth.py`; HTTP run | verified |
| AC-IDN-1, 2 | `test_identity_gaps.py`: logout cancels the access token, four concurrent sign-ins | verified |
| R-AUTH-9 | admin login limit only | partly (finding 2) |
| R-AUTH-13 | none | not verified |
| AC-OPS-1 | `integration/admin/test_job_logs.py`, `test_review.py` | verified, as 401 (finding 6) |
| AC-OPS-2 | `integration/ops/test_correlation.py` | verified offline |
| AC-OPS-3 | `unit/test_evals.py`; earlier real run | not re-run |
| AC-OPS-4 | `integration/ops/test_budget_alert.py` | verified with a stand-in for mail |
| AC-OPS-5 | `integration/privacy/test_retention.py` | verified |
| AC-OPS-6 | `integration/privacy/test_export.py`, `test_deletion.py` | verified |
| AC-OPS-7 | none | known, open |

## Commands run

```
venv/bin/pytest -q
994 passed, 1 warning in 234.50s (0:03:54)

venv/bin/ruff check src tests            All checks passed!
venv/bin/ruff check scripts migrations   All checks passed!
```

- Migration: up, down and up on a throwaway database; then applied to the local development database
  (`d1f8b3a6c5e2` to `a4b7c1d9e2f3`) after a backup.
- `scripts/smoke.py` with the API and worker: 0 failures (research not included).
- Over HTTP with mail pointed at a dead port: register, verify, login, logout, forgot, reset, change,
  admin login, logs, review list, refresh, logout, and the Google failure redirect answered as
  expected. No tracebacks and neither test password in the logs.
- Secret search over changed and untracked files: hits only on placeholders (`.env.example:23`,
  `tests/integration/ops/test_failures.py:40,65`).
