# Verification Report

**Scope:** uncommitted changes: disabled, unverified accounts (register, resend code, verify email),
their test and spec wording
**Date:** 2026-12-19
**Blockers:** 0
**Major:** 0
**Minor:** 0
**Verdict:** PASS
**Not verified:** dependency audit (`pip-audit` not installed).

## Findings

None in this change. Both findings of the previous report are fixed.

Still open from the report on specs 010 and 011:

- No test for a partial queue failure in "run now" (R-LIM-4).
- "Schedule paused" is asserted after disable, not after enable (AC-ADM-4).
- A hand-disabled account that is waiting to be erased becomes active when the deletion is
  cancelled.
- The audit log migration was edited after its commit (not pushed).

## Security pass

- A01, A07: a disabled account can no longer be re-registered, sent a verification code or marked
  verified, however it was disabled.
- Register answers 409 as it does for any existing account, so it does not reveal the disable.
- No secrets found in changed files; no passwords or tracebacks in the logs.

## Requirement map

| ID | Requirement | Test that proves it | Status |
|---|---|---|---|
| R-ADM-2 | No re-registration or code for a disabled account, and nothing changes | `test_a_disabled_unverified_account_cannot_be_changed` (both ways of disabling) | Verified |

## Commands run

- `venv/bin/pytest -q`: `1111 passed, 1 warning in 301.90s`
- `venv/bin/ruff check src tests`: `All checks passed!`
- Throwaway stack (API, worker, Postgres, Redis, dummy keys): 5 checks of the fixed behaviour,
  `failures: 0`; `scripts/smoke.py`: `0 failure(s)`; containers removed. No migration in this change.

**Process deviations this run:** HTTP checks used a throwaway stack, not the dev containers.
