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
| 003-007 | not written |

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

- [ ] **001.8 Deployed**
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

- [ ] **002.6 Tooling and docs**
  Becomes usable: CI checks every change.
  Spec ref: AC-CNV-6; R-39 to R-43
  Build: ruff config, Makefile, guard settings, `CLAUDE.md`, README, CI.
  Verify (mechanical): CI run passes
  Check yourself: open the CI run.
  Commit: `chore: add CI and project documentation`

## Revisions

- The `implement` and `verify` skills were rewritten for ARCIP on 2026-11-28 (part of R-42; the other clinic-project skills remain).
- 001.3: page discovery moved from the service into `competitors/discovery.py`, with safe fetching in `providers/safe_http.py`, so private addresses are checked on every request and tests run offline.
- 001.3: an existing database with two same-named competitors for one user must be cleaned before the new migration.
- 001.3: adding a competitor can take about 15 seconds (discovery limit 20s); spec 004 moves it to a background job.
- 2026-11-28: at the user's request, every remaining refactor item was built in one run instead of one slice at a time, and spec 002 was approved by that request.
- 001.8 stays open until a Vercel preview with Neon and Upstash passes the smoke test; 002.6 until CI has run on GitHub.
- The unused hackathon skills were moved to `rough/skills-clinic-backup/` (R-42).
- Local development: Redis is `redis_reve_dev` on port 6385 (6380 is used by another project); the dev image is based on Debian bookworm.
