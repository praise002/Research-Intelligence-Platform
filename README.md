# Automated Research & Competitive Intelligence Platform

Tracks your competitors and (in later milestones) researches them and emails reports and alerts.
See [the feature plan](docs/FEATURE_PLAN.md) for what exists and what is next.

Working today: Google sign-in, profile, and competitors with discovery of their key pages.

## Run locally

You need Docker.

```bash
cp .env.example .env        # fill in the values
docker compose up --build
```

- API docs: http://localhost:8020/api/v1/docs
- Database browser: http://localhost:8090 (server `db`)

Migrations run when the API container starts.

### Calling protected routes without a frontend

```bash
docker compose exec api python -m scripts.smoke_token    # prints an access token
```

Paste it into **Authorize** in the docs page. To run the smoke test:

```bash
docker compose exec api sh -c 'SMOKE_TOKEN=$(python -m scripts.smoke_token | tail -1) python scripts/smoke.py'
```

### Sign-in flow for a frontend

1. Send the browser to `/api/v1/auth/google`.
2. It returns to `FRONTEND_CALLBACK_URL?code=...&is_new=true|false`.
3. `POST /api/v1/auth/token/exchange` with `{"code": "..."}` within 60 seconds to get the tokens.

## Test

```bash
python3.12 -m venv venv && source venv/bin/activate
pip install -r requirements/dev.txt
pytest                      # starts temporary Postgres and Redis containers
bash scripts/lint.sh
```

## Deploy (Vercel, Neon, Upstash)

1. Create a Neon database and an Upstash Redis database.
2. In Vercel, set the variables from `.env.example`. Use `ENVIRONMENT=production`, Neon's **pooled**
   connection string for `DATABASE_URL`, Upstash's `rediss://` URL for `REDIS_URL`, and add your own
   domain to `ALLOWED_HOSTS`.
3. Apply migrations: `DATABASE_URL=... sh scripts/migrate.sh`, or add `DATABASE_URL` as a GitHub
   Actions secret so CI does it on pushes to `main`.
4. Deploy, then check `/health`.

CI and Vercel's automatic deployment run independently: apply a migration before merging code that
needs it.
