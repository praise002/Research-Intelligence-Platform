# Spec 006: Schedules and alerts

**Status:** Approved 2026-11-29
**Depends on:** spec 005

## Goal

Research runs on a schedule, and important competitor changes are reported quickly.

## Out of scope

Admin and operations (spec 007).

## Requirements

| ID | Requirement |
|---|---|
| R-SCH-1 | Each user has one schedule: daily or weekly, day, time, time zone, active or paused |
| R-SCH-2 | A QStash schedule starts due users' jobs once, in staggered groups |
| R-SCH-3 | Run now starts one job per competitor |
| R-SCH-4 | Alert scans compare new sources with the last report using a cheap model, without writing a report |
| R-SCH-5 | Only important pricing, feature, news or social changes create and email an alert, once each |
| R-SCH-6 | Users list and read their own alerts |

## Acceptance criteria

| ID | Criterion |
|---|---|
| AC-SCH-1 | Invalid time zones and a weekday on a daily schedule are 422 |
| AC-SCH-2 | A due schedule runs exactly once, including across daylight saving changes |
| AC-SCH-3 | Paused schedules start nothing |
| AC-SCH-4 | Jobs are spaced by group size and interval |
| AC-SCH-5 | A price change creates one alert; an unchanged page creates none |
| AC-SCH-6 | Alerts are paginated; another user's alert is 404 |

## Design notes and open questions

- Alert scans run daily, because of search and credit costs (D34).
- Run now counts toward the daily manual limit (D34).
- R-SCH-2 describes production; development uses a Celery beat timer (D35).
- A competitor with no report yet is skipped by alert scans.
- A schedule is paused until the user activates it (D36).
- Once a day, run now limits and staggering follow D37 to D39.
- Scans follow D40 and D41; they use the backup page service (D42).
- Pausing cancels waiting jobs (D43).

## Tasks

Slices 006.x in [the checklist](../checklist.md), which tracks progress.
