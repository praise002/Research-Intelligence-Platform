# Known gaps, for review

Things that are untested, unfinished, risky or decided without being asked. Add to this file as work
goes on; mark an entry closed with the date rather than deleting it.

Last updated: 2026-11-29

## Waiting for you

| # | Item | From |
|---|---|---|
| G-01 | No real report email has been sent. Check: run research once for a user with your own address. It spends API credits and sends one email | 005.2 |
| G-02 | The worker runs the new code since 2026-11-29: every finished research run now emails its owner through the configured mail server | 005.2 |
| G-03 | A report has not been opened through the running app after real research (`Check yourself` for 005.1) | 005.1 |
| G-04 | Closed 2026-11-29: the pasted command was removed from `docs/DESIGN_SPEC.md` | 004 |
| G-05 | Closed 2026-11-29: spec 005 committed on `stabilise-001`, not pushed. `verify` passed with 3 minor findings ([verification](verification.md)) | 005 |

## Decisions to confirm

| # | Decision | From |
|---|---|---|
| G-06 | Report email: 3 attempts, 60 seconds apart, then left unsent (D32) | 005.2 |
| G-07 | Reports saved before delivery existed are never emailed (D32) | 005.2 |
| G-08 | Images are removed from report emails, so no remote address loads when one is opened | 005.2 |

## Report delivery

| # | Gap | Effect |
|---|---|---|
| G-09 | Closed 2026-11-29 for development: a sweep queues lost report emails (D33). Production still needs G-42 | Fixed |
| G-10 | After the last failed attempt the only record is the log line `report.delivery.failed`; there is no resend route | The user is not told, and sees only an empty `delivered_at` |
| G-11 | A send that succeeds but is not recorded is retried | A duplicate email with local SMTP; Resend should drop it by idempotency key |
| G-12 | Resend and QStash are tested only against stand-ins | Behaviour in production is unconfirmed |
| G-13 | The email has not been looked at in a real mail client | Layout of tables and long links is unconfirmed |

## Search

| # | Gap or choice | Effect |
|---|---|---|
| G-18 | Results are ordered newest first, not by relevance (chosen without asking) | The best match may not be at the top |
| G-19 | Only the report text is searched | A competitor's name is found only if the text mentions it |
| G-20 | English word rules | Other languages match poorly |
| G-21 | Currency signs and other punctuation are ignored | `$12` also matches a plain `12`; `$12` does not match `$12.50` |
| G-22 | The text searched includes source addresses and warnings | A word that appears only in a link or a warning can match |
| G-23 | The index is built while the table is locked for writes | Harmless now; slow on a large table |

## Ratings

| # | Gap or choice | Effect |
|---|---|---|
| G-24 | A rating cannot be changed or removed; the spec allows one | A mistaken rating stays |
| G-25 | Comments are limited to 2000 characters (chosen without asking) | Longer comments are refused with 422 |
| G-26 | The 1-5 range is checked by the API only, not by the database | A row written another way could hold any number |
| G-27 | Nothing reads the ratings yet | Feedback is collected but not acted on |

## Testing

| # | Gap | From |
|---|---|---|
| G-14 | `test_discover_slow_site_keeps_pages_already_found` failed once in a full run, then passed 3 times alone and in later runs; it depends on a one-second limit | 005.1 |
| G-15 | The delivery tests were seen failing only together, on the missing module, not one by one | 005.2 |
| G-16 | The research part of the smoke test (`SMOKE_RESEARCH=1`) has not been run since spec 004 | 005 |

## Documents

| # | Gap | Fixed by |
|---|---|---|
| G-17 | Closed 2026-11-29 (005.5): the research story said reports could not be read | 005.5 |
| G-28 | Closed 2026-11-29: the `Report` description was rewritten | Fixed |
| G-29 | The API returns report text as Markdown, unescaped; a web app must render it without running HTML | For the frontend |

## Found by verify (spec 005, not fixed)

| # | Gap | Effect |
|---|---|---|
| G-30 | Closed 2026-11-29: control characters are removed from competitor names | Fixed |
| G-31 | Closed 2026-11-29: send failures log only the kind of error | Fixed |
| G-32 | Closed 2026-11-29: the email body marker is new each time | Fixed |
| G-33 | Closed 2026-11-29: rating a deleted report answers 404 | Fixed |
| G-34 | Closed 2026-11-29: only reports marked `email_pending` are emailed | Fixed |

## Unsent-email sweep

| # | Gap or choice | Effect |
|---|---|---|
| G-42 | No QStash schedule calls `POST /api/v1/jobs/report-sweep` yet; create it when hosting (007.7), every 15 minutes with body `{}` | In production, lost report emails are not recovered |
| G-43 | Intervals of 15 minutes (chosen without asking) | A recovered email can be about 30 minutes late |
| G-44 | The sweep runs inside the one development worker (`--beat`); a second worker must not use it | Duplicate sweeps, which are harmless but wasteful |
| G-45 | A mail outage still uses up the 3 attempts, after which the sweep leaves the report alone | No resend (G-10) |
| G-46 | Seen once in a smoke run: a failed address lookup answers "Please provide the address of a public website" | A passing network fault looks like a bad address |

## Found by the second verify run (not fixed)

| # | Gap | Effect |
|---|---|---|
| G-47 | No automated test for concurrent deliveries, for giving up after a died last attempt, or for the sweep through the real dispatcher (one-off probes passed) | A later change could break them unnoticed |
| G-48 | The sweep can queue an old report a second time while it is between normal retries | Attempts can come closer together; the limit of 3 holds |

## Before building spec 006

| # | Gap or choice | Effect |
|---|---|---|
| G-49 | Closed 2026-11-29: Celery beat in development, QStash schedules in production (D35) | Settled |
| G-50 | Closed 2026-11-29: both proposed answers confirmed (D34) | Settled |

## Schedule settings

| # | Gap or choice | Effect |
|---|---|---|
| G-51 | Closed 2026-11-29: due schedules start research (006.2) | Settled |
| G-52 | Closed 2026-11-29: skipped times run just after, repeated ones once (D37) | Settled |
| G-53 | Time zone names are case-sensitive | `africa/lagos` is refused |

## Scheduled runs

| # | Gap or choice | Effect |
|---|---|---|
| G-54 | No real scheduled run has been made. Check: activate a schedule a few minutes ahead with your own address. It spends API credits and sends email | `Check yourself` for 006.2 is open |
| G-55 | The development worker now starts active schedules every 5 minutes by itself | An active schedule in the dev database spends credits and sends email while the worker runs |
| G-56 | The production QStash schedule for `/jobs/schedule-dispatch` (every 5 minutes) is not created; it must match `SCHEDULE_GROUP_INTERVAL_MINUTES` | Nothing scheduled runs when hosted until then (007.7) |
| G-57 | That schedule is 288 messages a day and the sweep 96, of QStash's free 1,000; a job takes 5 to 13 | Roughly 47 to 120 jobs a day on the free plan |
| G-58 | A run starts up to 5 minutes after its time, and later groups later still | Not exact to the minute |
| G-59 | Scheduled jobs have no per-user limit, and competitors are not limited | Cost grows with each competitor added |
| G-60 | A user with more than 10 competitors can never use run now (D38) | Research them one at a time |
| G-61 | The 20-hour gap after a change can skip a day when the time is moved much earlier (D37) | A user may wait up to about two days once |
| G-62 | `GET /schedule` does not show when the next run is due | The user cannot confirm a change took effect |
| G-63 | After the timer has been down, waiting groups are queued together | Spacing is lost for that tick |

## Alert scans

| # | Gap or choice | Effect |
|---|---|---|
| G-64 | No real scan has been made. Check: with an active schedule and a report, change a test page and run a scan. It spends API credits and sends email | `Check yourself` for 006.3 is open; false and missed alerts are unmeasured (study in 007.3) |
| G-65 | Accepted 2026-11-29 (D42): scans use the Firecrawl backup, whose 10,000 credits are one-time; use stops at `FIRECRAWL_CREDIT_LIMIT` | Daily scans can use them up, leaving research without the backup |
| G-66 | Each scan costs 3 search credits per competitor per day, plus a model call when anything changed; nothing limits competitors | Cost grows daily with each competitor |
| G-67 | Alerts are not checked against their source by a second model call | A wrong claim can be emailed; the email says to check the source |
| G-68 | A first scan compares sources the report did not read with the report alone | It may alert on older news |
| G-69 | A page with changing text, such as a date, counts as changed every day | A model call each time; repeats rely on the model and an exact-text check |
| G-70 | Only the first 6,000 characters of a source and 15 changed sources are compared | A change further down is missed |
| G-71 | Changes beyond 5 in one scan are dropped for good | Rarely a lost alert |
| G-72 | Alerts can be switched off only by pausing the schedule (D40) | No reports without alerts |
| G-73 | Scans appear in `GET /research/jobs` as `alert_scan` | The job list grows by one a day per competitor |
| G-74 | Each scan is a queue message, and each alert another, of QStash's free 1,000 a day | With G-57, the free plan holds far fewer competitors |

## Reading alerts

| # | Gap or choice | Effect |
|---|---|---|
| G-75 | No real alert exists yet, so none has been opened through the running app (needs G-64) | `Check yourself` for 006.4 is open |
| G-76 | Alerts cannot be filtered by competitor or type, marked as read or deleted | Not in the spec; the list only grows |

## Found while writing the 006 story

| # | Gap or choice | Effect |
|---|---|---|
| G-77 | Closed 2026-11-29: pausing cancels waiting jobs (D43) | Jobs already queued or running, and emails of saved results, still go on |

## Pause

| # | Gap or choice | Effect |
|---|---|---|
| G-78 | A schedule that ran today does not run again that day after pausing and resuming, even if its jobs were cancelled (D37) | Use run now |
| G-79 | A job queued but not yet recorded as queued when the pause arrives is cancelled and its message ignored | None expected; the status says cancelled |

## After the spec 006 verify fixes

| # | Gap or choice | Effect |
|---|---|---|
| G-80 | Domain names in alert text are written with `[.]`, including company names such as monday[.]com. Bare IP addresses are left as written | Some alerts read oddly |
| G-81 | A schedule or scan that keeps failing is only logged, on every tick; a failing scan also uses a place in the group | Needs the admin logs or error tracking to be noticed |

## Carried over from spec 004 (not fixed)

| # | Gap | Effect |
|---|---|---|
| G-35 | Not confirmed that QStash honours `Retry-After`. Report emails are now recovered by the sweep (needs G-42); research steps are not | Retries could run out while a lease is held: stuck jobs |
| G-36 | Nothing sweeps jobs left pending or running | Rare stuck jobs |
| G-37 | A retried gather step can drop a source as a repeat of one it did not collect | Rarely one source fewer |
| G-38 | No test calls the real dispatcher through a signed endpoint, or chooses the QStash queue | Wiring errors would show only in production |
| G-39 | A research run is counted before it is saved and queued | A user can lose runs during an outage |
| G-40 | A failed discovery cannot be requested again; research during discovery starts without saved pages | Delete and re-add is the only retry |
| G-41 | The development worker runs as root and does not reload on code changes | Local only |

## Found by the feature plan review (2026-11-29, not fixed)

Detail and proposed fixes are in [the feature plans](plans/README.md).

| # | Gap | Effect |
|---|---|---|
| G-80 | Changing a competitor's address keeps the old site's saved pages, which skip the relevance check (F-01, high) | The wrong company can appear in reports and alerts |
| G-81 | Discovery of an unreachable site ends as `ready` with four guessed paths (F-02) | The user cannot tell that discovery failed |
| G-82 | Reports can use pages cached for 7 days (F-03). The overwriting of scan memory has a fix in the working tree, to be re-verified | Old prices in reports |
| G-83 | Google `email_verified` is not checked and `google_id` is not compared at sign-in (F-04) | Accounts rest on the email address alone |
| G-84 | Reports do not see earlier reports (F-06) | "Trends over time" is not delivered |
| G-85 | A failed job stores no reason (F-07) | Neither the user nor an admin can see why |
| G-86 | A disabled user's waiting jobs are still released and pending emails sent (F-19) | Work and email continue after disabling |
| G-87 | Competitor names are unique case-sensitively (F-14) | The same company can be added twice |

## Recorded elsewhere

- Product limits: the `Known gaps` section of each [feature story](features/).
- Slices still open (001.8, 002.6) and history: [checklist](checklist.md), under `Revisions`.
- Earlier open items: [refactor list](REFACTOR_TODO.md).
