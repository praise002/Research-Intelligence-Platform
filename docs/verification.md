# Verification Report

**Scope:** all uncommitted changes on `stabilise-001`: spec 006 (slices 006.1-006.5), the follow-up on
pause (D42, D43) and the related document updates. Earlier specs were run through the test suite but
not re-audited, except where this change touches them
**Date:** 2026-11-29
**Blockers:** 0
**Major:** 0
**Minor:** 2
**Verdict:** PASS
**Not verified:** a real scheduled run, scan or alert email; the judgement of the real model; real
QStash, including the dispatch timer; a tick of the development worker's own 5-minute timer observed
for this run; Vercel, Neon and Upstash; CI on GitHub; a dependency audit (`pip-audit` is not
installed); the `Check yourself` step of each slice

The tests, code and fixes were written in the same session as this check, so this is not an
independent review. This is the pre-commit run, after the first run's findings were fixed: the source
changes were read again, and the tests added for the fixes were seen to fail before them. Older tests
of this spec were not re-opened.

## Findings

| # | Severity | Location | Finding | Why it matters | Remediation |
|---|---|---|---|---|---|
| 1 | minor | `docs/features/05-schedules-alerts.md` step 3, decision D41 | Both say a source unchanged since the last report is not judged. Since the fix for first-run finding 2, that holds only for a source not yet recorded: research no longer updates one a scan recorded earlier (read) | After a report reads a changed page, the next scan still asks the model about it, relying on it to see that the report covers the change | Say "unchanged since it was last recorded", or let research update records only when it read the page afresh |
| 2 | minor | `src/agent/changes.py` `LINK`, `DOMAIN` | Their repeats are unbounded. A 10,000-character summary of repeated `a.` took 1.8 seconds | A model made to write such text would stall that worker briefly; output is capped by `MAX_TOKENS_CHANGES` | Cut the summary before matching, or bound the repeats |

## First run's findings

All were fixed on 2026-11-29.

| # | Severity | Finding | Fix | Proof |
|---|---|---|---|---|
| 1 | major | A source address over about 2,700 bytes made saving a report or scan fail | `ScanSource` is keyed on a hash of the address (migration `b3f7c1e9d8a4`) | `test_research_with_a_very_long_address_saves_its_report`, `test_scan_source_with_a_very_long_address_is_remembered` |
| 2 | major | Research reading a cached page replaced a scan's newer fingerprint, so one change could alert twice | Research only adds fingerprints that are missing | `test_scan_after_research_read_a_cached_page_alerts_only_once` |
| 3 | minor | One schedule that raised stopped the whole timer | Each schedule and each scan is started on its own; a failure is logged and the rest continue | `test_dispatch_schedule_that_cannot_start_blocks_no_other`, `test_dispatch_competitor_that_cannot_be_scanned_blocks_no_other` |
| 4 | minor | Bare domains and email addresses stayed linkable in alert text | Addresses with a scheme or `www.` are removed; other domain names are written with `[.]` | `test_accepted_changes_leave_nothing_to_click`, `test_accepted_changes_keep_numbers_and_short_forms` |
| 5 | minor | Timer settings accepted 0 | Four settings require at least 1 | `test_settings_timer_values_must_be_at_least_one` |
| 6 | minor | Three pieces of wiring and concurrency had no test | Tests added; they passed without code changes | `test_alert_delivery_message_reaches_the_service`, `test_live_clients_give_scans_uncached_search_and_pages`, `test_deliver_at_the_same_moment_sends_one_email` |
| 7 | minor | The feature plan said alerts and schedules were only models | Row updated | read |

## Requirement map

| ID | Requirement | Test that proves it | Status |
|---|---|---|---|
| R-SCH-1 | One schedule a user, with its settings | `schedule/test_schedule.py` (save, pause, defaults, concurrent first changes) | verified |
| R-SCH-2 | A timer starts due users' jobs once, in staggered groups | `research/test_scheduled.py`, signed endpoint and Celery entry tests | verified for the code; the production QStash schedule does not exist (G-56) |
| R-SCH-3 | Run now starts one job per competitor | `schedule/test_run_now.py` | verified |
| R-SCH-4 | Scans compare new sources with the last report, cheap model, no report | `research/test_scan.py`, `unit/agent/test_changes.py` | verified with a stand-in model |
| R-SCH-5 | Only important changes alert and email, once each | `research/test_scan.py`, `reports/test_alert_delivery.py` | partly verified: one email an alert, and the finding 2 repeat is fixed. "Important", and not repeating a reworded change, depend on the real model (G-64, G-69) |
| R-SCH-6 | Users list and read their own alerts | `alerts/test_alerts.py` | verified |
| AC-SCH-1 | Invalid zone and weekday on daily are 422 | `test_update_schedule_invalid_timezone_returns_422`, `..._weekday_with_daily_...`, `..._weekday_on_saved_daily_...`; also over HTTP | verified |
| AC-SCH-2 | A due schedule runs exactly once, across daylight saving | `unit/schedule/test_next_run.py` (a year in three zones), `test_dispatch_every_tick_across_clock_change_runs_once_a_day`, `..._repeated_...`, `..._at_the_same_moment_...` | verified |
| AC-SCH-3 | Paused schedules start nothing | `test_dispatch_paused_schedule_starts_nothing`, `research/test_pause.py` | verified |
| AC-SCH-4 | Jobs spaced by group size and interval | `test_dispatch_staggers_jobs_by_group_size_and_interval`, `..._across_users_and_ticks` | verified |
| AC-SCH-5 | A price change creates one alert, an unchanged page none | `test_scan_price_change_creates_one_alert`, `test_scan_unchanged_page_...` | verified, also with a research run between scans |
| AC-SCH-6 | Alerts paginated; another's is 404 | `test_list_alerts_pages_through_every_alert_once`, `test_get_alert_not_own_returns_404` | verified |
| 006.5 | The story names only things that exist | Script over links, routes, settings, fields, error codes and classes, re-run after the fixes | verified |
| D36-D39 | Defaults, once a day, run now, dispatch | The schedule and scheduled-run tests above | verified |
| D40, D41 | Who is scanned and how | `test_dispatch_skips_competitors_not_to_be_scanned`, scan tests | verified with stand-ins |
| D42 | Scans use the Firecrawl backup | `src/research/clients.py` passes the real extractor, which has the backup (read) | read only |
| D43 | Pause cancels waiting jobs | `research/test_pause.py` | verified |

## Security (OWASP categories touched)

| Category | Result |
|---|---|
| A01 Access control | Schedules are read and changed only for the signed-in user; another user's alert is 404; the new job routes refuse unsigned calls |
| A02, secrets | Pattern scan of changed and untracked files (skill folders excluded): no hits. `.env` is ignored |
| A03 Injection | Database values are bound. Alert email text is escaped and its addresses are removed or broken up. Fetched text stays inside prompt tags |
| A04 Insecure design | Once-a-day and run-now limits hold in tests. Concurrent dispatch and pause gave no errors in a probe. Cost per competitor is unbounded (G-59, G-66) |
| A05 Misconfiguration | Timer settings require at least 1 |
| A06 Components | `pip check` finds no broken requirements; no vulnerability audit |
| A08 Integrity | Model output is validated. Five new migrations: upgrade, downgrade of all five, upgrade and `alembic check` pass on an empty database |
| A09 Logging | New log lines carry IDs and counts; delivery failures log only the error type |
| A10 SSRF | Scans fetch through the existing extractor and its address checks |

## Known, not counted

- No production timer for dispatch or sweep (G-42, G-56); free QStash limits (G-57, G-74).
- Nothing real has run (G-54, G-64, G-75); alerts are not fact-checked (G-67); first scans, changing
  pages, long pages and the 5-alert limit (G-68 to G-71).
- Firecrawl use by scans accepted (G-65, D42). Unbounded cost (G-59, G-66).
- From spec 004: stuck research jobs are not swept (G-36) and related items.
- Not part of this change: untracked skill folders under `.agents/skills/` and `.claude/skills/`.

## Commands run

Pre-commit run.

`venv/bin/pytest -q` (last line):

```
805 passed in 84.07s (0:01:24)
```

`venv/bin/ruff check src tests` and `venv/bin/ruff format src tests scripts --check`:

```
All checks passed!
222 files already formatted
```

`venv/bin/pip check`:

```
No broken requirements found.
```

Migrations on a throwaway database:

```
alembic upgrade head          ... a9d5e3b7c2f4 -> b3f7c1e9d8a4
alembic downgrade d5f9b2c6a1e8 ... e6a1c3f8b5d2 -> d5f9b2c6a1e8
alembic upgrade head          ... a9d5e3b7c2f4 -> b3f7c1e9d8a4
alembic check                 No new upgrade operations detected.
```

`scripts/smoke.py` against the local app, without research: exit 0, 34 checks `OK`, none failed.
`GET /schedule` and `GET /alerts` answered 401 without a token and 200 with one. A pattern scan of
changed and untracked files (skill folders excluded) found no secrets.

Run after the fixes, with no code change since: `pip check`, the migration round trip, one timer tick
through the development worker and the story check, all passing.

Before the fixes, `venv/bin/pytest -q` passed with 787 tests, and the schedule and alert routes were
also exercised over HTTP as a user with no competitors.

Probes, run in a throwaway copy of the project against test containers:

| Probe | Before | After |
|---|---|---|
| Research with a 4,000-character source address | Save failed, no report | Completed, 1 report |
| Scan, research from a cached page, scan | 2 alerts for one change | 1 alert |
| One unusable time zone before a healthy schedule | Nothing queued | The healthy one queued |
| Alert text with a bare domain and an email address | Both kept | Written with `[.]` |
| Group size 0 | Accepted, loop did not return | Refused |
| 5 rounds of 4 dispatches against 8 pauses at once | No errors, no job left waiting | The same |
