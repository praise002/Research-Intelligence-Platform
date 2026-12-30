# ARCIP Refactor TODO

Audit date: 2026-11-26, against `main` at `78d44d2` plus the uncommitted working tree.

**Evidence tags:** `[run]` = reproduced by running the code offline. `[read]` = found by reading it.
Nothing was tested against a live Postgres, Redis or external API.

## Structure decision

Keep `src/<domain>/` with flat `models.py`, `repository.py`, `router.py`, plus `service.py`,
`schemas.py`, `dependencies.py`, `exceptions.py`, `errors.py` as needed.
Flow: router -> service -> repository. No nested sub-packages, no `src/core/` move.

Style source: the `fastapi-ai-backend-style` skill. `fastapi-coding-style` is not used.

- Services take repositories in `__init__` (with a default) and receive `session` and `redis` as method parameters.
- Repository methods take `session` as the last parameter and only `flush()`; the service commits.
- Dependencies use `Annotated[T, Depends(...)]`, with providers in `dependencies.py`.

Ideas borrowed from `fastapi-coding-style`, only where the main skill says nothing: `limit`/`offset`
pagination with `meta`, and requirement IDs cited in comments.

## Phase 0: Baseline

- [x] **R-00** Review and commit the uncommitted work (state, prompts, exception cleanup) as its own commit, after R-07.

## Phase 1: Broken now (spec 001)

- [x] **R-01** `[run]` `GET /competitors/{id}` response cannot be built: `CompetitorRead.sources` does not match the model's `competitor_sources`. POST and PATCH use the same schema, so they fail after the row is written. Eager-load the sources too (`selectinload`), since lazy loading fails under async. `competitors/schemas.py`, `repository.py`
- [x] **R-02** `[run]` `REDIS_URL` is a `ClassVar`, so the environment value is ignored. `config.py:59`
- [x] **R-03** `[run]` Local email raises `TypeError`: `send_email` calls `_send_via_fastmail` without `template_name`. In the Google callback this happens after the user is saved, and shows as "Google authentication failed". `mail.py`
- [x] **R-04** `[run]` `import src.schedule.schemas` raises `TypeError`: the field `time` shadows the type `time`. `ScheduleRead.time` also differs from the model's `scheduled_time`. `schedule/schemas.py`
- [x] **R-05** `[run]` `src.utils.cache` cannot be imported (`from providers.redis_client`). `utils/cache.py`
- [x] **R-06** `[run]` Google sign-up rejects two-word first names and accounts with no family name. `UserBase.validate` also shadows a Pydantic method. `auth/schemas.py`
- [x] **R-07** `[run]` `router_v1.yaml` is invalid YAML, and its output values (`scheduled`...) fail `RouterOutput` (`WF1`...). Delete both with `call_router` (D7). `query_generator_v1.yaml` sends a TODO note to the model; remove it.
- [x] **R-08** `[run]` pytest cannot start: `pytest.ini` names a warning class the installed pytest lacks. The tests belong to an older auth design (`Otp`, `auth.redis`, `config.Config`). Delete them with `conftest2.py` and write a new `conftest.py`.
- [x] **R-09** Deploy on Vercel: add `vercel.json` and the entrypoint, run migrations as a deploy step, remove `railway.json`, the production `Dockerfile` and `scripts/runner.sh` (D9). Keep Compose for local Postgres and Redis. *(Config written; not yet deployed.)*
- [x] **R-10** `[run]` `TrustedHostMiddleware` rejects any real domain (400), and `.ngrok-free.app` needs `*.`. Move allowed hosts to settings, including the Vercel domains. `middleware.py:69`

## Phase 2: Security and correctness

- [x] **R-11** `[run]` `/admin` is open without authentication. Remove the mount until it has an auth backend. `main.py:99-105`
- [x] **R-12** `[run]` Server-side request forgery: private addresses such as `169.254.169.254` are accepted as competitor URLs and then fetched. Block private, loopback and link-local targets, including after redirects and for sitemap entries. `competitors/`
- [x] **R-13** `[read]` Token refresh does not recheck that the user is active or reload the role, and two concurrent refreshes can both succeed. Reload the user; rotate only if `SREM` removed the old JTI. `auth/router.py`
- [x] **R-14** `[read]` Redis session TTL is 90 days, refresh token expiry is 7. Derive one from the other. `auth/service.py`
- [x] **R-15** `[read]` Access and refresh tokens are sent in the redirect query string. Use a one-time code exchange, or at least a URL fragment. `auth/router.py`
- [x] **R-16** `[read]` Session middleware reads `SECRET_KEY` through `decouple`, bypassing settings; settings would generate a random default. One required setting. `middleware.py:53`
- [x] **R-17** `[run]` PATCH accepts `null` for required columns (competitor `name`, profile `first_name`), and competitor `main_url` is not validated on update.
- [x] **R-18** `[read]` Duplicate competitors are prevented only by a read-then-write. Add a unique constraint on (`user_id`, `name`) and map the integrity error to 409.
- [x] **R-19** `[read]` Adding a competitor commits before discovery and runs discovery inside the request with no overall timeout. Add a time limit now; move to a QStash job in spec 004.
- [x] **R-20** `[read]` `delivered_at`, `started_at`, `completed_at`, `last_scraped_at` are timezone-naive columns. Make them `timestamptz` (migration).
- [x] **R-21** `[run]` The PII phone pattern redacts dates and large numbers, which destroys pricing evidence. `agent/input_guards.py`
- [x] **R-22** `[run]` LLM calls are tried 3 times on HTTP 400. Connection errors and timeouts are not retried, `LLM_TIMEOUT` is unused, and the SDK's own retries stack on top. `providers/llm_client.py`
- [x] **R-23** `[read]` Use OpenAI and Gemini directly (D2). Model defaults are still OpenRouter names (`anthropic/...`) that the client cannot reach, so it works only through `.env` overrides. Change the defaults, remove the `OPENROUTER_*` settings, update `.env.example`, and select the provider from config rather than the model name prefix. `config.py`, `providers/llm_client.py`
- [x] **R-24** `[read]` Remove the Tavily and Apify clients, their settings and requirements (D10, D11). Serper retries every failure including 4xx: retry transient errors only, using the retry settings. `providers/`

## Phase 3: Style refactor (spec 002)

- [x] **R-25** One base exception with `message` and `error_code`; replace the repeated handler blocks with `create_exception_handler(status)`.
- [x] **R-26** Services and dependencies import exceptions from `exceptions.py`, not `errors.py`.
- [x] **R-27** Success envelope `{status, message, data}` on every route (D1; **breaking** for auth, profile, competitors). Errors stay `{status: "failure", message, err_code}`. Keep the current validation error body and make `custom_openapi` match it (they disagree today).
- [x] **R-28** Repositories `flush()`, never `commit()`; the service commits. `base_repository.py`, `auth/`, `profile/`
- [x] **R-29** Pass `session` to service and repository methods instead of binding it in `__init__` (competitors does this today). Inject repositories into services; remove module-level `_repo`, `_service`, `_user_service`; move providers into `dependencies.py`; use `Annotated` dependencies.
- [x] **R-30** Routers call services only (`list_competitors` calls the repository). Move the OAuth callback branching into `AuthService`.
- [x] **R-31** `StrEnum` in each domain's `enums.py`, keeping current member names and values, so no data migration. Resolve `is_admin` vs `role`.
- [x] **R-32** One shared module sets `SQLModel.metadata`; repositories import models from their domain, not `db/models.py`.
- [x] **R-33** Pagination becomes `limit`/`offset` with `meta {total, limit, offset}`; apply to competitor list.
- [x] **R-34** Every route has `response_model`, `summary`, `description`, `responses`; fix auth examples (`error_code` vs `err_code`).
- [x] **R-35** structlog everywhere (replace `logging` calls); set a request ID in middleware; stop logging a stack trace for each bad token.

## Phase 4: Cleanup

- [x] **R-36** `main.py`: single `setup_logging()`, remove the empty `init_db`, `echo=True` off outside local, one module-level sessionmaker.
- [x] **R-37** Rate limits must be shared across serverless instances: use Upstash Redis storage and attach limits to auth routes.
- [x] **R-38** One Redis client owned by `lifespan`; merge the two wrappers' connection handling.
- [x] **R-39** Remove root `requirements.txt`; add `mypy` to `dev.txt` or drop it from `scripts/lint.sh`; add `pyproject.toml` ruff config.
- [x] **R-40** Makefile: remove the Celery targets and the `mjml` target (script missing); `ureqn` must not overwrite `dev.txt`.
- [x] **R-41** Guard thresholds read from settings (`output_guards.py` duplicates them).
- [x] **R-42** `.agents/skills` and `.claude/skills` target a different project (a clinic booking API). Replace with ARCIP `implement` and `verify` skills, or delete.
- [x] **R-43** Add `CLAUDE.md` (structure decision, commands, spec workflow), write `README.md`, add CI. *(CI written; not yet run on GitHub.)*

## Hosting and provider changes (spec 001)

- [x] **R-44** Connect to Neon: pooled URL with SSL, no application-side pool, asyncpg prepared statement cache off. `db/database.py`, `migrations/env.py` *(Tested by URL handling only, not against Neon.)*
- [x] **R-45** Remove Celery: `celery_config.py`, Compose services, settings exports and requirements.
- [x] **R-46** Upstash Redis: accept a `rediss://` URL; do not depend on a long-lived connection. *(Tested by URL handling only, not against Upstash.)*
- [x] **R-47** Move the Firecrawl API key from `rough/firecrawl.md` to `.env`; replace it if the file was shared.

## Decided

| # | Question | Decision (2026-11-26) |
|---|---|---|
| D1 | Change response shapes (R-27)? | Yes |
| D2 | LLM route (R-23) | Direct OpenAI and Gemini |
| D3 | Workflow naming | `JobType` values `scheduled`, `on_demand`, `alert_scan`; drop `WF1-3` |
| D4 | What the evaluator grades | The formatted report. A failed grade returns to the synthesiser, then the formatter runs again; feedback goes to both. At most 2 retries, then send with a warning |
| D5 | Alert scans | Short path: compare with the last report using a cheap model and alert only on important changes; no full report |
| D6 | Prompt format | `build_<use_case>_prompt()` functions replace the YAML files (spec 003) |
| D7 | Router step | Plain code maps `trigger_source` to `JobType`; no router model, and `ROUTER_MODEL` is removed |
| D8 | Approval before delivery | None: reports are emailed automatically, with star feedback and visible warnings |
| D9 | Hosting | Vercel, Neon, Upstash Redis; backend only in this repository |
| D10 | Search and extraction | Serper for search (the 10,000 Firecrawl credits are treated as one-time), `trafilatura` for pages, Firecrawl as backup |
| D11 | Social data | Reviews and Reddit through search, Hacker News, Bluesky; no Apify or X |
| D12 | Deduplication | pgvector, shared with the similar-query cache |
| D13 | Background jobs (revised 2026-11-29) | QStash in production, Celery with Redis in development. Earlier: QStash replaced Celery everywhere |
| D14 | MVP | No separate MVP; build the full design |
| D15 | Grading | openevals for LangSmith evals and as the runner for the report evaluator's rubric; the app's own prompts stay as functions |
| D16 | Embeddings | OpenAI `text-embedding-3-small` for pgvector deduplication and the similar-query cache |
| D17 | Default evaluator model (2026-11-28) | OpenAI `gpt-6.1-terra`, replacing Gemini: `gemini-2.5-flash` retires on 2026-12-01 and `gemini-3.8-flash` kept returning 503. A different model from the writer, but the same provider |
| D18 | No usable sources (2026-11-28) | The run fails with `ResearchJobError`; no report is written |
| D19 | `trigger_source` values (2026-11-28) | `api` to `on_demand`, `schedule` to `scheduled`, `alert` to `alert_scan` |
| D20 | robots.txt and the backup (2026-11-28) | Protego parses robots.txt; 401, 403, 429, 5xx or no answer means closed. Firecrawl calls are counted in Redis and stop at `FIRECRAWL_CREDIT_LIMIT` (default 9000 of 10,000) |
| D21 | Languages in page discovery (2026-11-28) | English first: other-language sitemaps are skipped, other-language pages rank last, and `/en-gb/x` counts as `/x` |
| D22 | Pages that refuse readers (2026-11-28) | For review and community searches, the search title and excerpt stand in, labelled as an excerpt; nothing is fetched against robots.txt |
| D23 | Relevance (2026-11-28) | One cheap-model call per round names off-topic sources; credibility stays rule-based (own site 1.0, press and review sites 0.9, others 0.6, video and document sites 0.2) |
| D24 | Caches (2026-11-28) | Redis for exact repeats of searches and pages; pgvector reuses results of a similar query (0.90 or more) about the same competitor, first round only, for 24 hours |
| D25 | Quality gate (2026-11-28) | A score under 4.0 or a failed rule check retries; one factual correction per attempt; warnings head the report and never show the score |
| D26 | Saved pages (2026-11-28) | Research starts from up to 5 of the competitor's saved pages; they are trusted as its own, so the relevance check does not judge them |
| D27 | Daily research limit (2026-11-28) | A day is 24 hours from the user's first run, counted in Redis. Only runs for an owned competitor count; if the count cannot be checked, no job is created |
| D28 | Where a finished report goes before spec 005 (2026-11-28) | The job saves a `Report` row, one per job; reading and email come with 005 |
| D29 | Discovery state (2026-11-28) | A competitor has `discovery_status`: pending, discovering, ready or failed. If it cannot be queued, the competitor is kept as failed |
| D30 | Job steps and queue messages (2026-11-29) | Steps are gather (one search round), summarise, write, check and evaluate: 5 to 13 messages a job. A step has 270 seconds |
| D31 | Repeats and failures (2026-11-29) | A message names a job and step number; a row lock and a 300-second lease allow one run. Attempts are counted in the database, 3 per step, 60 seconds apart; a run without usable sources fails at once. The same rules serve Celery and QStash |
| D32 | Report email (2026-11-29) | Sent by its own queued job after the report is saved, with the same 3 attempts, 60 seconds apart, as D31; after that it is logged and the report is kept unsent. Resend gets an idempotency key. Reports saved before delivery existed are not emailed |
| D33 | Unsent report emails (2026-11-29) | A report is marked `email_pending` until sent or given up. A sweep every 15 minutes queues pending reports older than 15 minutes that nothing is sending: Celery beat in development, a QStash schedule in production (to be created with hosting) |
| D34 | Spec 006 open questions (2026-11-29) | Approved with the proposed answers, confirmed by the user: alert scans run daily, and run now counts toward the daily manual limit |
| D35 | Timers (2026-11-29) | Celery beat in development, QStash schedules in production, as for job queues (D13) |
| D36 | Schedule defaults (2026-11-29) | A user who never saved a schedule sees weekly, Monday 08:00 UTC, paused; nothing runs until they activate it. Times are HH:MM in the schedule's zone. Changing to daily clears the weekday; changing back to weekly sets Monday |
| D37 | Once a day (2026-11-29) | A schedule starts at most once per date in its time zone, and a change never makes a run due within 20 hours of the last one (the gap stops time zone switching; so moving a time much earlier can skip a day). A time skipped by daylight saving runs just after; a repeated one runs the first time only. Missed runs are made up once |
| D38 | Run now (2026-11-29) | One on-demand job per competitor, each using a daily run; with too few left it is refused (429) and none is used. Jobs that cannot be queued are marked failed and still counted. Scheduled jobs use no daily runs |
| D39 | Dispatch and staggering (2026-11-29) | A timer every `SCHEDULE_GROUP_INTERVAL_MINUTES` saves the jobs of due schedules, each with a release time that puts at most `SCHEDULE_GROUP_SIZE` in one interval, and queues those whose time has come. Celery beat in development, a QStash schedule in production (D35) |
| D40 | Who is scanned (2026-11-29) | Only competitors of enabled users with an active schedule, and with a report. Pausing the schedule stops alerts |
| D41 | Alert scans (2026-11-29) | A scan is an `alert_scan` job of one step, started at most every 24 hours in the room research leaves in the current group. It reads the saved pages, one news and two opinion searches and community posts, without caches. Sources unchanged since the report or the last scan are not judged. Each change is one alert and one email, at most 5 a scan |
| D42 | Backup page reading in scans (2026-11-29) | Alert scans keep using Firecrawl when a page cannot be read, accepting that its one-time credits are spent faster |
| D43 | Pause (2026-11-29) | Pausing cancels the user's scheduled jobs and scans that are still waiting their turn, marked `cancelled`. Jobs already queued or running, run-now jobs and emails of saved results go on. Resuming does not restore them; a cancelled scan is due again at once |
| D44 | Metrics (2026-11-29) | Sentry for errors and LangSmith for model traces; no Prometheus or Grafana |
| D45 | Fast failure (2026-11-29) | No circuit breaker: short timeouts, the existing limited retries and a report to Sentry (R-OPS-8) |
| D46 | Cost alert recipient (2026-11-29) | Email to `ADMIN_ALERT_EMAIL`; if empty, the crossing is only logged and reported to Sentry |
| D47 | What is cost (2026-11-29) | Dollars are model calls only; searches and Firecrawl credits are stored as counts |
| D48 | When cost is checked (2026-11-29) | With the 15-minute sweep, at most one alert per calendar month (UTC); the month just ended is checked too. A failed email is tried again at the next sweep |
| D49 | Where cost is kept (2026-11-29) | On the job and in a monthly total that names no user, so deleting jobs does not lower the month. Every attempt counts, failed ones too |
| D50 | Evaluation slices (2026-11-29) | First the review list and a run scoring faithfulness (0.90) and relevance (0.85) on average; recall, source precision, alerts and findings E-1 to E-16 follow in 007.3b |
| D51 | Golden data (2026-11-29) | Sources are captured once per competitor and kept in `evals/golden_dataset/snapshots`; known facts are drafted from them and count only once a person confirms them. Three competitors to start |
| D52 | Admin access to report text (2026-11-29) | Only reports on the review list (below 4.0, or rated 2 or less), each reading logged. The score is in no response (R-REP-6); the list gives the reasons |
| D53 | Evaluation judge (2026-11-29) | The OpenAI evaluator model, without fallback; it shares a provider with the writer (E-3) |
| D54 | Retention (2026-11-29) | Daily at 03:00 UTC: reports and alerts after 12 months, finished jobs after 90 days |
| D55 | Last report (2026-11-29) | Each competitor's newest report is kept however old, so alert scans keep working |
| D56 | Account deletion (2026-11-29) | The account is disabled at once (signed out, schedule paused, unfinished jobs cancelled, unsent emails dropped) and erased after 30 days |
| D57 | Restoring (2026-11-29) | Signing in with Google within the 30 days restores the account; the schedule stays paused |
| D58 | Admin accounts (2026-12-19) | A separate `admin_user` table with `is_superuser` and its own login, as SupportIQ has; `user.role` removed |
| D59 | Password sign-in (2026-12-19) | SupportIQ's flow without two-step login; tokens stay in the response body |
| D60 | Sign-out (2026-12-19) | Tokens belong to a session in Redis, so signing out cancels access tokens too, at one read per request |
| D61 | Audit logs (2026-12-19) | SupportIQ's two tables without tenant, reason or values; append-only by database trigger; kept 2 years |
| D62 | Audit rows of erased accounts (2026-12-19) | Kept, with the email blanked in the erasing transaction |
| D64 | Alerts switch (2026-12-25, spec 018) | `schedule.alerts_enabled` (default true) extends D40: a scan needs an active schedule and alerts on. Turning it off cancels waiting scans only; reports are unaffected |
| D65 | Restored flag (2026-12-25, spec 019) | `login`, `verify-email` and `token/exchange` return `SignInData` (token pair plus `restored`). Computed by `AuthService.restore_if_pending`; Google stores it with the tokens under the one-time code, never in the redirect. Refresh, change-password and admin login keep `TokenPairData` |
| D63 | Ids (2026-12-19, spec 012) | Integer `id` primary key inside the database; a unique `uuid` is all the outside sees |
