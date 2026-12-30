# ARCIP Feature Plan

The full product is being built; there is no separate MVP release. `DESIGN_SPEC.md` describes the
product. Where its stack differs from this file, this file wins. Older notes are in `rough/`
(not tracked by git) and are reference only. A plan for each feature, built and unbuilt, with a
review of the code, is in [plans/](plans/README.md).

## Stack

| Need | Choice |
|---|---|
| API | FastAPI on Vercel; this repository is backend only |
| Database | Neon Postgres with pgvector |
| Cache, sessions, rate limits | Upstash Redis |
| Background jobs and schedules | Upstash QStash in production; a Celery worker with Redis in development (D13) |
| Search | Serper |
| Page extraction | `trafilatura`; Firecrawl when a page needs JavaScript or extraction fails |
| Social and opinion data | Review sites and Reddit found through search, Hacker News, Bluesky. No Apify, no X |
| LLMs | OpenAI and Gemini directly |
| Agent | LangGraph |
| Email | SMTP (Resend once a sending domain is verified) |
| Evals and tracing | LangSmith, with openevals |
| Errors and metrics | Sentry and LangSmith (D44) |

## Features

| Feature | Includes | Spec |
|---|---|---|
| Accounts | Google sign-in, logout, profile | 001, 002 |
| Competitors | Add, edit, remove, key page discovery | 001-003 |
| Research pipeline | Queries, parallel collection, source scoring and deduplication, search retry loop, summaries, analysis, report, evaluator retry, input and output checks, factuality check | 003 |
| Reliability of AI calls | Backup model, retry on malformed output, token and cost logging | 003 |
| Research now | Trigger, 10 a day per user, job status, safe retries, resume after a failed step | 004 |
| Caching | Website and news caches, similar-query cache (pgvector) | 003, 004 |
| Reports | Email delivery, list, read, search, star rating and comment | 005 |
| Schedules | Daily or weekly, time zones, pause, run now, staggered groups | 006 |
| Alerts | Pricing, feature, news and social changes, checked periodically | 006 |
| Retention and data rights | 12-month report cleanup, user data export and deletion | 007 |
| Admin | Job logs with filters | 007 |
| Quality | Golden dataset and LangSmith evaluators, prompt A/B tests, review of low-scoring reports | 007 |
| Operations | Correlation IDs, Sentry, budget alert, database connection limits, fast failure, CI and deployment | 007 |
| Source etiquette | Respect robots.txt | 003 |

## Where the project stands

| Area | State |
|---|---|
| Auth, profile, competitors | Working, with the shared conventions |
| Models and first migration | All tables exist |
| Providers | LLM, Serper, Redis, page extraction and Firecrawl tested offline |
| Agent | The research pipeline runs end to end for real from a command, with checks, retries, cost totals and tracing |
| Reports | Saved, emailed, listed, searched and rated. No real report email sent yet |
| Alerts, schedule | Scheduled runs, daily alert scans and reading alerts. Nothing run for real yet |
| Research API and jobs | Request research and read job status; jobs and page discovery run in the background. Not tried with real QStash |
| Data rights | Daily cleanup, data export, account deletion with 30 days to restore. Production timer not created |
| Admin | Job logs with filters and cost (`GET /admin/logs`). Admins are set in the database |
| Operations | One ID per job in logs, Sentry and LangSmith; stored cost and a monthly alert; database timeouts. Not tried with real Sentry or mail |
| Quality | Admin review list; evaluation command for faithfulness and relevance. First run: faithfulness 0.87 (bar 0.90), relevance 0.93 |
| Tests, evals, CI | Tests and smoke test work; CI written but not yet run; first evaluation done |

## Workflow per feature

1. **Spec** in `docs/specs/NNN-name.md`: goal, scope, requirements (`R-<AREA>-n`), acceptance criteria (`AC-<AREA>-n`). Add its slices to `checklist.md`. Approve before coding.
2. **Skill:** `fastapi-ai-backend-style` for all code, including prompts, guardrails and LLM work. `fastapi-best-practices` and `fastapi` only for questions the main skill does not cover. LangSmith skills for tracing and evals.
3. **`implement`:** one slice from `checklist.md` at a time: failing test, code, passing test.
4. **`verify`:** check acceptance criteria with real test output before committing code; `/code-review` for larger changes.
5. **Close:** tick the checklist and todo items, record new decisions in `REFACTOR_TODO.md`, and write or update the feature story in `docs/features/`.

## Milestones (in order)

| Spec | Milestone | Depends on |
|---|---|---|
| [001](specs/001-stabilise.md) | Stabilise and make deployable | none |
| [002](specs/002-conventions.md) | Conventions refactor | 001 |
| [003](specs/003-research-pipeline.md) | Research pipeline | 002 |
| [004](specs/004-research-jobs.md) | Research jobs | 003 |
| [005](specs/005-reports.md) | Reports and delivery | 004 |
| [006](specs/006-schedules-alerts.md) | Schedules and alerts | 005 |
| [007](specs/007-operate.md) | Operate | 006 |

Specs 003-007 are approved. Hosting is postponed to 007.

## Notes for later specs

- **003:** build the graph against fake providers first. Keep two loop counters (`loop_count`, `eval_retry_count`). Use `JobType` names (D3). The evaluator grades the formatted report; retries return to the synthesiser with feedback to synthesiser and formatter (D4). Prompts are `build_<use_case>_prompt()` functions (D6). `trigger_source` maps to `JobType` in code (D7). Cheap tasks go to the cheap model. Input guards run before any model sees fetched text. pgvector handles deduplication and the similar-query cache (D12), which needs an embedding model and a migration. Fetched URLs need the same private-address checks as R-12. Cache search and page results to save credits. Retire the prompt YAML files.
- **004:** QStash calls signed endpoints; verify the signature (Celery runs the same steps in development). The job row is the source of truth. Each step finishes within Vercel's 300-second limit, saves its result and publishes the next step. Delivery can repeat, so every step must be safe to run twice. Watch the free limit of 1,000 messages a day: a job takes 5 to 13. Competitor page discovery moves here.
- **005:** `quality_score` is internal and never returned. Reports are sent automatically (D8).
- **006:** Timers: Celery beat in development and QStash schedules in production, replacing Vercel cron (D35). Alert scans take the short path (D5) and run periodically; the 5-minute target in the design is dropped. Choose the interval from cost. The dispatch timer runs every 5 minutes (D39).
- **007:** metrics come from Sentry and LangSmith only (D44), and there is no circuit breaker (D45).
