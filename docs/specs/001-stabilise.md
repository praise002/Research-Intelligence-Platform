# Spec 001: Stabilise

**Status:** Approved. Built; the Vercel deployment criterion is open.
**Todo items:** R-00 to R-24, R-44 to R-47

## Goal

Everything already written works, is tested, and can be deployed safely. No new features.

## Out of scope

Response-shape and layering changes (spec 002), agent nodes and the Firecrawl client (spec 003), QStash jobs (spec 004).

## Requirements

| ID | Requirement |
|---|---|
| R-STB-1 | Every existing module imports and every prompt file loads |
| R-STB-2 | All settings come from `settings`, and environment values take effect |
| R-STB-3 | Competitor create, read and update return the competitor with its sources |
| R-STB-4 | Google sign-in works for any provider name, and an email failure never fails sign-in |
| R-STB-5 | The server never fetches private, loopback or link-local addresses |
| R-STB-6 | No unauthenticated administrative surface |
| R-STB-7 | Refresh works once per token and only for active users |
| R-STB-8 | Retries apply to transient errors only, at one layer |
| R-STB-9 | The app deploys to Vercel with Neon and Upstash, and passes a health check |
| R-STB-10 | No code or configuration for Tavily or Apify remains; production does not need Celery (D13, revised 2026-11-29) |

## Acceptance criteria

| ID | Criterion |
|---|---|
| AC-STB-1 | A test imports all `src` modules and parses all prompt YAML |
| AC-STB-2 | Setting `REDIS_URL` changes `settings.REDIS_URL` |
| AC-STB-3 | `POST`, `GET`, `PATCH /api/v1/competitors` return 2xx with `sources` |
| AC-STB-4 | A duplicate competitor name returns 409, also under concurrent requests |
| AC-STB-5 | `http://169.254.169.254`, `http://localhost` and a redirect to a private address are rejected |
| AC-STB-6 | Sign-up as "Mary Jane" with no family name succeeds while the mail sender raises |
| AC-STB-7 | `/admin/` returns 404 |
| AC-STB-8 | Reusing a refresh token, or refreshing a disabled user, returns 401 or 403 |
| AC-STB-9 | `null` for a required field returns 422 |
| AC-STB-10 | An LLM 400 makes one attempt; a 503 or timeout makes three |
| AC-STB-11 | `2026-06-19` and `10 000 000` survive redaction; a real phone number does not |
| AC-STB-12 | A Vercel preview deployment returns 200 on `/health` and completes a database and Redis request |
| AC-STB-13 | `pytest` and `ruff check src tests` pass |
| AC-STB-14 | A search of `src`, requirements and Compose finds no Tavily or Apify references; Celery is only in the development requirements and `src/tasks` |

## Tasks

Slices 001.x in [the checklist](../checklist.md), which tracks progress.

## Risks

- The unique constraint migration fails if duplicate rows exist; check first.
- R-15 changes the frontend callback contract.
- AC-STB-12 needs Vercel, Neon and Upstash accounts and their environment variables.
- New tests follow `fastapi-ai-backend-style` naming and fixtures.
- Environment variables must be loaded before `src.config` is imported in tests.
