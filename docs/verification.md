# Verification Report

**Scope:** spec 018 (switching alerts off while keeping scheduled reports), uncommitted: `docs/specs/018-alerts-switch.md`, `src/schedule/{models,schemas,service}.py`, `src/research/repository.py`, migration `c8e0a2b4d6f9`, `tests/integration/research/test_alerts_switch.py`, the new audit test, the schedule default test, and the docs edits. The spec 017 changes also in the tree were not reviewed.
**Date:** 2026-12-25
**Blockers:** 0
**Major:** 0
**Minor:** 2
**Verdict:** PASS
**Not verified:** the `Check yourself` step (a real scan with alerts off, then a real scheduled report): it spends API credits and sends email. `scripts/smoke.py` was not run against a live app.

## Findings

| # | Severity | Location | Finding | Why it matters | Remediation |
|---|---|---|---|---|---|
| 1 | minor | `tests/integration/research/test_alerts_switch.py` | AC-ASW-11 (another user's scans and alerts untouched) has no test. The queries filter by `user_id`, which was read, not run | A later edit to `lock_waiting_scans` could cancel other users' scans unseen | Add a two-user test |
| 2 | minor | `tests/integration/research/test_alerts_switch.py` | Only the first test was seen failing before the code existed (disclosed in the build report) | The others may not fail without the change | Accepted; the behaviour tests (scan counts, cancelled status) cannot pass on the old code, since `alerts_enabled` did not exist |
| known | n/a | `tests/integration/test_database.py::test_scrape_time_keeps_its_time_zone` | Errors with `KeyError: 'Report'` when that file is run alone, and passes in the full suite. Not touched by this change; not checked against the original code | Isolation problem in the mapper registry | Open item for later |

Security pass (A01, A03, A04, A08): the route is the existing authenticated one and the user is taken from the token, never the body; `alerts_enabled` is a typed boolean, `null` is a 422; the scan cancellation filters by `user_id`; the setting changes no email or URL handling. A concurrent scan start is covered by the existing share lock on the schedule row in `list_due_for_scan`, against the exclusive lock the PATCH holds. No secrets in the changed or new files.

## Requirement map

| ID | Requirement | Test that proves it | Status |
|---|---|---|---|
| R-ASW-1, AC-ASW-1 | `alerts_enabled` defaults to true | `test_get_schedule_alerts_are_on_by_default`, `test_get_schedule_never_set_returns_paused_default_without_saving` | verified |
| R-ASW-2, AC-ASW-1, 2 | PATCH accepts it, not `null`; GET shows it | `test_update_schedule_switches_alerts_off_and_on`, `test_update_schedule_null_alerts_enabled_is_422` | verified |
| R-ASW-3, AC-ASW-3 | Scans need an active schedule and alerts on | `test_dispatch_scans_only_while_alerts_are_on` | verified |
| R-ASW-8, AC-ASW-4 | Scheduled research unaffected | `test_dispatch_keeps_scheduled_research_with_alerts_off` | verified |
| R-ASW-4, AC-ASW-5 | Off cancels waiting scans only | `test_alerts_off_cancels_waiting_scans_only` | verified |
| AC-ASW-6 | A queued scan still runs | `test_alerts_off_leaves_a_scan_already_queued_running` | verified |
| R-ASW-5, AC-ASW-7 | On again starts a new scan | `test_alerts_back_on_starts_a_scan_again` | verified |
| R-ASW-6, AC-ASW-8 | Pause and resume keep the setting | `test_pause_and_resume_keep_the_alerts_setting` | verified |
| R-ASW-7, AC-ASW-9 | Audit names the field | `test_alerts_switch_is_recorded_by_field_name` | verified |
| AC-ASW-10 | Same value skips no due run | `test_same_alerts_setting_does_not_skip_a_run_that_is_due` | verified |
| AC-ASW-11 | Other users untouched | none | not verified (finding 1) |
| R-ASW-9 | Migration with default true | temporary round-trip test: upgrade head gave `('true', 'NO')`, downgrade -1 removed the column, upgrade head restored it | verified |

## Commands run

```
venv/bin/pytest -q
1355 passed, 1 warning in 280.89s (0:04:40)

venv/bin/ruff check src tests
All checks passed!

venv/bin/ruff format --check src tests   (after formatting the audit test)
formatted

venv/bin/pytest tests/integration/test_tmp_mig_check.py -q -s   (temporary, deleted afterwards)
UP [('true', 'NO')] DOWN [] AGAIN [('true', 'NO')]
1 passed in 5.59s
```

Process deviations this run: wrote and deleted a temporary test file (`tests/integration/test_tmp_mig_check.py`) to run the migration, in addition to `docs/verification.md`.
