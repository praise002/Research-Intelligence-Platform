# CI and hosting

| | |
|---|---|
| **Status** | **Configuration written; never deployed and CI never run. Proposed plan 2026-11-29, waiting for review** |
| **Source** | Spec [007](../specs/007-operate.md) R-OPS-9, AC-OPS-7; AC-STB-12, AC-CNV-6 |
| **Goal** | CI is green and a preview on Vercel passes the smoke test, then production |
| **Depends on** | [02](02-competitors.md) F-01 and [01](01-accounts.md) F-04 (recommended before real users); [09](09-observability-cost.md) |
| **Not in this step** | The frontend, a custom domain, blue-green rollout |

## Where it stands

| Piece | Today |
|---|---|
| `vercel.json` | Sets `src/main.py` to 300 seconds. Entry point unproven |
| Dependencies | `requirements.txt` includes many unused packages (F-10) |
| CI | Written; the `migrate` job applies migrations on every push to `main` once `DATABASE_URL` is a repository secret |
| Neon, Upstash | URL handling tested; never connected |
| QStash | Signatures and publishing tested against stand-ins |
| Resend | Tested against a stand-in |
| Timers | `report-sweep` (15 minutes) and `schedule-dispatch` (5 minutes) are **not created** (G-42, G-56) |

## Decisions (proposed)

| # | Decision | Why |
|---|---|---|
| HST-D1 | Trim and re-resolve dependencies before the first deploy | Size limit |
| HST-D2 | A script creates the QStash schedules from settings, safe to repeat | Hand-made timers drift from `SCHEDULE_GROUP_INTERVAL_MINUTES` |
| HST-D3 | Production migrations need a manual approval step in GitHub | A push to `main` should not change the database unattended |
| HST-D4 | Preview uses its own Neon branch, Redis and QStash settings | A preview must not email real users |
| HST-D5 | Startup refuses a deployed app whose `ENVIRONMENT` is `local` | The default is `local`, which selects Celery, SMTP and allows the placeholder secret |

## Setup needed (owner)

Vercel, Neon, Upstash Redis and QStash accounts; a verified Resend domain; Google OAuth redirect address; Sentry project; every variable in `.env.example`, including `ENVIRONMENT=production`, `ALLOWED_HOSTS` and `JOBS_BASE_URL`.

## Limits to check

| Limit | Effect |
|---|---|
| Free QStash: 1,000 messages a day; timers use 384 before any job (G-57, G-74) | Few competitors fit; budget for a paid plan |
| Function time 300 seconds; a step has 270 | Check a dispatch tick with many schedules |
| Response body 4.5 MB | Matters for export ([11](11-data-rights.md)) |

## Tasks

| # | Task | Slice | Size | Built |
|---|---|---|---|---|
| T1 | Trim dependencies; fresh install and full tests | 007.5 | medium | |
| T2 | Push and get CI green | 007.5 | small | |
| T3 | Fix or accept open findings | 007.5 | medium | |
| T4 | Preview with Neon, Upstash, QStash, Resend | 007.7 | medium | |
| T5 | Timer script | 007.7 | small | |
| T6 | Smoke test, including `SMOKE_RESEARCH=1` (spends credits, sends email) | 007.7 | small | |
| T7 | Prove redelivery and `Retry-After` on real QStash (G-35) | 007.7 | small | |
| T8 | Operations story | 007.6 | small | |

## Open questions for the owner

- When to host, and HST-D1 to D5.

## Verification

Nothing deployed.

## Change log

| Date | What changed |
|---|---|
| 2026-11-29 | Draft |
