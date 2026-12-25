---
doc: checklist
---

# Build Checklist

The progress tracker read and updated by the `implement` and `verify` skills. Specs hold the
requirements; `REFACTOR_TODO.md` holds item detail and decisions. Each slice carries the same fields.

| Spec | Approval |
|---|---|
| 001 Stabilise | approved 2026-11-26 |
| 002 Conventions | approved 2026-11-28 |
| 003 Research pipeline | approved 2026-11-28 |
| 004 Research jobs | approved 2026-11-28 |
| 005 Reports and delivery | approved 2026-11-29 |
| 006 Schedules and alerts | approved 2026-11-29 |
| 007 Operate | approved 2026-11-29 |
| 013 Rediscovery | approved 2026-12-20 |
| 014 Real pages | approved 2026-12-20 |
| 015 Your products | approved 2026-12-21 (revised the same day) |
| 017 Report resend | approved 2026-12-22 |
| 018 Alerts switch | approved 2026-12-25 |
| 019 Restored flag | approved 2026-12-25 |

## Feature stories

One readable document per feature area in `docs/features/`, modelled on SupportIQ's. Written after
the feature is built, for technical and non-technical readers. They explain; specs remain the
contract. Each document has: a last-updated date and spec links; a table of contents; a story with
named characters following real situations; what it covers and leaves out; how it works; data model;
service layer; API reference; security; third-party services; edge cases; known gaps; status.

| Document | Covers | Slice |
|---|---|---|
| `README.md` | Index of the documents and their specs | 002.7 |
| `01-identity.md` | Google sign-in, tokens, profile | 002.7 |
| `02-competitors.md` | Competitors and page discovery | 002.7, updated by 003.3 |
| `03-research.md` | Research pipeline and background jobs | 003.9, updated by 004.5 |
| `04-reports.md` | Reports, email, search, ratings | 005.5 |
| `05-schedules-alerts.md` | Schedules and alerts | 006.5 |
| `06-operations.md` | Admin, tracing, evals, privacy, hosting | 007.6 |

## Spec 001: Stabilise

- [x] **001.1 Tests run**
  Becomes usable: `pytest` runs against real Postgres and Redis containers.
  Spec ref: AC-STB-2; R-02, R-08
  Build: new `conftest.py`, remove old tests, make `REDIS_URL` configurable.
  Verify (mechanical): `venv/bin/pytest -q`
  Check yourself: run the tests with Docker started.
  Commit: `test: add container-based test harness and read REDIS_URL from environment`

- [x] **001.2 Everything imports and loads**
  Becomes usable: every module imports and every prompt file parses.
  Spec ref: AC-STB-1; R-04, R-05, R-07, R-00
  Build: fix schedule schemas and cache import, remove the router prompt, commit the baseline.
  Verify (mechanical): `venv/bin/pytest tests/unit -q`
  Check yourself: `venv/bin/python -c "import src.schedule.schemas, src.utils.cache"`
  Commit: `fix: repair schedule schemas, cache import and prompts; remove model router`

- [x] **001.3 Competitors work and are safe**
  Becomes usable: add, view and update a competitor.
  Spec ref: AC-STB-3, 4, 5, 9; R-01, R-12, R-17, R-18, R-19
  Build: return sources, unique name per user, reject null updates, block private addresses, time-limit discovery.
  Verify (mechanical): `venv/bin/pytest tests/integration/competitors -v`
  Check yourself: add a competitor in `/api/v1/docs` and see its pages listed.
  Commit: `fix(competitors): return sources, prevent duplicates and block private addresses`

- [x] **001.4 Times store correctly**
  Becomes usable: job and delivery times can be saved with a time zone.
  Spec ref: R-20
  Build: migration to `timestamptz`; may share the 001.3 migration.
  Verify (mechanical): `venv/bin/pytest -q`; `alembic downgrade -1` then `upgrade head`
  Check yourself: the columns show a time zone type in the database.
  Commit: `fix(db): store timestamps with time zone`

- [x] **001.5 Sign-in is reliable**
  Becomes usable: Google sign-up for any name; refresh and logout behave.
  Spec ref: AC-STB-6, 8; R-03, R-06, R-13 to R-16
  Build: mail call, name rules, refresh checks, token lifetimes, callback tokens, session secret.
  Verify (mechanical): `venv/bin/pytest tests/integration/auth -v`
  Check yourself: sign in with Google locally.
  Commit: `fix(auth): repair sign-up, email and token refresh`

- [x] **001.6 No open admin page**
  Becomes usable: `/admin/` is gone.
  Spec ref: AC-STB-7; R-11
  Build: remove the mount and the dependency.
  Verify (mechanical): `venv/bin/pytest -q`
  Check yourself: open `/admin/` and get 404.
  Commit: `fix: remove unauthenticated admin interface`

- [x] **001.7 Providers and guards behave**
  Becomes usable: retries only on temporary errors; pricing text survives redaction; unused services gone.
  Spec ref: AC-STB-10, 11, 14; R-21 to R-24, R-45, R-47
  Build: LLM and Serper retries, model config, PII pattern, remove Celery, Tavily and Apify, move the Firecrawl key.
  Verify (mechanical): `venv/bin/pytest tests/unit -v`
  Check yourself: search the project for `celery`, `tavily` and `apify`.
  Commit: `refactor(providers): fix retries and redaction; remove Celery, Tavily and Apify`

- **001.8 Deployed** (postponed; done by 007.7)
  Becomes usable: a preview deployment on Vercel with Neon and Upstash.
  Spec ref: AC-STB-12, 13; R-09, R-10, R-44, R-46
  Build: Vercel config, allowed hosts, Neon and Upstash connections, migration step.
  Verify (mechanical): `BASE_URL=<preview URL> venv/bin/python scripts/smoke.py`
  Check yourself: open `<preview URL>/health`.
  Commit: `build: deploy on Vercel with Neon and Upstash`

## Spec 002: Conventions

- [x] **002.1 One error and response shape**
  Becomes usable: every route answers in the same envelope.
  Spec ref: AC-CNV-3, 4; R-25 to R-27
  Build: base exception, handler factory, envelopes, OpenAPI validation shape.
  Verify (mechanical): `venv/bin/pytest -q`
  Check yourself: compare a success and an error in `/api/v1/docs`.
  Commit: `refactor: unify response and error shapes`

- [x] **002.2 Competitors is the reference domain**
  Becomes usable: a pattern to copy for later domains.
  Spec ref: AC-CNV-1, 2, 7; R-28 to R-30, R-33, R-34
  Build: transactions, injection, pagination, route documentation.
  Verify (mechanical): `venv/bin/pytest tests/integration/competitors -v`
  Check yourself: list competitors with `limit` and `offset`.
  Commit: `refactor(competitors): apply layering conventions`

- [x] **002.3 Auth and profile follow it**
  Becomes usable: the same pattern everywhere.
  Spec ref: AC-CNV-1, 2; R-28 to R-30, R-34
  Build: apply 002.2 to auth and profile.
  Verify (mechanical): `venv/bin/pytest -q`
  Check yourself: sign in and edit your profile.
  Commit: `refactor(auth, profile): apply layering conventions`

- [x] **002.4 Models and enums**
  Becomes usable: no data change.
  Spec ref: AC-CNV-5; R-31, R-32
  Build: `enums.py` per domain, shared metadata.
  Verify (mechanical): Alembic autogenerate reports no difference
  Check yourself: review the generated diff.
  Commit: `refactor(models): move enums and share metadata`

- [x] **002.5 Logging and app wiring**
  Becomes usable: request IDs in logs.
  Spec ref: R-35 to R-38
  Build: structlog, `main.py` cleanup, rate limits, one Redis client.
  Verify (mechanical): `venv/bin/pytest -q`
  Check yourself: make a request and find its ID in the logs.
  Commit: `refactor: consolidate logging, Redis and app setup`

- **002.6 Tooling and docs** (built; CI run postponed to 007.5)
  Becomes usable: CI checks every change.
  Spec ref: AC-CNV-6; R-39 to R-43
  Build: ruff config, Makefile, guard settings, `CLAUDE.md`, README, CI.
  Verify (mechanical): CI run passes
  Check yourself: open the CI run.
  Commit: `chore: add CI and project documentation`

- [x] **002.7 Stories for what is built**
  Becomes usable: you can read how sign-in, profile and competitors work.
  Spec ref: specs 001 and 002; format in `Feature stories` above
  Build: `docs/features/README.md`, `01-identity.md` and `02-competitors.md`.
  Verify (mechanical): every route, setting, file and link named in the document exists in the code; nothing unbuilt is described as working.
  Check yourself: read the story and check that it matches what you can do in the app.
  Commit: `docs: add identity and competitor feature stories`

## Spec 003: Research pipeline

- [x] **003.1 Model calls work**
  Becomes usable: one real model call succeeds for each role.
  Spec ref: R-PIP-8, 10; AC-PIP-7
  Build: fix model parameters, record tokens and cost, validate output and retry malformed output.
  Verify (mechanical): `venv/bin/pytest tests/unit/providers`
  Check yourself: run one approved real call and read its logged cost.
  Commit: `fix(llm): support configured models and record usage`

- [x] **003.2 A report from fake data**
  Becomes usable: the whole graph runs offline.
  Spec ref: R-PIP-1, 2, 8; AC-PIP-1
  Build: state, graph, nodes and prompt functions using fake clients.
  Verify (mechanical): `venv/bin/pytest tests/unit/agent`
  Check yourself: run the graph and read the report.
  Commit: `feat(agent): run the research graph with fake clients`

- [x] **003.3 Useful competitor pages**
  Becomes usable: a new competitor is saved with its 10 most useful pages.
  Spec ref: R-PIP-12; AC-PIP-8
  Build: read all discovered pages, rank them by address (home and pricing, then product and features, then changelog, news and blog, then the rest), leave out careers, contact, login and legal pages, keep 10. Update `docs/features/02-competitors.md`.
  Verify (mechanical): `venv/bin/pytest tests/integration/competitors`
  Check yourself: delete a competitor, add it again and check that pricing and product pages are listed.
  Commit: `feat(competitors): rank discovered pages by usefulness`

- [x] **003.4 Real search and pages**
  Becomes usable: sources come from the web.
  Spec ref: R-PIP-3, 5; AC-PIP-2, 3
  Build: query generation, Serper, `trafilatura`, Firecrawl backup, robots.txt, input guards.
  Verify (mechanical): `venv/bin/pytest tests/unit`
  Check yourself: collect sources for one competitor (asks first).
  Commit: `feat(agent): collect and clean web sources`

- [x] **003.5 Social and opinion sources**
  Becomes usable: reviews and discussions are included.
  Spec ref: R-PIP-4; AC-PIP-2
  Build: review and Reddit search, Hacker News, Bluesky, graceful failure.
  Verify (mechanical): `venv/bin/pytest tests/unit`
  Check yourself: see social sources in a run.
  Commit: `feat(agent): add review and community sources`

- [x] **003.6 Trusted, unique sources**
  Becomes usable: repeats and weak sources are dropped.
  Spec ref: R-PIP-6, 7, 13; AC-PIP-4, 5, 9
  Build: pgvector image and migration, scoring, deduplication, caches, search loop.
  Verify (mechanical): `venv/bin/pytest tests`
  Check yourself: run twice and see cached results.
  Commit: `feat(agent): score, deduplicate and cache sources`

- [x] **003.7 Quality gate**
  Becomes usable: weak reports are retried or flagged.
  Spec ref: R-PIP-9, 11; AC-PIP-5, 6
  Build: factuality check, openevals rubric evaluator, retry loop, output guards.
  Verify (mechanical): `venv/bin/pytest tests/unit/agent`
  Check yourself: force a low score and watch the retry.
  Commit: `feat(agent): evaluate reports and check citations`

- [x] **003.8 One real report**
  Becomes usable: the pipeline works end to end.
  Spec ref: AC-PIP-6, 7
  Build: a command that runs one competitor, with traces.
  Verify (mechanical): `python -m scripts.research <competitor-id>` (asks first)
  Check yourself: read the report and its LangSmith trace.
  Commit: `feat(agent): add end-to-end research command`

- [x] **003.9 Research story**
  Becomes usable: you can read how a report is researched and checked.
  Spec ref: spec 003; format in `Feature stories` above
  Build: `docs/features/03-research.md`.
  Verify (mechanical): every route, setting, file and link named in the document exists in the code; nothing unbuilt is described as working.
  Check yourself: read the story and check that it matches what you can do in the app.
  Commit: `docs: add research pipeline story`

## Spec 004: Research jobs

- [x] **004.1 Trigger research**
  Becomes usable: a job can be requested.
  Spec ref: R-JOB-1, 2, 6; AC-JOB-1, 2
  Build: research domain, daily limit, job status routes.
  Verify (mechanical): `venv/bin/pytest tests/integration/research`
  Check yourself: trigger a job in the docs page.
  Commit: `feat(research): trigger jobs with a daily limit`

- [x] **004.2 Signed job endpoints**
  Becomes usable: only the queue can run steps.
  Spec ref: R-JOB-3; AC-JOB-3
  Build: QStash client, signature check, Celery worker in Compose for development.
  Verify (mechanical): `venv/bin/pytest tests/integration/research`
  Check yourself: call a job endpoint without a signature.
  Commit: `feat(jobs): add signed queue endpoints`

- [x] **004.3 Pipeline in steps**
  Becomes usable: research runs in the background.
  Spec ref: R-JOB-4, 5; AC-JOB-4, 5, 7
  Build: state table, one endpoint per step, idempotency, failure handling.
  Verify (mechanical): `venv/bin/pytest tests/integration/research`
  Check yourself: trigger a job and watch it complete.
  Commit: `feat(jobs): run research as resumable steps`

- [x] **004.4 Discovery in the background**
  Becomes usable: adding a competitor is fast.
  Spec ref: R-JOB-7; AC-JOB-6
  Build: move discovery to a job.
  Verify (mechanical): `venv/bin/pytest tests/integration/competitors`
  Check yourself: add a competitor and see pages appear.
  Commit: `refactor(competitors): discover pages in a job`

- [x] **004.5 Research jobs story**
  Becomes usable: the research document explains triggering and background steps.
  Spec ref: spec 004; format in `Feature stories` above
  Build: extend `docs/features/03-research.md`.
  Verify (mechanical): every route, setting, file and link named in the document exists in the code; nothing unbuilt is described as working.
  Check yourself: read the story and check that it matches what you can do in the app.
  Commit: `docs: describe research jobs`

## Spec 005: Reports and delivery

- [x] **005.1 Reports are saved and read**
  Becomes usable: users see their reports.
  Spec ref: R-REP-1, 4, 6; AC-REP-2, 4, 6
  Build: reports domain: save, list, read.
  Verify (mechanical): `venv/bin/pytest tests/integration/reports`
  Check yourself: open a finished report.
  Commit: `feat(reports): save, list and read reports`

- [x] **005.2 Reports arrive by email**
  Becomes usable: a finished job sends the report.
  Spec ref: R-REP-2, 3; AC-REP-1, 7
  Build: template, delivery step with retries. The delivery step needs a send that reports failure (R-REP-3): `src/mail.py` only logs it today. Account emails stay best effort.
  Verify (mechanical): `venv/bin/pytest tests/integration/reports`
  Check yourself: receive one report email (asks first).
  Commit: `feat(reports): email finished reports`

- [x] **005.3 Search history**
  Becomes usable: old reports can be found.
  Spec ref: R-REP-4; AC-REP-3
  Build: full-text search and migration.
  Verify (mechanical): `venv/bin/pytest tests/integration/reports`
  Check yourself: search for a price.
  Commit: `feat(reports): search report history`

- [x] **005.4 Rate a report**
  Becomes usable: feedback is collected.
  Spec ref: R-REP-5; AC-REP-5
  Build: feedback routes.
  Verify (mechanical): `venv/bin/pytest tests/integration/reports`
  Check yourself: rate a report twice.
  Commit: `feat(reports): add star feedback`

- [x] **005.5 Reports story**
  Becomes usable: you can read how reports are delivered, found and rated.
  Spec ref: spec 005; format in `Feature stories` above
  Build: `docs/features/04-reports.md`.
  Verify (mechanical): every route, setting, file and link named in the document exists in the code; nothing unbuilt is described as working.
  Check yourself: read the story and check that it matches what you can do in the app.
  Commit: `docs: add reports story`

## Spec 006: Schedules and alerts

- [x] **006.1 Schedule settings**
  Becomes usable: users set their cadence.
  Spec ref: R-SCH-1; AC-SCH-1
  Build: schedule domain.
  Verify (mechanical): `venv/bin/pytest tests/integration/schedule`
  Check yourself: change and pause your schedule.
  Commit: `feat(schedule): manage research schedules`

- [x] **006.2 Scheduled runs**
  Becomes usable: reports arrive without asking.
  Spec ref: R-SCH-2, 3; AC-SCH-2, 3, 4
  Build: dispatcher, staggering, run now.
  Verify (mechanical): `venv/bin/pytest tests`
  Check yourself: set a time a few minutes ahead.
  Commit: `feat(schedule): dispatch due research`

- [x] **006.3 Change detection**
  Becomes usable: important changes are found.
  Spec ref: R-SCH-4, 5; AC-SCH-5
  Build: short scan path, comparison, alert email.
  Verify (mechanical): `venv/bin/pytest tests`
  Check yourself: scan after changing a test page.
  Commit: `feat(alerts): detect and email competitor changes`

- [x] **006.4 Read alerts**
  Becomes usable: users see past alerts.
  Spec ref: R-SCH-6; AC-SCH-6
  Build: alert routes.
  Verify (mechanical): `venv/bin/pytest tests/integration/alerts`
  Check yourself: open an alert.
  Commit: `feat(alerts): list and read alerts`

- [x] **006.5 Schedules and alerts story**
  Becomes usable: you can read how scheduled research and alerts work.
  Spec ref: spec 006; format in `Feature stories` above
  Build: `docs/features/05-schedules-alerts.md`.
  Verify (mechanical): every route, setting, file and link named in the document exists in the code; nothing unbuilt is described as working.
  Check yourself: read the story and check that it matches what you can do in the app.
  Commit: `docs: add schedules and alerts story`

## Spec 007: Operate

- [x] **007.1 Admin job logs**
  Becomes usable: admins see what ran.
  Spec ref: R-OPS-1; AC-OPS-1
  Build: admin domain with filters.
  Verify (mechanical): `venv/bin/pytest tests/integration/admin`
  Check yourself: filter failed jobs.
  Commit: `feat(admin): view job logs`

- [x] **007.2 Tracing and cost**
  Becomes usable: a job can be followed and costed.
  Spec ref: R-OPS-2, 5, 8; AC-OPS-2, 4
  Build: correlation IDs, budget alert, failure handling.
  Verify (mechanical): `venv/bin/pytest tests`
  Check yourself: find one job by its ID.
  Commit: `feat(ops): add correlation, cost alerts and failure handling`

- [x] **007.3 Evaluations**
  Becomes usable: report quality is measured.
  Spec ref: R-OPS-3, 4; AC-OPS-3
  Build: source snapshots, LangSmith and openevals run for faithfulness and relevance, review list.
  Verify (mechanical): `venv/bin/pytest tests/integration/admin tests/unit/test_evals.py`, then
  `python -m scripts.evaluate` in the api container (asks first)
  Check yourself: read the scores in LangSmith.
  Commit: `feat(evals): evaluate reports with LangSmith`

- [ ] **007.3b Evaluation depth**
  Becomes usable: you know what the reports miss and whether alerts are right.
  Spec ref: R-OPS-3; findings E-1 to E-16 in spec 007
  Build: checked known facts and fact recall, source precision, an alert set, work through the findings.
  Verify (mechanical): evaluation command (asks first)
  Check yourself: confirm the drafted facts against their sources.
  Commit: `feat(evals): score recall, sources and alerts`

- [x] **007.4 Retention and data rights**
  Becomes usable: data is expired, exported and deleted.
  Spec ref: R-OPS-6, 7; AC-OPS-5, 6
  Build: cleanup job, export, account deletion.
  Verify (mechanical): `venv/bin/pytest tests`
  Check yourself: export your data.
  Commit: `feat(privacy): add retention, export and deletion`

- [ ] **007.5 Ready to host**
  Becomes usable: CI passes and the install is small enough.
  Spec ref: R-OPS-9; AC-OPS-7
  Build: trim packages, run CI on GitHub, fix remaining minor findings.
  Verify (mechanical): CI run passes
  Check yourself: open the CI run.
  Commit: `chore: prepare for hosting`

- [x] **007.6 Operations story**
  Becomes usable: you can read how the platform is run and observed.
  Spec ref: spec 007; format in `Feature stories` above
  Build: `docs/features/06-operations.md`.
  Verify (mechanical): every route, setting, file and link named in the document exists in the code; nothing unbuilt is described as working.
  Check yourself: read the story and check that it matches what you can do in the app.
  Commit: `docs: add operations story`

- [ ] **007.7 Hosted**
  Becomes usable: the app runs on Vercel.
  Spec ref: R-OPS-9; AC-OPS-7
  Build: only when you decide to host: accounts, variables, migrations.
  Verify (mechanical): `BASE_URL=<url> python scripts/smoke.py`
  Check yourself: open `<url>/health`.
  Commit: `build: deploy`

## Spec 013: Finding pages again

- [x] **013.1 Honest discovery**
  Becomes usable: a site that is down shows `failed`, and no saved page is made up.
  Spec ref: R-DIS-1, 2, 12; AC-DIS-1, 2, 10
  Build: request the home page and guessed paths before saving them; drop pages `robots.txt` forbids.
  Verify (mechanical): `venv/bin/pytest tests -q -k discover`
  Check yourself: add a competitor at an address that does not answer.
  Commit: `fix(competitors): stop saving pages that do not exist`

- [x] **013.2 Find pages again**
  Becomes usable: a user can ask for a competitor's pages to be searched again.
  Spec ref: R-DIS-3 to 7, 11; AC-DIS-3 to 6
  Build: the route, the search number, its migration and replacing pages.
  Verify (mechanical): `venv/bin/pytest tests -q -k "discover or competitor"`
  Check yourself: call the route and read the competitor's pages.
  Commit: `feat(competitors): rediscover pages on request`

- [x] **013.3 Address changes**
  Becomes usable: changing a website drops the old pages and finds new ones.
  Spec ref: R-DIS-8 to 10; AC-DIS-7 to 9
  Build: on a host change, clear pages and scan memory, queue a search and hold back scans.
  Verify (mechanical): `venv/bin/pytest tests -q`
  Check yourself: change a competitor's address and read its pages.
  Commit: `fix(competitors): drop old pages when the website changes`

- [x] **013.4 Read `llms.txt` links**
  Becomes usable: the usual Markdown form of `llms.txt` finds pages.
  Spec ref: R-DIS-13; AC-DIS-11
  Build: read `[name](address)` and relative links; stop at 500,000 bytes.
  Verify (mechanical): `venv/bin/pytest tests -q -k discover`
  Check yourself: add a competitor whose `llms.txt` uses Markdown links.
  Commit: `fix(competitors): read markdown links in llms.txt`

- [x] **013.5 Always check the well-known pages**
  Becomes usable: a large site's pricing page is not missed when its sitemap is read only in part.
  Spec ref: R-DIS-14; AC-DIS-12
  Build: check the home page and guessed paths on every search and rank them with the listed pages.
  Verify (mechanical): `venv/bin/pytest tests -q -k discover`
  Check yourself: add a large site and read its pages.
  Commit: `feat(competitors): always check the well-known pages`

## Spec 014: Real pages

- [x] **014.1 Only the competitor's own website**
  Becomes usable: a page of another domain is never saved as the competitor's own.
  Spec ref: R-SIT-5 to 7; AC-SIT-6 to 8
  Build: keep pages on the same host or a subdomain (ignoring `www.`) in every step, before robots.txt is asked of them.
  Verify (mechanical): `venv/bin/pytest tests -q -k discover`
  Check yourself: add a site that lists another domain's pages, such as groovehq.com, and read its pages.
  Commit: `fix(competitors): keep only pages of the competitor's own website`

- [x] **014.2 Ask for a made-up address first**
  Becomes usable: a site that answers every address saves only its home page.
  Spec ref: R-SIT-1 to 4; AC-SIT-1 to 5
  Build: before trusting the common paths, request a made-up address; if it answers with success, trust the home page only.
  Verify (mechanical): `venv/bin/pytest tests -q`
  Check yourself: add any one-page site as a competitor (usesupportiq.com works as a sample, though it is the user's own product) and read its pages; there should be one.
  Commit: `fix(competitors): do not trust guessed pages on a site that answers everything`

## Spec 015: Your products in the report

- [x] **015.1 The product**
  Becomes usable: the user creates, lists, changes and deletes products, each with a website and a description.
  Spec ref: R-PRD-1 to 3, 9; AC-PRD-1 to 6, 12
  Build: a `product` table (one migration); the routes; the plan limit (`FREE_PRODUCTS` 1, `PAID_PRODUCTS` 5) and its place in the plan summary; the public-address check; audit by field name; data export and erasure.
  Verify (mechanical): `venv/bin/pytest tests -q`
  Check yourself: create two products through the API docs; the free plan refuses the second.
  Commit: `feat(products): add the user's own products`

- [x] **015.2 Competitors belong to a product**
  Becomes usable: every competitor is added to a product, and the same company can sit under two.
  Spec ref: R-PRD-4 to 8; AC-PRD-7 to 11
  Build: `product_id` on `competitor`, the name rule moved from the user to the product, the 409 on deleting a product that has competitors, and the migration that gives existing users one product.
  Verify (mechanical): `venv/bin/pytest tests -q`, and the migration up, down and up on a database that holds competitors.
  Check yourself: add the same competitor under two products; try to delete a product that has one.
  Commit: `feat(competitors): add every competitor to a product`

- [x] **015.3 Read a product's site when research starts**
  Becomes usable: research knows what the product's pages say.
  Spec ref: R-PRD-10 to 14; AC-PRD-13 to 16
  Build: discovery of up to 3 pages of the product's site, a 24-hour cache keyed by the product's uuid, the input guards, and a failure that becomes a warning; none of it counted as the competitor's sources.
  Verify (mechanical): `venv/bin/pytest tests -q`
  Check yourself: run research with a product site set, then again within a day and see that the site is not asked twice.
  Commit: `feat(research): read the product's own site when research starts`

- [x] **015.4 Use it in the report**
  Becomes usable: Opportunities and Threats compare the competitor with the product.
  Spec ref: R-PRD-15 to 20; AC-PRD-17 to 21
  Build: the product's facts as extra numbered sources labelled as the user's own; the Opportunities and Threats wording; the warning when nothing is known; the Sources marking; the product's name on the report.
  Verify (mechanical): `venv/bin/pytest tests -q`
  Check yourself: read a real report for one competitor under two products.
  Commit: `feat(reports): write Opportunities and Threats against the product`

- [x] **015.5 Feature story**
  Spec ref: the feature stories rule at the top of this file
  Build: update `docs/features/` for products, competitors and reports.
  Verify (mechanical): read it against the code.
  Commit: `docs: describe products, their competitors and the reports`

## Spec 016: Telling a competitor from a company with the same name

- [x] **016.1 A reference for the relevance check**
  Becomes usable: a page about another company with the competitor's name is dropped before the report.
  Spec ref: R-SAM-1 to 9; AC-SAM-1 to 6
  Build: cut a 600-character reference from the first saved page read in the run; pass it to `build_relevance_prompt` with the comparison and keep-when-unsure rules; keep it in later rounds; add `RELEVANCE_REFERENCE_CHARS`.
  Verify (mechanical): `venv/bin/pytest tests -q`
  Check yourself: read the relevance prompt for a competitor with and without saved pages.
  Commit: `feat(research): compare sources with what the competitor is`

- [x] **016.2 Replay and one real report**
  Becomes usable: G-115 has a measured result.
  Spec ref: AC-SAM-7
  Build: replay the saved 23-source inputs with the real model; run one real report on Giga; record both in G-115 and the PRD. Spends credits, so ask first.
  Verify (mechanical): `venv/bin/pytest tests -q`
  Check yourself: read the dropped sources' addresses in the replay.
  Commit: `docs: record the same-name check result`

## Spec 017: Telling the user a report was not emailed, and sending it again

- [x] **017.1 Delivery status**
  Becomes usable: a report says whether its email is sent, on its way or not sent.
  Spec ref: R-RSD-1, 11; AC-RSD-1, 2, 11
  Build: `delivery_status` on `ReportSummary` and `ReportRead`, derived from `delivered_at` and `email_pending`.
  Verify (mechanical): `venv/bin/pytest tests/integration/reports -q`
  Check yourself: read a report that was given up on.
  Commit: `feat(reports): show whether a report was emailed`

- [x] **017.2 Resend route**
  Becomes usable: a report that was not sent can be sent again.
  Spec ref: R-RSD-2 to 8, 10; AC-RSD-3 to 8, 10
  Build: `POST /reports/{id}/resend`, locked state change, queue message, 409 `report_not_resendable`, audit action `report.resent`.
  Verify (mechanical): `venv/bin/pytest tests/integration/reports -q`
  Check yourself: resend a given-up report with the dev worker running.
  Commit: `feat(reports): resend a report that was not emailed`

- [x] **017.3 Resend limit**
  Becomes usable: resends cannot be repeated without end.
  Spec ref: R-RSD-9; AC-RSD-9
  Build: `RESEND_REQUESTS_PER_HOUR` per user, 429.
  Verify (mechanical): `venv/bin/pytest tests -q`
  Check yourself: resend six times.
  Commit: `feat(reports): limit resends`

- [x] **017.4 Docs**
  Becomes usable: the story and gaps match.
  Spec ref: spec 017
  Build: update `docs/features/04-reports.md`, G-10 and G-45 in `docs/KNOWN_GAPS.md`.
  Verify (mechanical): every route and setting named exists.
  Check yourself: read the story.
  Commit: `docs: report resend`

## Spec 018: Switching alerts off while keeping scheduled reports

- [x] **018.1 Alerts switch**
  Becomes usable: a user keeps scheduled reports and stops alert scans and emails.
  Spec ref: R-ASW-1 to 9; AC-ASW-1 to 11
  Build: `schedule.alerts_enabled` (default true, migration), `PATCH /schedule` field, scan query filter, cancelling waiting scans.
  Verify (mechanical): `venv/bin/pytest tests -q`
  Check yourself: switch alerts off with an active schedule, change a test page, confirm no scan starts and the next report still arrives.
  Commit: `feat(schedule): switch alerts off while keeping scheduled reports`

- [x] **018.2 Docs**
  Becomes usable: the story and gaps match.
  Spec ref: spec 018
  Build: update `docs/features/05-schedules-alerts.md`, G-72 in `docs/KNOWN_GAPS.md`, D64 in `docs/REFACTOR_TODO.md`.
  Verify (mechanical): every field and route named exists.
  Check yourself: read the story.
  Commit: `docs: alerts switch`

## Spec 019: Telling the app an account was restored

- [x] **019.1 Restored flag**
  Becomes usable: a client can tell a person their account was restored.
  Spec ref: R-RST-1 to 6; AC-RST-1 to 9
  Build: `SignInData` schema, `restored` from `cancel_deletion` through login, verify-email and Google (kept in the login code), router response models.
  Verify (mechanical): `venv/bin/pytest tests -q`
  Check yourself: request deletion, sign in again, see `restored: true` in the answer.
  Commit: `feat(auth): say when signing in restored an account`

- [x] **019.2 Docs**
  Becomes usable: the story matches.
  Spec ref: spec 019
  Build: update the accounts and data-rights story in `docs/features/`, add a decision to `docs/REFACTOR_TODO.md`.
  Verify (mechanical): every field and route named exists.
  Check yourself: read the story.
  Commit: `docs: restored flag`

## Revisions

- The `implement` and `verify` skills were rewritten for ARCIP on 2026-11-28 (part of R-42; the other clinic-project skills remain).
- 001.3: page discovery moved from the service into `competitors/discovery.py`, with safe fetching in `providers/safe_http.py`, so private addresses are checked on every request and tests run offline.
- 001.3: an existing database with two same-named competitors for one user must be cleaned before the new migration.
- 001.3: adding a competitor can take about 15 seconds (discovery limit 20s); spec 004 moves it to a background job.
- 2026-11-28: at the user's request, every remaining refactor item was built in one run instead of one slice at a time, and spec 002 was approved by that request.
- 001.8 stays open until a Vercel preview with Neon and Upstash passes the smoke test; 002.6 until CI has run on GitHub.
- The unused hackathon skills were moved to `rough/skills-clinic-backup/` (R-42).
- Local development: Redis is `redis_reve_dev` on port 6385 (6380 is used by another project); the dev image is based on Debian bookworm.
- Hosting is postponed. 001.8 and 002.6 stay open and are closed by 007.5 and 007.7.
- 003.1: tokens and cost are logged per call, not yet stored; LangSmith traces (the rest of R-PIP-10) come with 003.8.
- 003.1: the default evaluator is now OpenAI `gpt-6.1-terra` (D17).
- 003.3 added after a real competitor was saved with careers and contact pages while product pages were cut off.
- 003.2: the graph is linear. The search loop (003.6), the retry loop, warnings, output checks and correction (003.7) are not in it yet.
- 003.2: the sources list is written by code, not by the model; the YAML prompts are replaced by functions in `agent/prompts/`.
- 003.2: a failing search or extractor stopped the run until 003.4; social sources are 003.5 (AC-PIP-2).
- 003.4 (2026-11-28): built before 003.3. The checklist was renumbered during the session and the implementer worked from the earlier numbering.
- 003.4: Protego (robots.txt) was added with the user's approval, with `trafilatura`. Firecrawl is called over HTTP, without its SDK.
- 003.4: the real run on Notion kept 10 of 25 pages; no page needed Firecrawl, so it is untested against the real API. Several news results were about other companies (query prompt since changed, not re-run; relevance scoring is 003.6).
- 003.4: search can return `google.com/goto` links, which robots.txt disallows, so those results are lost.
- 003.4: a failed search or unread page is recorded in `warnings`; showing it in the report is 003.7.
- Feature story slices added, following SupportIQ's `docs/features/`. A spec is finished when its story is written.
- 003.3 (2026-11-28): sitemaps filed under other languages are not fetched, and pages in other languages rank after English ones; English regional copies count as one page (D21).
- 003.3: on a very large site (Notion, about 134s to read every sitemap) the 20s limit allows only part of it. Pricing and product pages were saved, but often their `en-gb` copies.
- 003.5 (2026-11-28): two searches written in code (review sites, Reddit) run for every competitor, 7 searches in all. Refused opinion pages are represented by the search excerpt (D22).
- 003.5: Bluesky is searched on `api.bsky.app` without a key; `public.api.bsky.app` refuses searches. Community posts skip the language guess and need only 40 characters.
- 003.5: names that are ordinary words bring unrelated posts (Notion, Figma); relevance scoring is 003.6.
- 003.6 (2026-11-28): relevance check added to the slice and spec with the user's approval (R-PIP-13, D23). The first real runs dropped nothing; a clearer prompt dropped 3 of 3 off-topic and kept 5 of 5 on a fixed set (gpt-5.4-nano, no reasoning). Not yet re-run on a full list.
- 003.6: similar-query threshold lowered from 0.95 to 0.90 after real rewordings scored 0.917 to 0.927 (D24); not re-run since.
- 003.6: the dev database now runs `pgvector/pgvector:pg17`; a verified dump from before the change is in `rough/db-backups/`.
- 003.7 (2026-11-28): `openevals` 0.2.2 runs the grading rubric through the app's model client; newer releases would force LangChain upgrades. Not yet tried on the real API (003.8).
- 003.7: citations without a source and uncollected addresses are removed by code; warnings appear at the top of the report (D25).
- 003.8 (2026-11-28): saved competitor pages added to research (R-PIP-14, AC-PIP-10, D26) with the user's approval.
- 003.8: two traced real runs. The first (6.6 cents) lost the relevance and repeat checks to a network outage; the second (6.8 cents, 263s) kept 9 sources, all about the competitor. Both ended with the unsupported-claims warning; worth studying in 007.3.
- 003.9: story written. The features index (`docs/features/README.md`) and the competitors update named in 003.3 remain with 002.7.
- 002.7 (2026-11-28): index, identity and competitor stories written, including the page ranking named in 003.3. Writing them showed that `llms.txt` links in Markdown form are not read (not fixed).
- 004.1 (2026-11-28): the daily limit is a 24-hour window from the first run, counted in Redis (D27). Jobs stay pending until 004.3. `RedisClient.increment` now sets the count and its expiry in one transaction.
- 004.2 (2026-11-29): at the user's request development uses Celery, not the QStash development
  server (D13). QStash is called over HTTP without its SDK; publishing and signatures are tested only
  against stand-ins.
- 004.2-004.5 were built in one run at the user's request, with one verify and commit at the end.
- 004.3: steps, leases and attempts as D30 and D31. Reports are saved by the job (D28).
- 004.4: discovery status added (D29); `DISCOVERY_TIMEOUT_SECONDS` raised from 20 to 120.
- 004.3: one real run through the local worker (2026-11-29): 123s, 8 messages, about $0.066 in model
  calls. Its sources included a careers page and an unrelated company (Notion Capital); study in 007.3.
- Spec 004 verify (2026-11-29): a result that could not be saved left a job running for ever; fixed.
- 005.1: saving was already done by the job (D28, covered in `tests/integration/research/test_steps.py`); this slice added list and read. Search stays in 005.3.
- 005.2: delivery is its own queued job (D32). The real email in `Check yourself` has not been sent yet.
- 005.3: search is `q` on `GET /reports`, newest first; gaps in [KNOWN_GAPS](KNOWN_GAPS.md).
- 005.4: `POST` and `GET /reports/{id}/feedback`; a second rating is 409.
- Spec 005 verify (2026-11-29): 9 minor findings, all fixed; the unsent-email sweep (D33) was added.
- 006.1 (2026-11-29): `GET` and `PATCH /schedule`; a schedule is off until activated (D36). Nothing runs
  on it until 006.2.
- 006.2 (2026-11-29): due schedules start on a 5-minute timer and run now was added (D37-D39). A new
  migration adds the run times. No real scheduled run has been made (`Check yourself`).
- 006.3 (2026-11-29): daily scans, alert storage and alert email (D40, D41). Report email delivery
  moved to a base shared with alerts (`jobs/delivery.py`). No real scan has been made
  (`Check yourself`); the model's judgement is tested only with stand-ins.
- 006.4 (2026-11-29): `GET /alerts` (content shortened to 120 characters) and `GET /alerts/{id}`. No
  real alert has been opened yet (`Check yourself`).
- 006.5 (2026-11-29): story written; the index, the root README and stale lines in stories 02 to 04
  updated. Spec 006 slices are built but not yet verified or committed.
- 006 follow-up (2026-11-29): at the user's request pausing now cancels waiting jobs, with a
  `cancelled` job status and a migration (D43); scans keep the Firecrawl backup (D42).
- Spec 006 verify (2026-11-29): 2 major and 5 minor findings, all fixed; one new migration keys scan
  sources on a hash of the address.
- 007.1 (2026-11-29): `GET /admin/logs`, filtered by status, job type, competitor and creation time.
  Admins are made by editing the database. No real admin has opened it yet (`Check yourself`).
- 007.2 (2026-11-29): the job ID is the correlation ID in logs, Sentry and LangSmith; cost is stored
  per job and per month; one cost alert a month (D46-D49). A new migration. Nothing was sent to real
  Sentry, LangSmith or mail, and no real job has stored a cost (`Check yourself`).
- 007.3 split into 007.3 and 007.3b (2026-11-29, D50). 007.3 is built and tested offline; it stays
  unticked until snapshots are captured and a real evaluation has run (AC-OPS-3).
- 007.3 first real run (2026-11-29, experiment `baseline-c7c43a14`, dataset `arcip-golden-1f259e72`:
  Notion, Giga, Zendesk, 42 sources). Faithfulness 0.873, **below** the 0.90 bar (0.87, 0.87, 0.88);
  relevance 0.933, above 0.85. 66 model calls, $0.21. Ticked: the run reports both against their
  bars (AC-OPS-3); raising faithfulness belongs to 007.3b. 12 drafted facts await confirmation.
- 007.3b postponed at the user's request (2026-11-29); its facts are still unconfirmed. Golden
  snapshots are kept out of git.
- 007.4 (2026-11-29): daily cleanup, `GET /profile/export` and `DELETE /profile` with a 30-day grace
  period (D54-D57). A new migration. No real account has been exported or restored through Google, and
  production needs a QStash schedule for the cleanup.
- 007.6 (2026-11-29): story written before 007.5, at the user's request; 007.5 and 007.7 wait for the
  user's review. Stories 01 and 03 to 05, the index and the root README updated. 007.3b and 007.5
  change what the story says, so update it with them.
- Spec 008 (2026-12-19): 008.1 Google and sign-out gaps, 008.2 register and login, 008.3 password
  reset and change, 008.4 admin accounts. Built together, so their tests were not seen failing first.
  Real Google and real email were not tried (`Check yourself`). Verified 2026-12-19; the one major finding
  (register pre-hijack) is fixed.
- Spec 009 (2026-12-19): 009.1 audit tables, trigger and retention, 009.2 user actions, 009.3 admin
  actions and the two routes (D61, D62). Built together, so their tests were not seen failing first.
  Verified 2026-12-19 with 5 minor findings.
- Spec 010 (2026-12-19): 010.1 disable, enable, sessions, 010.2 user list and detail, 010.3 password
  reset, deletion and cancelling it, 010.4 costs. Built together, so their tests were not seen
  failing first. A new migration. No real admin has used the routes (`Check yourself`).
- Spec 011 (2026-12-19): 011.1 competitor cap, 011.2 runs per plan and refunds, 011.3 usage route,
  011.4 admin plan and reset routes. Built together, so their tests were not seen failing first.
  `ON_DEMAND_JOBS_PER_DAY` is replaced by the plan settings.
- Spec 012 (2026-12-19): integer keys inside, UUIDs outside. One change and one migration, because the
  foreign keys could not be half converted; its own tests were written after the code.
- Spec 013.1 (2026-12-20): discovery now checks the home page and guessed paths and obeys `robots.txt`; a site that does not answer ends `failed`, one that forbids everything ends `failed` after one attempt. The default test site answers 200, so tests that meant "everything missing" say so. The whole search, including the checks, stays inside `DISCOVERY_TIMEOUT_SECONDS` (listings 90%). Not run against a real site (`Check yourself`).
- Spec 013.2 (2026-12-20): `POST /competitors/{id}/discover` (202; 409 `discovery_in_progress`; 5 a minute per address, `DISCOVERY_REQUESTS_PER_MINUTE`). Each search has a number carried in its queue message (`run`, 0 when absent); a message of an earlier search changes nothing. A search lasting more than `DISCOVERY_STALE_MINUTES` (15) is taken to be lost. Old pages are replaced only by a search that listed pages. New migration `e3a5c7d9f1b4` adds `discovery_run` and `discovery_requested_at`; `run_discovery` now takes the search number. Not tried against the running app or a real queue (`Check yourself`).
- Spec 013.3 (2026-12-20): an edit that moves `main_url` to another website (host, ignoring `www.`, scheme, path and port) deletes the saved pages and the scan memory, bumps the search number and queues a search; the same website changes nothing else. A scan waits until a report from research asked for after the change exists (`website_changed_at`, migration `f5b7d9e1a3c6`, tested down and up). `update_competitor` now takes the queue. Not tried against the running app (`Check yourself`). Research already running at the moment of the change can still finish with the old site's content.
- Spec 013.4 (2026-12-20): `llms.txt` links in Markdown form (with titles, `<>`, several to a line) and relative links are read, as well as bare addresses; links such as `mailto:`, `#` and `javascript:` are skipped. Only the first 500,000 bytes are read, and a line cut by the limit is dropped. Not tried against a real site's file (`Check yourself`).
- Spec 013.5 (2026-12-20): every search also checks the home page and the four common paths; those that answer and that `robots.txt` allows are ranked with the listed pages, so a large site's missed pricing page is found (option B). Five more requests a search. A site that does not answer then keeps its listed pages. Spec 013 is built; `verify` and the commit are still to do.
- Spec 013 live check (2026-12-20): discovery tried on the competitors giga.ai, forethought.ai, usepylon.com and helply.com, and on usesupportiq.com (the user's own product, used only as a sample one-page site); the four competitors added through the running dev app and worker (10 pages each in 133s together); search again, the 409, a same-website edit and a move to groovehq.com and back all behaved as specified. Found G-150 and G-151.
- Spec 014.1 (2026-12-20): discovery keeps only pages on the competitor's host or a subdomain (ignoring `www.`), before ranking and before robots.txt is asked of them, so another domain is never contacted. Research still ranks whatever is saved, so pages saved earlier from another domain stay until a new search. Not tried on groovehq.com again (`Check yourself`).
- Spec 014.2 (2026-12-20): before the home page and common paths are trusted, one made-up address (`/arcip-no-such-page-<8 hex>`) is asked for, unless robots.txt forbids it; a site that answers it with success, also after redirects, keeps only its home page from that step. One request more a search. The shared test site `live_site` now has the five pages and answers 404 otherwise. Live: usesupportiq.com gives 1 page; the four competitors still give 10. Spec 014 is built; `verify` and the commit are still to do.
- Spec 015 (2026-12-21) approved: the user's own product (SupportIQ) enters reports through a website and a typed description; only Opportunities and Threats change; one product per user; a threat is a cheaper competitor or a feature the product's facts do not mention (G-156).
- Spec 015 revised (2026-12-21): one product per user became several; a product has many competitors and each competitor belongs to one product. 015.1 to 015.5 replace the earlier four slices. Approval is needed again.
- Spec 015 (revised) approved 2026-12-21.
- Spec 015.1 (2026-12-21): the `product` table and `/api/v1/products` (add, list, get, change, delete), a plan limit of `FREE_PRODUCTS` 1 and `PAID_PRODUCTS` 5 counted under the user's row lock, `products_used` and `products_allowed` in `/profile/usage`, audit rows `product.created`, `product.updated` (field names only) and `product.deleted`, and products in the data export and the erasure. `clean_name` and `clean_web_address` moved to `src/utils/text.py` so competitors and products share them. Migration `a6c8e0b2d4f7`. Nothing yet attaches a competitor to a product (015.2).
- Spec 015.2 (2026-12-21): `competitor.product_id` (not null, no cascade) and the name rule moved from the user to the product; `POST /competitors` requires `product_id` (422 without it, 404 for another user's or an unknown product); a product with competitors answers 409 `product_has_competitors`, with the product row locked so no competitor can be added meanwhile; the plan's competitor limit still counts all of a user's competitors; competitor responses carry `product_id`. Migration `b7d9f1c3e5a8` backfills one product per user who had competitors, named from `company` or "My product" (live on the dev database: the throwaway user's 4 competitors went under "My product"). The downgrade fails if two competitors of a user now share a name under different products. Tests that build a competitor by hand get their user's first product from a session-wide hook in `tests/conftest.py`; the route and the table are tested without it. Live check on the dev app: same company under two products, 422 without a product, 409 on a duplicate and on deleting a product that has competitors.
- Spec 015.3 (2026-12-21): a research job's state now carries the competitor's product (`id`, `name`, `website`, `description`). In the first gather round of a non-scan job, up to `PRODUCT_PAGE_LIMIT` (3) pages of the product's site are chosen by `ProductSiteReader` (same discovery as a competitor's, kept `PRODUCT_PAGES_TTL` (a day) under `product_pages:<product uuid>:<hash of the address>`), read through the same safe extractor, put through the input guards, and kept in `product_sources` with the first `PRODUCT_PAGE_CHARS` (1500) characters as their summary, with no model call. They are not in `raw_sources` or `validated_sources`, so they are never judged, counted or cited as the competitor's. A site that cannot be read, or gives no text, is one warning and the run goes on. Alert scans and later rounds read nothing. Nothing reaches a prompt yet (015.4). Live on the dev app: usesupportiq.com gave its home page (20.7s, then 0.0s from the cache, 5565 characters of text); giga.ai gave 3 pages (56.6s, then 0.0s). Research was not triggered for real: it spends model credits.
- Spec 015.4 (2026-12-21): the product's facts reach the report as extra numbered sources placed after the competitor's: first "Your description of <name>" (the typed description, through the injection and personal-data guards), then the pages read in 015.3, each labelled "(your product)" in the analysis, report and fact-check prompts so all three use the same numbers. A citation to them is kept; one past the last is removed. `## Sources` lists the competitor's first, then `### Your product`. They do not count towards the "recommended minimum 5" warning. With a product, the report prompt defines Opportunities (the competitor is weaker than the product, or leaves a gap it fills) and Threats (cheaper, or a feature the product's facts do not mention, worded "your pages do not mention it", never as a fact that the product lacks it). Without a product, or with one that has neither a website nor a description, the prompts stay as they were and the report opens with one "Describe your product" warning. Report and alert competitor summaries carry `product_name`. Existing graph tests now start from a described product so they see no such warning. Not run live: real research spends model credits.
- Spec 015.5 (2026-12-21): new story `docs/features/08-products.md`; products added to the README table; the research and report stories mention the product's pages, the extra sources, the warnings and `product_name`. Read against the code for routes, error codes and limits.
- Research waits for a competitor's pages (2026-12-21): `POST /research/trigger` answers 409 `competitor_not_ready` while a search for the pages is under way (`pending` or `discovering`, under `DISCOVERY_STALE_MINUTES`) and uses no run; "run now" and the schedule leave such a competitor out; a `failed` search is allowed and the report opens with a warning that its own pages were not found. Shared rule: `is_searching` in `src/competitors/pipes.py`.
- Scheduled runs and competitors still being searched (2026-12-22): a scheduled run includes a competitor whose pages are still being found, with a warning in its report; "run now" still leaves it out (option C of the verify finding).
- Spec 016 (2026-12-22) drafted, awaiting approval: the relevance check gets a 600-character reference cut from the competitor's own first saved page, so a page about another company with the same name is dropped (G-115). No new call, model or route.
- Spec 016.1 (2026-12-22): the relevance prompt gets a `<reference>`: the first 600 characters (`RELEVANCE_REFERENCE_CHARS`) of the competitor's first-ranked saved page among the sources read, found by `reference_for` in the new `src/agent/pipes.py` (also in later rounds, from the validated sources). With it the prompt adds a rule to drop a same-named company or product that is not the one described and to keep a source it cannot settle; without one the prompt is unchanged. No new call, model or route. The test of saved pages not being judged now looks at the sources section only. Tests written first (3 prompt tests and the graph test failed for the right reason); G-115 stays open until 016.2.
- Spec 016.2 (2026-12-22): replay on the saved 23 and 14 source batches gave the same kept sources with and without the reference (no wrong-company page in them to drop); on an invented set (2 plausible same-name tools, 1 photo app, 3 real Giga pages) the reference dropped the plausible ones in 5 of 6 draws and never a real page. One real report on Giga: 9 competitor sources, none obviously about another company (not opened), the product only in Opportunities and Threats. Files are in `rough/reports-2026-12-21-giga-for-supportiq/` (`run5-with-reference.md`, `replay-reference.json`). G-115 stays open.
- Spec 017.1 (2026-12-22): every report in a list or on its own carries `delivery_status` (`sent`, `pending`, `not_sent`), worked out by a property on `Report` from `delivered_at` and `email_pending`; no migration. Tests written first (4 failed on the missing field). Specs 017.2 to 017.4 remain. Note for 017.3: the existing `rate_limit` helper counts per minute and address, so the per-hour, per-user limit in R-RSD-9 needs a small new counter.
- Spec 017.2 (2026-12-22): `POST /api/v1/reports/{id}/resend` (202 with `id` and `delivery_status`; 409 `report_not_resendable`; 404 for another user's). `ReportService.request_resend` locks the report, checks it is `not_sent`, sets `email_pending`, zeroes the attempts, clears the lease, records `report.resent`, commits, then queues `report-delivery` with a dedup id of `resend-<uuid>-<seconds>`; a queue that is down is logged (`report.resend.queue_unavailable`) and the sweep queues it. Tests written first (8 of 9 failed on the missing route); the concurrency test uses the committing fixtures. R-RSD-8 and AC-RSD-8 reworded: the audit row names the user as every user row does, so "no address" could not hold. Running `tests/integration/reports` before `tests/integration/audit` fails an audit count test, because committing tests leave audit rows (the log is append-only); the normal order passes.
- Spec 017.3 (2026-12-22): `RESEND_REQUESTS_PER_HOUR` (5, per user) counted in Redis under `rate_limit:resend:<user uuid>` for an hour by the `limit_resends` dependency in `src/reports/dependencies.py`; the sixth ask is 429 `rate_limit_exceeded` and changes nothing. Every ask counts, refused (409) ones too. Tests written first (both failed on the missing setting and key).
- Spec 017.4 (2026-12-22): `docs/features/04-reports.md` gets the status, the resend, the new error codes and limit, and a changed story and gaps; G-10 and G-45 closed and G-160 to G-163 added in `docs/KNOWN_GAPS.md`. Spec 017 is built; `verify` and the commit are still to do.
- Spec 018 (2026-12-25): `schedule.alerts_enabled` (default true, new migration `c8e0a2b4d6f9`) settable through `PATCH /schedule` and shown by `GET /schedule`; `list_due_for_scan` also needs it true; turning it off cancels the user's waiting `alert_scan` jobs only (`lock_waiting_scans`). Only the first test was seen failing before the code; the rest were written in the same sitting. AC-ASW-11 (another user untouched) has no test of its own: the query filters by `user_id`.
