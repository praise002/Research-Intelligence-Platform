# ARCIP

Competitive intelligence backend: FastAPI, SQLModel, Postgres (Neon), Redis (Upstash), deployed on
Vercel. No frontend in this repository.

## Sources of truth

- `docs/FEATURE_PLAN.md`: stack, features, milestones
- `docs/checklist.md`: progress; `docs/specs/`: requirements and acceptance criteria
- `docs/REFACTOR_TODO.md`: open items and decisions (D1-D15)
- `docs/DESIGN_SPEC.md`: product description (the plan wins on stack)
- `rough/` holds untracked notes; it is reference only

## Workflow

Spec, approval, `implement` one slice, `verify` before committing code. Style: the
`fastapi-ai-backend-style` skill.

## Conventions

- Flat `src/<domain>/`; router -> service -> repository.
- Repositories take `session` last and only flush. Services commit.
- `Annotated[T, Depends(...)]`, with providers in `<domain>/dependencies.py`.
- Success `{status, message, data}` (lists add `meta`); errors `{status: "failure", message, err_code}`.
- Errors subclass `ARCIPError`; services never raise `HTTPException`.
- Another user's resource is 404.
- Tables inherit `Keyed` (`src/db/keys.py`): an integer `id` for keys and joins, a `uuid` for the
  outside. Responses, tokens, queue messages, Redis keys and logs carry only the `uuid`.
- Server-side fetches of user or discovered URLs go through `src/providers/safe_http.py`.
- Background jobs run on Celery in development and QStash in production; only `src/tasks/` imports Celery.
- structlog only. Settings come from `src.config.settings`. Never print `.env` contents.

## Commands

```bash
venv/bin/pytest                      # needs Docker
bash scripts/lint.sh                 # with the venv active
docker compose up --build            # http://localhost:8020/api/v1/docs, with the Celery worker
alembic revision --autogenerate -m "..."
```

In `conftest.py` files, import `src` inside fixtures: test settings are applied after they load.
