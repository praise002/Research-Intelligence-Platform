# Schedules and run now

| | |
|---|---|
| **Status** | **Built, retrospective plan written 2026-11-29 for review. [Verified](../verification.md) once, fixes in progress, not committed, no real scheduled run** |
| **Source** | Spec [006](../specs/006-schedules-alerts.md) (R-SCH-1 to 3) |
| **Story** | [features/05-schedules-alerts.md](../features/05-schedules-alerts.md) |
| **Goal** | Research runs daily or weekly without being asked |
| **Depends on** | [04-research-jobs](04-research-jobs.md), [05-reports](05-reports.md) |
| **Not in this step** | A schedule per competitor, several schedules, showing the next run (G-62) |

## How it works

1. One schedule per user: daily or weekly, weekday, HH:MM and a time zone. It is paused until activated.
2. A timer every 5 minutes locks each due schedule, creates one job per competitor and moves `next_run_at` on in one transaction.
3. Each job gets a release time so that at most 10 start in one interval; the timer queues those whose time has come.
4. Pausing cancels jobs still waiting. Run now starts one on-demand job per competitor.

## Decisions (made)

D34 to D39, D43. D37 covers once a day, daylight saving and the 20-hour gap after a change.

## Data model

| Table | Main columns |
|---|---|
| `schedule` | `user_id` (unique), `frequency`, `day_of_week`, `scheduled_time`, `timezone`, `status`, `next_run_at`, `last_run_at` |
| `jobcheckpoint` | `release_at` for staggering |
| `job` | `status` adds `cancelled` |

Migrations: `e6a1c3f8b5d2` (run times), `a9d5e3b7c2f4` (cancelled status).

## Endpoints (`/api/v1/schedule`)

| Method | Path | What |
|---|---|---|
| GET | `` | The schedule, or the paused default |
| PATCH | `` | Change, pause or resume |
| POST | `/run-now` | 202; uses one daily run per competitor |

## Edge cases

| Case | Behaviour |
|---|---|
| Unknown time zone, weekday on a daily schedule, null | 422 |
| Time skipped or repeated by daylight saving | Runs just after; runs the first time only |
| Timer fired twice or at once | Starts once |
| One schedule raises during a tick | Logged and left for the next tick; the others run |
| Timer was down | One catch-up run; spacing lost for that tick (G-63) |
| More than 10 competitors | Run now always refused (G-60) |
| Queue refuses part of run now | Those marked failed and still counted |

## Tasks

| # | Task | Slice | Built | Tests |
|---|---|---|---|---|
| T1 | Settings | 006.1 | Yes | `tests/integration/schedule/test_schedule.py`, `tests/unit/schedule/` |
| T2 | Dispatcher, staggering, run now | 006.2 | Yes; **no real run** (G-54) | `test_scheduled.py`, `test_run_now.py` |
| T3 | Pause cancels waiting jobs | follow-up | Yes | `test_pause.py` |
| T4 | Verify spec 006, fix, verify again, commit | — | **Verified once; not committed** | — |
| T5 | Production QStash schedule every 5 minutes | 007.7 | **No** (G-56) | — |

## Review findings

| ID | Severity | Finding | Evidence |
|---|---|---|---|
| F-08 | Medium | **Spending has no ceiling.** Competitors per user are unlimited, scheduled jobs and scans use no daily limit, and adding competitors is not rate limited (G-59, G-66) | read |
| F-19 | Low | A disabled user's jobs already waiting are still released, and their pending emails still sent | read, `research/repository.py` `list_releasable` |
| — | Known | The development worker starts active schedules by itself and spends credits (G-55); free QStash allows roughly 47 to 120 jobs a day (G-57) | known gaps |

## Open questions for the owner

- A competitor limit per user? (Recommended: 10, which also settles G-60.)

## Change log

| Date | What changed |
|---|---|
| 2026-11-29 | Written from spec 006 and a read of the schedule and dispatch code |
