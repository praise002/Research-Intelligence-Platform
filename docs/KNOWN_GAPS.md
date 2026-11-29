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
| G-49 | The feature plan's note for 006 says QStash schedules replace Celery beat, but D33 uses Celery beat in development for the unsent-email sweep | Settle one approach for both in 006.2 |
| G-50 | The two open questions in spec 006 were taken as answered by their proposals when it was approved (D34) | Say if either should differ |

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

## Recorded elsewhere

- Product limits: the `Known gaps` section of each [feature story](features/).
- Slices still open (001.8, 002.6) and history: [checklist](checklist.md), under `Revisions`.
- Earlier open items: [refactor list](REFACTOR_TODO.md).
