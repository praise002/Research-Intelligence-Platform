# Verification Report

**Scope:** spec 012 (integer keys inside, UUIDs outside) and the admin feature story, run before they
were committed
**Date:** 2026-12-19
**Blockers:** 0
**Major:** 0
**Minor:** 4
**Verdict:** PASS
**Not verified:** dependency audit (`pip-audit` not installed); Neon, Vercel and real model or search
calls (dummy keys); the migration on a large database.

## Findings

| # | Severity | Location | Finding | Why it matters | Remediation |
|---|---|---|---|---|---|
| 1 | minor | `tests/integration/test_internal_ids.py` | AC-KEY-2 is tested on the main read routes, not every response in the suite | A new route could leak an integer unnoticed, though response schemas are typed `UUID` | Add new read routes to the test |
| 2 | minor | tests | AC-KEY-3 was shown by a one-off run (old code, upgrade, new code); no automated test replays an old token or job | It cannot regress once every database is migrated | None needed after hosting |
| 3 | minor | `src/db/keys.py` | A parent's UUID is read by a subquery for each row loaded | Some cost on long lists; not measured | Measure with real data (G-149) |
| 4 | minor | `scripts/capture_golden.py` | No test runs it; it was looking up by the old id until this change fixed it | A script can break silently | A smoke test for the scripts |

Still open from earlier reports:

- No test for a partial queue failure in "run now" (R-LIM-4).
- "Schedule paused" is asserted after disable, not after enable (AC-ADM-4).
- A hand-disabled account that is waiting to be erased becomes active when the deletion is
  cancelled.
- The audit log migration was edited after its commit (not pushed).

## Security pass

- A01: ownership is still checked, now on the integer key; another user's UUID is 404 and an integer
  is 422.
- A02, A09: no secrets in changed or new files. Logs carry UUIDs. The only integers seen under `_id`
  in the API logs were the query strings of the refused probes.
- A07: tokens still carry the UUID; tokens issued before the upgrade work and a disabled user's is
  refused.
- A08: the old migrations are unchanged; the new one upgrades and downgrades with data.

## Requirement map

| ID | Requirement | Test that proves it | Status |
|---|---|---|---|
| R-KEY-1 | No integer key leaves the database | `test_user_responses_hold_only_uuids`, `test_admin_responses_hold_only_uuids`, `test_tokens_and_queued_jobs_carry_uuids`; log scan | Verified |
| R-KEY-2 | An integer where a UUID is expected is 422 | `test_an_integer_key_in_a_url_returns_422`, `test_an_integer_key_in_a_body_or_admin_url_returns_422` | Verified |
| R-KEY-3, R-KEY-4 | The migration keeps everything and can be reversed | `test_integer_keys_keep_rows_links_and_uuids_and_can_be_undone` | Verified |
| R-KEY-5 | Audit logs refuse changes afterwards | the same test | Verified |
| R-KEY-6 | Ownership, cascades, erasure, export, retention unchanged | the existing suite (`tests/integration/privacy/`, ownership tests) | Verified |
| AC-KEY-1 | Upgrade and downgrade with a row in every table | the migration test | Verified |
| AC-KEY-2 | Every response id is a UUID | the two response tests; 101 ids over HTTP | Verified, see finding 1 |
| AC-KEY-3 | Earlier tokens and queued jobs still work | the live upgrade below | Verified by hand, see finding 2 |
| AC-KEY-4 | `alembic check` clean; audit rows fixed | `tests/integration/test_database.py`, the migration test | Verified |
| AC-KEY-5 | Requests and responses unchanged | the suite; tests changed only which key they pass in | Verified |

## Commands run

- `venv/bin/pytest -q`: `1121 passed, 1 warning in 271.90s (0:04:31)`
- `venv/bin/ruff check src tests`: `All checks passed!` (also `scripts`, and `ruff format --check`)
- Throwaway stack, on the previous commit: registered a user, added a competitor, requested research
  with no worker running and created a superuser. Then upgraded, started the new API and a worker:
  the queued discovery and research job ran (the model calls failed on dummy keys, as expected), and
  the old user, refresh and admin tokens worked.
- About 50 HTTP calls on user and admin routes: all as expected (competitor deletion answers 204).
  Erasure cleanup left no user or job and no email in the audit log.
- `scripts/smoke.py`: `0 failure(s)`
- `alembic check`: `No new upgrade operations detected.`; downgrade and upgrade again succeeded.
- API and worker logs: no tracebacks or database errors.
