# ARCIP Feature Plan

The full product is being built; there is no separate MVP release. `DESIGN_SPEC.md` describes the
product. Where its stack differs from this file, this file wins. Older notes are in `rough/`
(not tracked by git) and are reference only.

## Stack

| Need | Choice |
|---|---|
| API | FastAPI on Vercel; this repository is backend only |
| Database | Neon Postgres with pgvector |
| Cache, sessions, rate limits | Upstash Redis |
| Background jobs and schedules | Upstash QStash, in production and (through its local dev server) in development. No Celery |
| Search | Serper |
| Page extraction | `trafilatura`; Firecrawl when a page needs JavaScript or extraction fails |
| Social and opinion data | Review sites and Reddit found through search, Hacker News, Bluesky. No Apify, no X |
| LLMs | OpenAI and Gemini directly |
| Agent | LangGraph |
| Email | Resend |
| Evals and tracing | LangSmith, with openevals |
| Errors and metrics | Sentry; Prometheus and Grafana (see notes for 007) |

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
| Operations | Correlation IDs, Sentry, metrics, budget alert, database connection limits and circuit breaker, CI and deployment | 007 |
| Source etiquette | Respect robots.txt | 003 |

## Where the project stands

| Area | State |
|---|---|
| Auth, profile, competitors | Written; competitor detail, create and update are broken (R-01) |
| Models and first migration | All tables exist |
| Providers | LLM, Serper and Redis written without tests; Firecrawl not started; Tavily and Apify to be removed |
| Agent | State, prompts and guards only; no nodes or graph |
| Reports, alerts, research, schedule | Models and schemas only |
| Background jobs, admin | Not started |
| Tests, evals, CI | Test harness works (spec 001, task 1); no evals or CI |

## Workflow per feature

1. **Spec** in `docs/specs/NNN-name.md`: goal, scope, requirements (`R-<AREA>-n`), acceptance criteria (`AC-<AREA>-n`). Add its slices to `checklist.md`. Approve before coding.
2. **Skill:** `fastapi-ai-backend-style` for all code, including prompts, guardrails and LLM work. `fastapi-best-practices` and `fastapi` only for questions the main skill does not cover. LangSmith skills for tracing and evals.
3. **`implement`:** one slice from `checklist.md` at a time: failing test, code, passing test.
4. **`verify`:** check acceptance criteria with real test output before committing code; `/code-review` for larger changes.
5. **Close:** tick the checklist and todo items, and record new decisions in `REFACTOR_TODO.md`.

## Milestones (in order)

| Spec | Milestone | Depends on |
|---|---|---|
| [001](specs/001-stabilise.md) | Stabilise and make deployable | none |
| [002](specs/002-conventions.md) | Conventions refactor | 001 |
| 003 | Research pipeline | 002 |
| 004 | Research jobs | 003 |
| 005 | Reports and delivery | 004 |
| 006 | Schedules and alerts | 005 |
| 007 | Operate | 006 |

Write specs 003-007 when the milestone before them is nearly done.

## Notes for later specs

- **003:** build the graph against fake providers first. Keep two loop counters (`loop_count`, `eval_retry_count`). Use `JobType` names (D3). The evaluator grades the formatted report; retries return to the synthesiser with feedback to synthesiser and formatter (D4). Prompts are `build_<use_case>_prompt()` functions (D6). `trigger_source` maps to `JobType` in code (D7). Cheap tasks go to the cheap model. Input guards run before any model sees fetched text. pgvector handles deduplication and the similar-query cache (D12), which needs an embedding model and a migration. Fetched URLs need the same private-address checks as R-12. Cache search and page results to save credits. Retire the prompt YAML files.
- **004:** QStash calls signed endpoints; verify the signature. The job row is the source of truth. Each step finishes within Vercel's 300-second limit, saves its result and publishes the next step. Delivery can repeat, so every step must be safe to run twice. Watch the free limit of 1,000 messages a day. Competitor page discovery moves here.
- **005:** `quality_score` is internal and never returned. Reports are sent automatically (D8).
- **006:** QStash schedules replace Vercel cron and Celery beat. Alert scans take the short path (D5) and run periodically; the 5-minute target in the design is dropped. Choose the interval from cost.
- **007:** a serverless app cannot be scraped reliably by Prometheus; decide between pushing metrics to a hosted Grafana or using Sentry and LangSmith alone. Reassess the circuit breaker against Neon's pooler.
