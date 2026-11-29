# Foundation: conventions, safety and tooling

| | |
|---|---|
| **Status** | **Built, retrospective plan written 2026-11-29 for review.** CI has never run on GitHub |
| **Source** | Specs [001](../specs/001-stabilise.md) and [002](../specs/002-conventions.md); `REFACTOR_TODO.md` R-00 to R-47 |
| **Goal** | Every domain follows one pattern, the app is safe to extend and checks run automatically |
| **Used by** | Every other plan |
| **Not in this step** | New endpoints or tables; deployment ([12-hosting](12-hosting.md)) |

## Where it stands

| Piece | Today | Where |
|---|---|---|
| Layout | Flat `src/<domain>/`, router → service → repository; repositories flush, services commit | `src/competitors/` is the reference |
| Responses | `{status, message, data}`, lists add `meta {total, limit, offset}`; errors `{status: "failure", message, err_code}` | `src/schemas.py`, `src/errors.py` |
| Errors | All subclass `ARCIPError`; handlers registered per domain | `src/exceptions.py`, `src/error_registry.py` |
| Logging | structlog with a request ID on every request; a client's ID is accepted only if safe to log | `src/middleware.py` |
| Database | asyncpg, `NullPool`, prepared statement cache off for Neon's pooler | `src/db/database.py` |
| Redis | One client from `lifespan`; caches fail open, limits fail closed | `src/providers/redis_client.py` |
| Server-side fetches | Public addresses only, checked and pinned on every request and redirect | `src/providers/safe_http.py` |
| Settings | One `Settings` class, plus `AuthConfig` for auth and mail | `src/config.py`, `src/auth/config.py` |
| Checks | `scripts/lint.sh`, pytest on real Postgres and Redis containers, outbound connections refused | `tests/conftest.py` |
| CI | Written: lint, tests, then migrations on push to `main` | `.github/workflows/ci.yml` |

## Decisions (made)

D1 (response envelope), D9 (Vercel, Neon, Upstash), D10 and D11 (no Tavily, no Apify), D13 (Celery
in development, QStash in production). Details in [REFACTOR_TODO](../REFACTOR_TODO.md).

## Tasks

| # | Task | Slice | Built |
|---|---|---|---|
| T1 | Container-based test harness | 001.1 | Yes |
| T2 | Every module imports; broken schemas and prompts fixed | 001.2 | Yes |
| T3 | Timezone-aware timestamps | 001.4 | Yes |
| T4 | Open `/admin` removed | 001.6 | Yes |
| T5 | Retries, redaction, unused providers removed | 001.7 | Yes |
| T6 | One error and response shape | 002.1 | Yes |
| T7 | Layering in competitors, then auth and profile | 002.2, 002.3 | Yes |
| T8 | Enums and shared model metadata | 002.4 | Yes |
| T9 | Logging, Redis and app wiring | 002.5 | Yes |
| T10 | Ruff config, Makefile, README, CI | 002.6 | Built; **CI run open** (AC-CNV-6) |

## Review findings

| ID | Severity | Finding | Evidence |
|---|---|---|---|
| F-10 | Medium | 21 pinned packages are imported nowhere in `src/` or `scripts/` (pandas, scipy, scikit-network, networkx, datasets, pyarrow, huggingface_hub, instructor, tiktoken, posthog, prometheus_client, langchain-community, langchain-classic, langchain-openai, aiohttp, requests, google-auth, numpy, backoff, nest-asyncio, diskcache). Some may be needed indirectly; check before removing. Likely to exceed Vercel's size limit | read (import search) |
| F-11 | Low | Dead or unused code: `src/utils/cache.py` (named only in comments), `PromptInjectionError`, `OutputGuardrailError`, `hash_password`, `verify_password`; empty test files in `tests/unit/` and `tests/integration/`; empty files under `evals/` | read |

## Open questions for the owner

- Delete the empty test and eval files now, or with 007.3 and 007.5?

## Change log

| Date | What changed |
|---|---|
| 2026-11-29 | Written from specs 001 and 002 and a read of the code |
