# Spec 018: Switching alerts off while keeping scheduled reports

**Status:** Approved (2026-12-25).
**Depends on:** spec 006 (schedules and alert scans)
**Answers:** G-72 (alerts can be switched off only by pausing the schedule, D40).

## Goal

A user can keep their scheduled research reports and stop the daily alert scans and alert emails,
and can switch alerts back on.

## Why

Alert scans run only for users with an active schedule, so a user who wants the weekly reports but
no change alerts has no way to say so. The only switch is `status`, which stops both.

## Out of scope

- Alerts without a schedule: a scan still needs an active schedule (D40). Switching alerts on with a
  paused schedule changes nothing until the schedule is active.
- Choosing alerts per competitor or per type (G-76).
- Deleting alerts already saved, or hiding them: `GET /alerts` still lists them.
- Stopping a scan that is already queued or running; its alerts are saved and emailed as before.

## Requirements

| ID | Requirement |
|---|---|
| R-ASW-1 | The schedule has `alerts_enabled` (boolean), `true` by default, so every existing schedule and the unsaved default behave as today |
| R-ASW-2 | `PATCH /api/v1/schedule` accepts `alerts_enabled`; like the other fields it cannot be `null`; `GET /schedule` and the PATCH answer return it |
| R-ASW-3 | A competitor is scanned only when its owner's schedule is active **and** `alerts_enabled` is true (extends D40) |
| R-ASW-4 | Turning alerts off cancels the user's `alert_scan` jobs still waiting their turn, as pausing does. Scheduled research jobs, run-now jobs and jobs already queued or running are not touched |
| R-ASW-5 | Turning alerts on does not bring cancelled scans back; a competitor with no scan in the last `ALERT_SCAN_INTERVAL_HOURS` is due again at the next tick |
| R-ASW-6 | Pausing the schedule behaves as before and leaves `alerts_enabled` as it was |
| R-ASW-7 | A change to `alerts_enabled` is recorded in the existing `schedule.updated` audit row's changed fields; no new audit action |
| R-ASW-8 | Scheduled reports and their emails are unaffected by the flag |
| R-ASW-9 | One migration adds the column with a server default of `true` |

## Acceptance criteria

| ID | Criterion |
|---|---|
| AC-ASW-1 | A new user's `GET /schedule` shows `alerts_enabled: true`; after `PATCH {"alerts_enabled": false}` it shows `false` |
| AC-ASW-2 | `PATCH {"alerts_enabled": null}` answers 422 |
| AC-ASW-3 | With an active schedule, a competitor with a report and `alerts_enabled` false is not scanned by the timer; with it true it is |
| AC-ASW-4 | With `alerts_enabled` false, a due scheduled run still creates its research jobs and the report is emailed |
| AC-ASW-5 | Turning alerts off cancels a waiting `alert_scan` job and leaves a waiting `scheduled` job and an `on_demand` job pending |
| AC-ASW-6 | A scan already queued when alerts are turned off still runs and saves its alerts |
| AC-ASW-7 | Turning alerts back on lets the next timer tick start a scan for a competitor whose last scan was cancelled |
| AC-ASW-8 | Pausing and resuming the schedule leaves `alerts_enabled` unchanged |
| AC-ASW-9 | Changing `alerts_enabled` writes a `schedule.updated` audit row naming the field |
| AC-ASW-10 | A PATCH that repeats the saved value changes nothing and does not skip a run that is due |
| AC-ASW-11 | Another user's schedule and alerts are not affected |

## Docs to update

`docs/features/05-schedules-alerts.md` (the "Not covered" row, settings table, alert scans
conditions, pausing, API, edge cases), `docs/KNOWN_GAPS.md` (G-72 closed), `docs/REFACTOR_TODO.md`
(a decision extending D40), `docs/checklist.md`.
