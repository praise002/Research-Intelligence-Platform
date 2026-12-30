# Known gaps, for review

Things that are untested, unfinished, risky or decided without being asked. Add to this file as work
goes on; mark an entry closed with the date rather than deleting it.

Last updated: 2026-12-22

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
| G-10 | Closed 2026-12-22 (spec 017): a report shows `delivery_status` (`sent`, `pending`, `not_sent`) and `POST /reports/{id}/resend` sends a `not_sent` one again. The user is still not told by email or push: they see it only when they read their reports (G-160) | Fixed |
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
| G-42 | Closed 2026-12-30: the production QStash schedule for `/jobs/report-sweep` exists (`arcip-report-sweep`, every 15 minutes) | Fixed |
| G-43 | Intervals of 15 minutes (chosen without asking) | A recovered email can be about 30 minutes late |
| G-44 | The sweep runs inside the one development worker (`--beat`); a second worker must not use it | Duplicate sweeps, which are harmless but wasteful |
| G-45 | Closed 2026-12-22 (spec 017): after a mail outage the user can resend by hand; the sweep still leaves a given-up report alone | Fixed |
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
| G-56 | Closed 2026-12-30: the production schedule `arcip-schedule-dispatch` exists (every 5 minutes) | Fixed |
| G-57 | That schedule is 288 messages a day and the sweep 96, of QStash's free 1,000; a job takes 5 to 13 | Roughly 47 to 120 jobs a day on the free plan |
| G-58 | A run starts up to 5 minutes after its time, and later groups later still | Not exact to the minute |
| G-59 | Scheduled jobs have no per-user limit of their own; the competitor cap bounds them (spec 011) | A daily schedule researches every competitor |
| G-60 | A user with more than 10 competitors can never use run now (D38) | Research them one at a time |
| G-61 | The 20-hour gap after a change can skip a day when the time is moved much earlier (D37) | A user may wait up to about two days once |
| G-62 | `GET /schedule` does not show when the next run is due | The user cannot confirm a change took effect |
| G-63 | After the timer has been down, waiting groups are queued together | Spacing is lost for that tick |

## Alert scans

| # | Gap or choice | Effect |
|---|---|---|
| G-64 | No real scan has been made. Check: with an active schedule and a report, change a test page and run a scan. It spends API credits and sends email | `Check yourself` for 006.3 is open; false and missed alerts are unmeasured (study in 007.3) |
| G-65 | Accepted 2026-11-29 (D42): scans use the Firecrawl backup, whose 10,000 credits are one-time; use stops at `FIRECRAWL_CREDIT_LIMIT` | Daily scans can use them up, leaving research without the backup |
| G-66 | Each scan costs 3 search credits per competitor per day, plus a model call when anything changed. Capped per plan (spec 011) | Up to 45 credits a day for a paid account |
| G-67 | Alerts are not checked against their source by a second model call | A wrong claim can be emailed; the email says to check the source |
| G-68 | A first scan compares sources the report did not read with the report alone | It may alert on older news |
| G-69 | A page with changing text, such as a date, counts as changed every day | A model call each time; repeats rely on the model and an exact-text check |
| G-70 | Only the first 6,000 characters of a source and 15 changed sources are compared | A change further down is missed |
| G-71 | Changes beyond 5 in one scan are dropped for good | Rarely a lost alert |
| G-72 | Closed 2026-12-25 (spec 018): `alerts_enabled` on the schedule switches scans off while reports go on. Alerts still need an active schedule | Fixed |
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
| G-81 | A schedule or scan that keeps failing is only logged, on every tick; a failing scan also uses a place in the group | Reported to Sentry since 007.2, where Sentry is on |

## Carried over from spec 004 (not fixed)

| # | Gap | Effect |
|---|---|---|
| G-35 | Not confirmed that QStash honours `Retry-After`. Report emails are now recovered by the sweep (needs G-42); research steps are not | Retries could run out while a lease is held: stuck jobs |
| G-36 | Nothing sweeps jobs left pending or running | Rare stuck jobs |
| G-37 | A retried gather step can drop a source as a repeat of one it did not collect | Rarely one source fewer |
| G-38 | No test calls the real dispatcher through a signed endpoint, or chooses the QStash queue | Wiring errors would show only in production |
| G-39 | A research run is counted before it is saved and queued | A user can lose runs during an outage |
| G-40 | Closed 2026-12-20 (013.2) for retrying: `POST /competitors/{id}/discover`. Research during discovery still starts without saved pages | Fixed in part |
| G-41 | The development worker runs as root and does not reload on code changes | Local only |

## Found by the feature plan review (2026-11-29, not fixed)

Detail and proposed fixes are in [the feature plans](plans/README.md).

| # | Gap | Effect |
|---|---|---|
| G-80 | Closed 2026-12-20 (013.3): a change of website drops the old pages and scan memory, and holds scans until newer research has a report. Research running at that moment can still finish with the old site | Fixed in part |
| G-81 | Closed 2026-12-20 (013.1): an unreachable site ends `failed`; guessed pages are saved only if they answer | Fixed |
| G-82 | Reports can use pages cached for 7 days (F-03). The overwriting of scan memory has a fix in the working tree, to be re-verified | Old prices in reports |
| G-83 | Closed 2026-12-19: `email_verified` is checked and `google_id` compared | Fixed |
| G-84 | Reports do not see earlier reports (F-06) | "Trends over time" is not delivered |
| G-85 | A failed job stores no reason (F-07) | Neither the user nor an admin can see why |
| G-86 | Closed 2026-12-19: disabling through the admin routes cancels waiting jobs and unsent emails (spec 010). Editing the database by hand still does not | Fixed |
| G-87 | Competitor names are unique case-sensitively (F-14) | The same company can be added twice |

## Admin job logs (007.1)

| # | Gap or choice | Effect |
|---|---|---|
| G-88 | Closed 2026-12-19: `scripts/create_superuser.py` creates admin accounts | Fixed |
| G-89 | Logs are the job rows: no failure reason (G-85), attempts or current step, and no duration field | An admin sees that a job failed, not why |
| G-90 | Logs filter by competitor but not by user, and show a user only as an ID | Finding one person's jobs means reading the IDs |
| G-91 | Page discovery, email deliveries and sweeps are not jobs, so they are not listed | Their failures are only in the process logs |
| G-92 | Reading job logs, the review list or the audit logs is not recorded, and those routes have no rate limit | No trace of who read other users' jobs |
| G-93 | `created_at` has no index of its own | Listing slows as jobs grow; cleanup (007.4) limits the size |

## Tracing, cost and failures (007.2)

| # | Gap or choice | Effect |
|---|---|---|
| G-94 | Nothing has reached real Sentry, LangSmith or a mail server: no cost alert has been sent and no real job has stored a cost | Wiring errors would show only with the real services |
| G-95 | Not counted: research run from the command line, calls cut off by a timeout or a killed process, and an attempt whose count could not be saved (logged) | The total can be below the provider's bill |
| G-96 | Searches and Firecrawl credits have no price and do not count toward the threshold (D47) | Spend on them raises no alert |
| G-97 | Jobs run before this change show zero cost; the first month's total starts at the upgrade | History is incomplete |
| G-98 | With no `ADMIN_ALERT_EMAIL`, a crossing is logged once and never emailed for that month. A crash just after sending can send the alert twice (not through Resend within a day) | Set the address before the threshold is near |
| G-99 | The cost alert depends on the sweep, which in production needs its QStash schedule (G-42) | No alert without it |
| G-100 | Every error the app logs becomes a Sentry event, including each failed email attempt and refused Firecrawl page | An outage can use up the Sentry quota |
| G-101 | A database outage answers 500, not 503, after up to 10 seconds to connect | Clients cannot tell an outage from a bug |
| G-102 | `prometheus_client` is still installed, unused (D44) | Removed with the package trim in 007.5 |

## Evaluations and review (007.3)

| # | Gap or choice | Effect |
|---|---|---|
| G-103 | Closed 2026-11-29: three snapshots captured and one real evaluation run in LangSmith | AC-OPS-3 shown |
| G-104 | The judge, writer and grader are all OpenAI (D53, E-3) | A shared blind spot would score well |
| G-105 | The 0.90 and 0.85 bars have not been compared with human judgement, and openevals' prompts may count reasonable recommendations as unsupported | The first scores need reading before they are trusted |
| G-106 | A run measures writing from saved sources: search, page reading, relevance and duplicate checks are not evaluated | Collection can get worse unnoticed (007.3b) |
| G-107 | Models vary between runs and the writer may use its backup model; the experiment names only the configured models | Small score differences mean little |
| G-108 | Snapshots hold text from other people's pages, with only the input guards' redaction | Read them before committing them |
| G-109 | Evaluation cost is printed but not added to the monthly total | The budget alert does not see it |
| G-110 | Ungraded reports are listed for review only when rated low | A grader outage goes unreviewed |
| G-111 | The admin sees a report's owner as an ID. Reading it is recorded in the admin audit log since 2026-12-19 | Looking up the owner takes a query |
| G-112 | The development database has one competitor with an empty name and address, from June 2026, before validation | Delete it by hand |

## First evaluation (2026-11-29, one run)

| # | Finding | Effect |
|---|---|---|
| G-113 | Faithfulness 0.873 is below the 0.90 bar. The judge named speculation (lock-in, trends without history), and claims broader than their source | Reports overreach. Re-run 2026-12-21 with the current prompts and models (3 snapshots, local, not uploaded): faithfulness 0.88 (giga), 0.91 (notion), 0.90 (zendesk), **mean 0.897, still just under the 0.90 bar**; relevance 0.95. The judge named misattributed numbers, a trend with no timeline and predictions beyond the sources, not invented facts. Reports are in `rough/reports-2026-12-21-giga-for-supportiq/golden-*.md` |
| G-114 | The in-app factuality check said `clean` for all three reports in which the judge found unsupported claims (E-1). On 2026-12-21 it also flagged sound text: the product sources it was given hold only the first 1500 characters of the pages, so it could not confirm a "your pages do not mention" sentence. Both checks ran on the smallest model | The reader gets no warning, or a false one. Changed 2026-12-21: both checks now use `CHECKER_MODEL` (`gpt-5.4-mini`) and the check accepts "your pages do not mention". Replayed on three saved checks: the two false flags became clean and a planted false funding claim was still caught. Three cases, not a measured rate, and the 2026-11-29 blind cases were not replayed. A full real report afterwards (2026-12-21, Giga under SupportIQ) had no "may not be supported" warning, the third real report with the product kept to its two sections (the first with the stronger checks). **Re-checked on the same three golden reports (2026-12-21): the in-app check still says `clean` for all three while the judge finds small overreach in each (0.88, 0.91, 0.90), so it still misses subtle ones.** |
| G-115 | A different product named Giga AI (`toolfolio.com`) passed the relevance check and was reported as part of Giga (E-6, E-7). On 2026-12-21 a photo award, a quiz site, a payments company and a Singapore phone-plan thread also passed | Wrong-company claims. Changed 2026-12-21: the relevance check uses `CHECKER_MODEL`. Replayed on two saved checks of 23 and 14 sources: the small model kept 3 other companies in the second, `gpt-5.4-mini` kept none (and in the first kept one borderline design page, dropped a news item). A full real report afterwards had 12 competitor sources, 11 of them about Giga AI (giga.ai pages, hokai.io, agenticindex.io, meetzy.io, usefini.com) and none about another company; the twelfth, a pricing page on agenticindex.io, was not read. Costs about 4 times the small model per source batch; a code rule on domains was not added, because the wrong pages had different names in their addresses. **Spec 016 (2026-12-22):** the relevance check is now also shown the first 600 characters of the competitor's own first-ranked page. Replay on the two saved batches (23 and 14 sources) with the real model: the same sources kept with and without it (6 and 0), because those batches held no plausible same-name page, so it shows no regression, not an improvement. On a made-up set (3 real Giga pages, 2 invented plausible same-name AI support tools, 1 invented photo app; I wrote the invented ones), 3 runs each: without the reference only the photo app was dropped every time and both plausible tools stayed; with it both were dropped in 5 of 6 draws, the photo app every time, and the 3 real Giga pages were never dropped. One real report on Giga under SupportIQ afterwards had 9 competitor sources (giga.ai pages, getmacha.com, shno.co, one Reddit thread), none obviously about another company by address; I did not open shno.co or the Reddit thread. This is one real run and one invented set, so it is a direction, not a rate; G-115 stays open until a person reads more reports |
| G-116 | The Zendesk snapshot holds an unrelated Bluesky post (E-13); its saved pages were only four common paths (F-02) | Weaker material |
| G-117 | The 12 drafted facts are unverified, and some rest on third-party pages | Confirm each before 007.3b scores them |
| G-118 | The relevance judge found no distinct next-steps section in two reports | The report format may need one |

## Retention and data rights (007.4)

| # | Gap or choice | Effect |
|---|---|---|
| G-119 | Closed 2026-12-30: the production schedule `arcip-retention` exists (daily, 03:00 UTC) | Fixed |
| G-120 | Erasure covers the database and Redis. LangSmith traces, Sentry events, mail provider records, server logs and database backups keep data on their own terms | A privacy notice must say so; set LangSmith retention |
| G-121 | Files in `evals/` and LangSmith datasets are not touched by erasure | They hold public web text, not account data |
| G-122 | The export leaves out internal scores (R-REP-6), costs and working state | Not literally every stored field about a user |
| G-123 | The export is built in one request; a long history may exceed Vercel's 4.5 MB response limit | Split into a job before it does |
| G-124 | Deletion needs only a valid access token | A stolen token can disable an account; signing in restores it within 30 days |
| G-125 | No email confirms a deletion request, a restore or the erasure | A user may not notice a request they did not make |
| G-126 | Closed 2026-12-19: an account disabled by an admin is not restored by signing in (spec 010) | Fixed |
| G-127 | During the 30 days, admins still see the account's jobs and listed reports | The data still exists |
| G-128 | An email already being sent when deletion is requested still goes | At most one more message |

## Password and admin sign-in (spec 008)

| # | Gap or choice | Effect |
|---|---|---|
| G-129 | Migrated the local database 2026-12-19. Still to do: create your admin account | No admin access until then |
| G-130 | No real Google sign-in or code email has been tried | `Check yourself` for spec 008 |
| G-131 | No two-step login | A stolen password is enough, admins included |
| G-132 | Wrong passwords are limited per address, not per account | Slow guessing from many addresses is possible |
| G-133 | Every signed-in request reads Redis (D60) | Uses Upstash commands; a Redis outage stops all sign-ins and requests |
| G-134 | `SENTRY_DSN` in the local `.env` holds text that is not a URL (seen 2026-12-19) | Commands that load `.env` outside Docker fail on settings |
| G-135 | Closed 2026-12-19: `verify-email` needs the registration password | Fixed |

## Audit logs (spec 009)

| # | Gap | Effect |
|---|---|---|
| G-136 | Users cannot read their audit rows, and the export leaves them out | A user's request for that history is answered by hand |
| G-137 | Failed sign-ins are not recorded | Guessing shows only in the application logs |
| G-138 | User rows hold no IP address or browser; outside Vercel an admin row's IP may be a proxy's | Less to go on after a stolen account |
| G-139 | The app connects as the tables' owner, which could drop the append-only trigger | The trigger stops mistakes, not someone holding the database password |
| G-140 | Redis and the database cannot commit together: if saving fails just after a sign-out, the session ends with no row | A rare missing sign-out |

## Admin user management (spec 010)

| # | Gap or choice | Effect |
|---|---|---|
| G-141 | Costs per user come from kept jobs, by creation time | They can total less than the month, and old months empty out |
| G-142 | An admin can cancel a deletion the user asked for, and no email tells the user | Rely on it only at the user's request; the audit log shows who did it |
| G-143 | One `admin_reason` per account, the latest given; the log does not copy it | An earlier reason is lost |
| G-144 | A competitor added or research started at the moment of a disable may still be queued | One job may run for a disabled account |
| G-145 | No limit stops spending in money. One person can register several accounts | Watch the cost routes; disable abusers |
| G-146 | An account over its cap keeps its competitors, so "run now" fails when they outnumber its daily runs | Delete some, or an admin sets the plan to paid |
| G-147 | The plan limits are untested against real costs, and there is no billing | Revisit the numbers |
| G-148 | The move to integer keys rewrites and locks every table | Run it before there is traffic |
| G-149 | No speed gain from the integer keys has been measured | Measure filtering before adding indexes |

## Finding pages again (spec 013)

| # | Gap or choice | Effect |
|---|---|---|
| G-150 | Closed 2026-12-20 (014.2): a made-up address is asked for first, and a site that answers it keeps only its home page. The user's own site, usesupportiq.com (not a competitor, used as a sample one-page site), now gives one page. A site that blocks unknown addresses with a 403 still looks normal to the check | Fixed |
| G-151 | Closed 2026-12-20 (014.1) for new searches: only the site's own host and subdomains are saved. Pages already saved from another domain stay until the next search | Fixed in part |
| G-152 | The rate limit on `POST /competitors/{id}/discover` is per client address, not per user, and refused requests count | Users behind one address share 5 a minute |
| G-153 | The scan hold after a change of website compares a job's database time with the application clock | A scan may start or wait one tick early or late |
| G-154 | Only the development queue (Celery and Redis) was tried with real sites, 2026-12-20; real QStash needs a public address (007.7) | Signed delivery, retries and deduplication of numbered searches are unproven in production |
| G-155 | Real discovery takes 25 to 51 seconds a site; Giga once hit a TLS handshake timeout on a sitemap URL and was still found | Well inside the 120 seconds, but slow sites will use more of it |
| G-156 | Reports know nothing about the user's own product. The prompt asks for Opportunities and Threats "for the reader's company", but the profile holds only a `company` name that nothing reads, so both quadrants are written for an imagined software company. Found 2026-12-21 | Opportunities and Threats are guesses. Closed by spec 015 (2026-12-21) |
| G-157 | Reports written against a product leaked it into the Executive Summary and Trends, citing the product's page for claims about the competitor. Found 2026-12-21 | Closed 2026-12-21. The cause was the analysis step: its comparisons were kept by the formatter. Both prompts now confine the product (the analysis puts it in one 'Against <product>' part; the report allows it only in Opportunities and Threats). A third real report on Giga under SupportIQ mentioned it only in Opportunities and Threats, cited [10][11] nowhere else, and had no "may not be supported" warning. One run only: the warning appeared in the two earlier runs, so watch it |
| G-158 | After the analysis-prompt fix, 4 of 5 real reports kept the product to Opportunities and Threats; Helply under SupportIQ (2026-12-21) put two sentences in Trends, citing [15], [16] | Closed 2026-12-21: `check_product_sections` fails a report that names or cites the product outside those two sections; it is rewritten (up to 2 times), then shown with a warning. Run on the seven saved reports it flags the three that leaked and passes the four that did not. The Groove sources in that report were relevant: helply.com says it is the new name of Groove. Reports are in `rough/reports-2026-12-21-giga-for-supportiq/` |

## Recorded elsewhere

- Product limits: the `Known gaps` section of each [feature story](features/).
- Slices still open (001.8, 002.6) and history: [checklist](checklist.md), under `Revisions`.
- Earlier open items: [refactor list](REFACTOR_TODO.md).

## Report resend (spec 017)

| # | Gap | Effect |
|---|---|---|
| G-160 | Nothing tells the user a report was not emailed; `delivery_status` shows it only when they read their reports | A user who never reads the report never learns of it. A frontend badge or a digest would close it |
| G-161 | Alert emails cannot be resent and show no status | A given-up alert is only in the log |
| G-162 | Every resend ask counts towards `RESEND_REQUESTS_PER_HOUR` (5), including refused ones | A user clicking a pending report's resend repeatedly can reach 429 |
| G-163 | The resend was tested only with a stand-in mail server and queue; no real resend has been sent | Behaviour with Resend and QStash is unconfirmed (as G-12) |
| G-164 | Production sends over SMTP; Resend is commented out until there is a verified domain (2026-12-30). SMTP has no idempotency key, and real SMTP from Vercel is untried | A retried job can send an email twice; a mailbox's daily send limit applies |
| G-165 | On Vercel the dependencies are installed when a function starts cold (seen in the logs at the first deploy, 2026-12-30) | The first request after a quiet period is slow |
