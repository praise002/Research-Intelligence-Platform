# Verification Report

**Scope:** the uncommitted change on `stabilise-001`: `verify-email` now needs the registration
password (fix for the previous run's major finding), with its documents. Findings still open from the
previous run, on commit `c43001c`, are carried over and were not re-audited
**Date:** 2026-12-19
**Blockers:** 0
**Major:** 0
**Minor:** 6
**Verdict:** PASS
**Not verified:** real Google sign-in; a real code, report, alert or cost email; a new evaluation run;
real Sentry, LangSmith and QStash; CI and a preview deployment; a dependency audit (`pip-audit` is not
installed)

Written and checked in the same session, so this is not an independent review.

## Findings

| # | Severity | Location | Finding | Why it matters | Remediation |
|---|---|---|---|---|---|
| 2 | minor | `tests/integration/auth/` | No test for: a Google user setting a password (R-AUTH-13), a code expiring, or the rate limits on user register, login and code routes (R-AUTH-9) | A later change could break them unnoticed | Add the three tests |
| 3 | minor | `scripts/create_superuser.py` | No automated test of the script; the service behind it is tested | Argument handling could break | Add a test |
| 4 | minor | `src/admin/auth_service.py` | A deactivated admin cannot be reactivated, and the email cannot be reused | Needs database access | Add `--reactivate` |
| 5 | minor | `src/auth/redis.py` `_VERIFY_CODE` | Five wrong guesses lock an address's codes for an hour. Anyone can make them on a reset code; on a sign-up code only someone who knows the registration password | Someone can delay another person's sign-up or reset | Lock per address and caller, or shorten |
| 6 | minor | `docs/specs/007-operate.md` AC-OPS-1 | Says a non-admin gets 403; since spec 008 a user token gets 401 | The specs disagree | Reword AC-OPS-1 |
| 8 | minor | `src/auth/exceptions.py` `InvalidCode` | A wrong password on `verify-email` answers "This code is invalid or has expired" | A person may not guess that the password is wrong; registering again recovers | Name the password in the message for this route |

Previous finding 1 (account pre-hijacking) is fixed: the new test failed before the change (200 where
400 is expected) and passes now.

## Requirement map

Test files are under `tests/`.

| ID | Proof | Status |
|---|---|---|
| AC-AUTH-1 | `integration/auth/test_password.py` register, verify, login, unverified refusal; HTTP run | verified |
| AC-AUTH-2 | same file: five wrong codes, code works once, wrong password does not count | verified, except expiry (finding 2) |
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
996 passed, 1 warning in 155.10s (0:02:35)

venv/bin/ruff check src tests
All checks passed!
```

- Over HTTP with mail pointed at a dead port: a stranger and the owner register one address; the
  owner's code with the owner's password is refused (400), a request without a password is 422,
  registering again and verifying succeeds, and the stranger's password then fails (401). No
  tracebacks and neither password in the logs.
- `scripts/smoke.py` with the API and worker: 0 failures (research not included).
- Secret search over changed and untracked files: no hits.
