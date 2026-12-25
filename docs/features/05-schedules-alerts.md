# Schedules and alerts

**Last updated:** 2026-11-29
**Specs:** [006 Schedules and alerts](../specs/006-schedules-alerts.md)

This document explains how research runs on a schedule, and how ARCIP watches competitors for
important changes in between. [03 Research](03-research.md) explains how a report is written, and
[04 Reports](04-reports.md) what happens to it. The spec is the contract; this is the explanation.

## Contents

1. [A story](#a-story)
2. [What it covers and leaves out](#what-it-covers-and-leaves-out)
3. [How it works](#how-it-works)
4. [Data model](#data-model)
5. [Service layer](#service-layer)
6. [API reference](#api-reference)
7. [Security](#security)
8. [Third-party services](#third-party-services)
9. [Edge cases](#edge-cases)
10. [Known gaps](#known-gaps)
11. [Status](#status)

## A story

Ada follows two rivals, Brightdesk and Quillway. Ada sets a weekly schedule for Monday at 08:00,
gives the time zone as `Africa/Lagos` and switches it on. From then on, research on both starts
within a few minutes of 08:00 Lagos time each Monday, and the reports arrive by email.

On Wednesday Brightdesk raises the price of its team plan. The daily scan reads Brightdesk's pricing
page again, finds that it has changed and asks a model what matters in it, compared with Monday's
report. Ada gets an email headed "Pricing alert: Brightdesk" with two sentences and a link to the
page. The next day the page is the same, so nothing is sent.

On Friday Ada wants fresh reports before a meeting and asks ARCIP to run now. Two jobs start at once,
using two of Ada's ten runs for the day.

Over the holidays Ada pauses the schedule. Jobs still waiting their turn are cancelled, and no further
research or scans are started until Ada switches it back on.

Bola, who also uses ARCIP, never set a schedule. Nothing runs for Bola unless Bola asks, and Bola
cannot see Ada's alerts.

## What it covers and leaves out

| Covered | Not covered |
|---|---|
| One schedule for each user, daily or weekly, in any time zone | A separate schedule for each competitor, or monthly runs |
| Pausing, which cancels waiting jobs, and resuming | Stopping a job that is already queued or running |
| Running every competitor now (one whose pages are still being found is left out; a scheduled run includes it, with a warning in its report) | Running a chosen few at once (request each one instead) |
| A daily scan of each competitor for pricing, feature, news and social changes | Immediate, minute-by-minute watching |
| One email for each alert | A daily digest, or other channels |
| Listing and reading your own alerts | Filtering, marking as read or deleting alerts |
| | Alerts without an active schedule |

## How it works

### The schedule

Until you save one, your schedule reads as weekly, Monday, 08:00, `UTC`, **paused**. Reading it saves
nothing, and nothing runs until you set `status` to `active`.

| Setting | Values |
|---|---|
| `frequency` | `weekly` or `daily` |
| `day_of_week` | `Monday` to `Sunday`, weekly only |
| `scheduled_time` | `HH:MM`, on the clock of `timezone` |
| `timezone` | A name such as `Europe/London`; capitals matter |
| `status` | `active` or `paused` |
| `alerts_enabled` | `true` (default) or `false`: whether daily alert scans run |

Changing to daily clears the weekday. Changing back to weekly sets Monday unless you give another.

### When it runs

The time is yours, not the server's: 08:00 in London stays 08:00 in London when the clocks change.

- A schedule starts at most once on any date in its time zone.
- After a run, a change to the schedule cannot make the next one due sooner than 20 hours after it.
  So moving the time much earlier can skip a day.
- A time the clocks skip (01:30 on a spring night) runs just afterwards. A time that happens twice in
  autumn runs the first time only.
- If the timer was down, a missed run is made up once.
- With no competitors, nothing is created and the next date is set.

### The timer

Every `SCHEDULE_GROUP_INTERVAL_MINUTES` (5) a timer does three things:

```
timer
  |
  v
1. due schedules: one "scheduled" job per competitor, next run moved on (one transaction)
  |
  v
2. daily scans: "alert_scan" jobs, only in the room left in this group
  |
  v
3. jobs whose group has come are queued
```

At most `SCHEDULE_GROUP_SIZE` (10) jobs are released in each interval, so research for many
competitors is spread out. A run therefore starts up to 5 minutes after its time, and later groups
later still. A job that cannot be queued stays pending and is queued at a later tick. Running the
timer twice, or twice at once, starts nothing twice.

In development the worker's timer calls this. In production a QStash schedule has to call the
dispatch route; **that schedule is not set up yet.**

After that, a scheduled job is an ordinary research job: see [03 Research](03-research.md).

### Pausing

Pausing marks your scheduled jobs and scans that are still waiting their turn as `cancelled`. Jobs
already queued or running finish, and the emails for saved results are still sent. Run-now jobs are
not touched. Resuming does not bring cancelled jobs back: research waits for the next due date, and a
cancelled scan is due again straight away.

Setting `alerts_enabled` to `false` cancels only the waiting scans; scheduled research and its reports
carry on. Setting it back to `true` revives nothing: a competitor with no scan in the last 24 hours is
scanned at the next tick.

### Run now

Run now creates an `on_demand` job for every competitor and queues them at once, whether the schedule
is active or paused. Each job uses one of the plan's daily runs (5 free, 30 paid). With too few left,
nothing starts and no run is used. So an account with more competitors than daily runs cannot use it.

If the queue fails partway, the jobs not queued are marked `failed` and are not counted. Scheduled jobs
and scans use no daily runs.

### Alert scans

A competitor is scanned when all of these are true:

- its owner's account is enabled, their schedule is active and `alerts_enabled` is true;
- it has at least one report;
- no scan of it was started in the last `ALERT_SCAN_INTERVAL_HOURS` (24).

A scan is one job of one step. It writes no report.

1. **Read.** Up to `SAVED_PAGE_LIMIT` (5) of the competitor's saved pages, one news search, a search
   of review sites, a search of Reddit, and posts from Hacker News and Bluesky. Pages and search
   results are fetched afresh, not from the caches.
2. **Guard.** The same checks as research: hidden instructions and personal details are removed, and
   weak sources dropped.
3. **Skip what is unchanged.** Each source's text is fingerprinted. One that reads as it did in the
   last report or scan goes no further. If none is new or changed, no model is called.
4. **Check relevance.** A cheap model drops sources about something else.
5. **Compare.** The cheap model is given the latest report, the last 30 alerts and up to 15 new or
   changed sources (the first 6,000 characters of each). It names only important changes.
6. **Accept.** Code drops a change that points to no source or repeats an alert word for word, removes
   links from the text, writes any other web or email address so that it cannot be clicked
   (`monday[.]com`), limits the text to 500 characters and keeps at most `MAX_ALERTS_PER_SCAN` (5).
7. **Save and email.** The alerts and fingerprints are saved together, then each alert is queued for
   email.

A failed step is tried 3 times, 60 seconds apart; nothing is saved from a failed attempt. A scan that
finds no usable source fails at once.

### The alert email

The subject is `<Type> alert: <competitor name>`, for example `Pricing alert: Brightdesk`. The body,
laid out by [alert.mjml](../../templates/alert.mjml), is the summary and the source's address, with a
reminder to check the source.

Delivery works as for reports ([04 Reports](04-reports.md#delivery)): 3 attempts, no second email
once sent, and a sweep every 15 minutes that queues emails left behind. An alert is kept even if its
email is given up.

## Data model

Defined in [schedule/models.py](../../src/schedule/models.py),
[alerts/models.py](../../src/alerts/models.py) and
[research/models.py](../../src/research/models.py).

| Table | Fields |
|---|---|
| `Schedule` | `id`, `user_id` (one per user), `frequency`, `day_of_week`, `scheduled_time`, `timezone`, `status`, `alerts_enabled`, `next_run_at`, `last_run_at`, `created_at`, `updated_at` |
| `Alert` | `id`, `user_id`, `competitor_id`, `job_id`, `signal_type`, `content`, `source_url`, `created_at`, `delivered_at`, `email_pending`, `delivery_attempts`, `delivery_lease_until` |
| `ScanSource` | `competitor_id`, `url_hash`, `content_hash`, `seen_at`: what each source said when last judged. A research run adds sources not yet recorded and changes none |
| `JobCheckpoint` | `release_at`: when a job started by the timer may be queued |

`next_run_at` and `last_run_at` are stored in UTC and are not shown by the API. Deleting a competitor
deletes its alerts and fingerprints. Alerts older than 12 months are removed: see
[06 Operations](06-operations.md#retention).

## Service layer

| Part | Role |
|---|---|
| [ScheduleService](../../src/schedule/service.py) | Reads and changes a schedule, and works out its next run |
| [schedule/pipes.py](../../src/schedule/pipes.py) | The date and time zone rules |
| [ScheduledResearchService](../../src/research/scheduled.py) | The timer: due schedules, due scans, releasing groups |
| [ResearchService](../../src/research/service.py) | Run now and the daily limit |
| [nodes.py](../../src/agent/nodes.py), [changes.py](../../src/agent/changes.py) | The scan, fingerprints and which changes are accepted |
| [changes prompt](../../src/agent/prompts/changes.py) | What the model is asked |
| [ResearchStepService](../../src/research/runner.py) | Runs the scan step, saves alerts and queues their email |
| [AlertService](../../src/alerts/service.py) | Lists and reads a user's alerts |
| [AlertDeliveryService](../../src/alerts/delivery.py), [jobs/delivery.py](../../src/jobs/delivery.py) | Emails an alert; the rules shared with reports |

## API reference

All routes need an access token (see [01 Identity](01-identity.md)), sent as
`Authorization: Bearer <token>`.

| Method and path | Body or query | Returns |
|---|---|---|
| `GET /api/v1/schedule` | | Your schedule; `created_at` and `updated_at` are `null` until you save one |
| `PATCH /api/v1/schedule` | Any of `frequency`, `day_of_week`, `scheduled_time`, `timezone`, `status`, `alerts_enabled`; none may be `null` | The saved schedule |
| `POST /api/v1/schedule/run-now` | | 202 with `job_ids` and `status`; the message says how many of your competitors started |
| `GET /api/v1/alerts` | `limit` (1 to 100, default 20), `offset` | A page of alerts, newest first, with text shortened to 120 characters, and `meta` |
| `GET /api/v1/alerts/{alert_id}` | | One alert in full |

Each alert has `id`, `signal_type` (`pricing`, `feature`, `news` or `social`), `content`,
`source_url`, `created_at`, `delivered_at` and `competitor`.

Scheduled jobs and scans also appear in `GET /api/v1/research/jobs`, with `job_type` `scheduled` or
`alert_scan`.

| `err_code` | Status | Meaning |
|---|---|---|
| `validation_error` | 422 | An unknown time zone, a malformed or `null` value, or a bad page size |
| `weekday_not_allowed` | 422 | `day_of_week` on a daily schedule |
| `rate_limit_exceeded` | 429 | Too few runs left for run now |
| `service_error` | 500 | The queue or the limit check is unavailable |
| `not_found` | 404 | No such alert, or it belongs to someone else |

The queue calls these routes, which users cannot. Each needs the queue's signature, otherwise 401. In
development Celery does the work without them.

| Method and path | Body | Notes |
|---|---|---|
| `POST /api/v1/jobs/schedule-dispatch` | `{}` | The timer |
| `POST /api/v1/jobs/alert-delivery` | `alert_id` | Emails one alert |
| `POST /api/v1/jobs/report-sweep` | `{}` | Queues unsent report and alert emails |

## Security

- A user reads and changes only their own schedule. Another user's alert is reported as not found.
- Scanned pages are untrusted. They are fetched with the same address checks as research, guarded
  before a model sees them, and kept inside tags the prompt tells the model not to obey.
- An alert's text is written by a model from those pages. Links are removed, other addresses are broken
  up so that mail programs do not link them, and the text is escaped in the email. The one link sent is the address of the source ARCIP read.
- An alert is **not** checked against its source by a second model call, so it can be wrong.
- Changing a schedule cannot be used to get unlimited runs: see [When it runs](#when-it-runs).

## Third-party services

| Service | Used for | Settings |
|---|---|---|
| Serper | 3 searches for each scan | `SERPER_API_KEY` |
| OpenAI or Gemini | The cheap model that checks relevance and finds changes | `QUERY_GENERATOR_PROVIDER`, `QUERY_GENERATOR_MODEL` |
| Firecrawl | Backup when a page cannot be read; its credits are one-time | `FIRECRAWL_API_KEY`, `FIRECRAWL_CREDIT_LIMIT` |
| Hacker News, Bluesky | Community posts | |
| Resend or an SMTP server | Alert email | See [04 Reports](04-reports.md#third-party-services) |
| QStash | Timers and queue in production | See [03 Research](03-research.md) |

## Edge cases

| Situation | What happens |
|---|---|
| The schedule is paused after jobs were created but before their group | Those jobs are cancelled |
| The schedule is changed without altering any value | A run already due is still started |
| A competitor has no report yet | It is not scanned |
| A page says the same as last time | No model call, no alert |
| A page changes only its spacing | Treated as unchanged |
| A page changes a date or banner | It is judged again; the model is told to ignore such edits |
| Every search and page fails | The scan job fails; the next one comes a day later |
| A competitor is deleted | Its jobs and alerts go with it |
| The same timer or delivery message arrives twice | One run, one email |
| One schedule or competitor cannot be started | It is logged and tried again; the others start |
| Alerts are switched off, the schedule stays active | Reports are made and emailed; no scans start |
| The user's account is disabled | No new research or scans are started |

## Known gaps

The full list for review, with numbers, is in [Known gaps](../KNOWN_GAPS.md).

- **Nothing here has run for real:** no scheduled run, no scan with a real model, no alert email. How
  often alerts are wrong or missed is unknown.
- **Production timers are not set up.**
- **Firecrawl credits can run out,** because daily scans can use the backup.
- **Cost grows every day** with each competitor; nothing limits their number.
- **The free QStash allowance** of 1,000 messages a day holds few competitors.
- **Long pages** are compared only in their first 6,000 characters, and changes beyond 5 in one scan
  are lost.
- **The next run time is not shown.**

## Status

Built and tested locally with stand-ins for the models, search and mail server. Not deployed.
