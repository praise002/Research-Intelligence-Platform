# Spec 002: Conventions refactor

**Status:** Approved 2026-11-28. Built; the CI criterion is open.
**Style source:** `fastapi-ai-backend-style`
**Todo items:** R-25 to R-43
**Depends on:** spec 001 (its tests are the safety net)

## Goal

Auth, profile and competitors follow one pattern that later domains can copy.
Reference domain after this spec: `src/competitors/`.

## Out of scope

New endpoints, new tables, folder restructure.

## Requirements

| ID | Requirement |
|---|---|
| R-CNV-1 | router -> service -> repository; routers contain no business rules or data access |
| R-CNV-2 | Repositories injected through service `__init__`; `session` and `redis` passed as method parameters; `Annotated` providers in `<domain>/dependencies.py` |
| R-CNV-3 | Repositories flush; the service commits once per operation |
| R-CNV-4 | One base exception; services never raise `HTTPException` |
| R-CNV-5 | Success `{status, message, data}`; lists add `meta {total, limit, offset}` |
| R-CNV-6 | Errors `{status: "failure", message, err_code}`; validation errors add `errors` |
| R-CNV-7 | Every route has `response_model`, `summary`, `description` and `responses` |
| R-CNV-8 | structlog only, with a request ID on every request log |

## Acceptance criteria

| ID | Criterion |
|---|---|
| AC-CNV-1 | No `commit()` in any repository; a failure mid-operation leaves no partial rows |
| AC-CNV-2 | No router imports a repository; no module-level service or repository instances |
| AC-CNV-3 | Contract tests assert the success, list, error and validation shapes |
| AC-CNV-4 | The OpenAPI validation schema matches the real 422 body |
| AC-CNV-5 | Enum values in the database are unchanged and Alembic detects no difference |
| AC-CNV-6 | `pytest` and `ruff` pass, and CI runs both |
| AC-CNV-7 | Tests are named `test_{function}_{scenario}`, use a real database and replace dependencies through `app.dependency_overrides` |

## Tasks

Slices 002.x in [the checklist](../checklist.md), which tracks progress.
