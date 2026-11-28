# Verification Report

**Scope:** all uncommitted changes (spec 004, slices 004.1-004.5). Earlier specs were run through the test suite but not re-audited
**Date:** 2026-11-29
**Blockers:** 0
**Major:** 0 open (1 found and fixed)
**Minor:** 8
**Verdict:** PASS
**Not verified:** real QStash (publishing, signatures, retry timing); Vercel, Neon and Upstash; CI on GitHub; a dependency audit (no tool installed)

The tests were written in the same session as the code, so this is not an independent review.

## Fixed in this run

Finding 1 was fixed at the user's request: a failed save now counts as a failed attempt, and unpaired
surrogates are removed from saved state as NUL is. Both tests failed first:
`test_run_step_that_cannot_be_saved_fails_the_job_after_its_attempts` and
`test_state_to_json_drops_characters_the_database_refuses`. No real paid run was made after the fix.

## Findings

Findings as first reported; 1 is fixed.

| # | Severity | Location | Finding | Why it matters | Remediation |
|---|---|---|---|---|---|
| 1 | major | `research/runner.py` `run_step` (save after a step) | An error while saving a finished step is not recorded: the lease stays, later deliveries are told it is busy, and the queue's deliveries run out. Reproduced with text the database refuses (a lone surrogate from a fake model): after 6 deliveries the job is still `running`, 3 attempts used | AC-JOB-5: a step that keeps failing must mark the job failed. The user sees a job running for ever, and each attempt pays for the model calls | Handle a failed save like a failed step (release the lease, fail on the last attempt); clean unstorable characters as NUL is cleaned |
| 2 | minor | `providers/qstash_client.py` | Not confirmed that QStash honours `Retry-After` when `Upstash-Retry-Delay` is also set. If not, retries during another delivery's 300-second lease are used up in about 3 minutes | A job could stay `running` in production | Confirm against real QStash before hosting (007.7) |
| 3 | minor | `research/runner.py`, `research/service.py` | Nothing sweeps jobs left pending or running when the queue gives up, or a process dies between saving a job and queuing it | Rare stuck jobs | Add a sweep with scheduled jobs (006) or operations (007) |
| 4 | minor | `research/dedup.py` | A retried gather step compares with vectors kept by the failed attempt, so a source can be dropped as a repeat of one the retry did not collect (read) | Rarely one source fewer | Clear the run's vectors when a step is retried |
| 5 | minor | `jobs/dependencies.py` | No test builds the real dispatcher behind the signed endpoints, or chooses the QStash queue | Wiring errors would show only in production | Add one end-to-end signed-call test |
| 6 | minor | `research/service.py` `trigger` | A run is counted before the job is saved and queued, so a failed request still uses one | A user can lose runs during an outage | Give the run back on failure |
| 7 | minor | `competitors/service.py` | A failed discovery cannot be requested again, and research asked for during discovery starts without saved pages | Delete and re-add is the only retry | Add a rediscover route |
| 8 | minor | `docs/DESIGN_SPEC.md` last line | A shell command has been appended to the document (not part of spec 004) | Stray text | Remove it |
| 9 | minor | `compose.yaml` worker | The development worker runs as root and does not reload on code changes | Local only | Set a user; documented restart |

Known and unchanged: unused large packages against Vercel's size limit (007.5); relevance of sources (007.3; the real run included a careers page and an unrelated company).

## Security (OWASP categories touched)

| Category | Result |
|---|---|
| A01 Access control | Another user's competitor and job are 404; job endpoints refuse unsigned and forged calls (tests and HTTP probe) |
| A02, secrets | Pattern scan of changed and untracked files: three hits, all dummy connection strings in `tests/unit/test_settings.py` (lines 17, 28, 36) |
| A04 Insecure design | Daily limit holds under 15 concurrent calls; one report per job (unique constraint and lease) |
| A05 Misconfiguration | Production refuses Celery and refuses to start without QStash values |
| A07, signatures | HS256 only; issuer, expiry, address and body checked; no keys means every call is refused |
| A08 Migrations | Two new migrations; upgrade, downgrade twice, upgrade again and `alembic check` pass on an empty database |
| A09 Logging | No tokens logged. Local environment still logs SQL values, including report text (existing) |
| A10 SSRF | Discovery moved to a job and keeps the safe transports; the address is still checked in the request |

## Requirement map

| ID | Requirement | Test that proves it | Status |
|---|---|---|---|
| AC-JOB-1 | 202 with job ID; another's competitor 404 | `test_trigger_owned_competitor_returns_pending_job`, `test_trigger_competitor_not_owned_returns_404_and_costs_nothing` | verified |
| AC-JOB-2 | Limit gives 429, also concurrently | `test_trigger_after_daily_limit_returns_429`, `test_trigger_concurrent_calls_stop_at_daily_limit` | verified |
| AC-JOB-3 | Bad or missing signature is 401, runs nothing | `test_job_endpoint_bad_signature_returns_401_and_runs_nothing`, `..._without_signing_keys_refuses_every_call` | verified with self-made signatures |
| AC-JOB-4 | Delivering a step twice creates one report | `test_run_step_every_delivery_repeated_creates_one_report`, `test_run_step_delivered_twice_at_once_runs_once` | verified |
| AC-JOB-5 | A step that keeps failing marks the job failed | `test_run_step_that_keeps_failing_fails_the_job_after_its_attempts`, `test_run_step_that_cannot_be_saved_fails_the_job_after_its_attempts` | verified |
| AC-JOB-6 | Adding returns without waiting for discovery | `test_add_competitor_queues_discovery_and_does_not_wait` | verified |
| AC-JOB-7 | A full run works locally through Celery | `test_celery_worker_runs_a_job_to_its_report`; one real run: 123s, 8 messages, one report | verified |
| R-JOB-4 | Steps finish within 300s | `test_run_step_over_its_time_limit_is_a_failed_attempt`; longest real step about 31s | verified locally |
| R-JOB-6 | Status moves and can be read | `test_run_step_whole_job_saves_one_report`, `test_list_jobs_returns_only_own_newest_first` | verified |
| AC-STB-14 (revised) | No Tavily or Apify; Celery only for development | `test_no_references_to_removed_services`, `test_celery_is_not_needed_in_production` | verified |

## Commands run

After the fix:

```
$ venv/bin/pytest -q
552 passed in 52.01s

$ bash scripts/lint.sh
All checks passed!
179 files already formatted
```

Before the fix:

```
$ venv/bin/pytest -q
........................................................................ [ 78%]
........................................................................ [ 91%]
...............................................                          [100%]
551 passed in 82.87s (0:01:22)

$ venv/bin/ruff check src tests
All checks passed!

$ bash scripts/lint.sh
All checks passed!
179 files already formatted

$ BASE_URL=http://localhost:8020 venv/bin/python scripts/smoke.py   # without SMOKE_RESEARCH
0 failure(s)   (19 checks)

HTTP probe, two users
other user trigger 404 not_found
anonymous trigger 401
anonymous jobs 401
bad id 422
forged discovery 401
other user's real job 404
cleanup 204

Real run (approved, spends credits), through the local worker
discovery ready 10
trigger 202
finished completed after 123s
8 steps, one rewrite, 15 sources, about $0.066 in model calls, 1 report, no checkpoint left
```
