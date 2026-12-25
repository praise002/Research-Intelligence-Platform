# Verification Report

**Scope:** Spec 019 (restored flag), slice 019.1, and the uncommitted changes (src/auth, tests/integration/auth, docs). Slice 019.2 (docs) is not built and not in scope.
**Date:** 2026-12-25
**Blockers:** 0
**Major:** 0
**Minor:** 3
**Verdict:** PASS
**Not verified:** `scripts/smoke.py` does not exist, and the app was not exercised over HTTP outside the test client. Real Google sign-in has never been run (known, G-130).

## Findings

| # | Severity | Location | Finding | Why it matters | Remediation |
|---|---|---|---|---|---|
| 1 | minor | `tests/integration/auth/test_restored_flag.py` | AC-RST-8 names `/admin/auth/login` but the test only checks `token/refresh` and `change-password`. Admin login still returns `TokenPairData` in code; nothing tests it | A later change to the shared schema could add the field to admin login unnoticed | Add one admin-login assertion |
| 2 | minor | spec R-RST-4 | "Nothing stores the flag after the answer" has no test of its own. It holds because `pop_login_code` uses `GETDEL` and the flag lives only in that value; the existing double-exchange test covers the one-time use | Weak proof of a stated requirement | Accept, or assert the Redis key is gone after exchange |
| 3 | minor | `tests/integration/auth/test_restored_flag.py:1` | Fixtures are imported from `test_password.py` with a file-wide `noqa: F811`. Couples two test files | A rename in `test_password.py` breaks this file | Move the shared fixtures to `tests/integration/auth/conftest.py` when next touched |

Known, not counted: G-130 (no real Google sign-in or code email tried); G-133 (every request reads Redis).
Security pass (A01, A02, A07, A09): admin-disabled and past-grace accounts are still refused with no tokens (tested); the flag is not in the redirect URL (tested); tokens and the flag are not logged (`cancel_deletion` logs the user uuid only); no secrets in changed or untracked files; old in-flight login codes without the field read as `false`.

## Requirement map

| ID | Requirement | Test that proves it | Status |
|---|---|---|---|
| R-RST-1 / AC-RST-9 | `SignInData` on login, verify-email, exchange; refresh and change-password keep `TokenPairData` | `test_openapi_shows_restored_on_the_three_sign_in_routes`, `test_refresh_and_change_password_have_no_restored_field` | verified |
| R-RST-2 / AC-RST-1 | true only when this sign-in cleared a deletion | `test_login_of_an_account_waiting_to_be_erased_says_restored` (also checks the account works) | verified |
| AC-RST-2 | normal login is false | `test_login_of_a_normal_account_is_not_restored` | verified |
| AC-RST-3 | grace over, or admin-disabled: refused, no tokens | `test_login_after_the_grace_period_is_refused_without_tokens`, `test_login_of_an_account_an_admin_disabled_is_refused` | verified |
| R-RST-3 / AC-RST-4 | Google: redirect has no flag; exchange returns true | `test_google_exchange_says_restored_and_the_redirect_does_not` | verified |
| AC-RST-5 | Google normal and new: false | `test_google_exchange_of_a_normal_account_is_not_restored[False/True]` | verified |
| AC-RST-6 | verify-email false normally, true when it cleared a deletion | `test_verify_email_is_not_restored_for_an_ordinary_verification`, `test_verify_email_says_restored_when_it_cleared_a_deletion` | verified |
| AC-RST-7 | a code works once | `test_exchanging_a_code_twice_is_still_refused` | verified |
| R-RST-4 | flag not kept after the answer | covered indirectly by AC-RST-7 | weak (finding 2) |
| R-RST-5 | status codes, error codes, tokens unchanged | the existing auth, google and token suites, all passing; one existing audit test adjusted to skip the boolean | verified |
| R-RST-6 / AC-RST-8 | admin login and other routes unchanged | refresh and change-password tested; admin login not tested | partly (finding 1) |

## Commands run

```
$ venv/bin/pytest -q
1367 passed, 1 warning in 377.90s (0:06:17)

$ venv/bin/ruff check src tests
All checks passed!

$ venv/bin/ruff format --check src tests
325 files already formatted
```
