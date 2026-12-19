# Automated Research & Competitive Intelligence Platform

Tracks your competitors, researches them and emails you reports and alerts. Users can export or
delete their data, and admins can read job logs and audit logs and review weak reports (see
[Operations](docs/features/06-operations.md)). Hosting comes later.
See [the feature plan](docs/FEATURE_PLAN.md) for what exists and what is next.

Working today: Google and email/password sign-in, separate admin accounts, profile, competitors with discovery of their key pages, research that
runs in the background, reports that can be read, searched and rated, research on a schedule, and
daily alerts about important changes. Scheduled research and alerts have not yet run against the real
services.

## Run locally

You need Docker.

```bash
cp .env.example .env        # fill in the values
docker compose up --build
```

- API docs: http://localhost:8020/api/v1/docs
- Database browser: http://localhost:8090 (server `db`)

Migrations run when the API container starts.

Background jobs (page discovery and research) run in the `worker` container with Celery. It does not
reload on code changes: `docker compose restart worker`. **Requesting research there calls the real
AI and search services and spends credits.** An active schedule does the same by itself, and sends
email.

### Creating an admin

```bash
docker compose exec api python -m scripts.create_superuser --email you@example.com --name "Your Name"
```

### Calling protected routes without a frontend

```bash
docker compose exec api python -m scripts.smoke_token    # prints an access token
```

Paste it into **Authorize** in the docs page. To run the smoke test:

```bash
docker compose exec api sh -c 'SMOKE_TOKEN=$(python -m scripts.smoke_token | tail -1) python scripts/smoke.py'
```

Add `SMOKE_RESEARCH=1` to also run one real research job (spends credits).

### Sign-in flow for a frontend

1. Send the browser to `/api/v1/auth/google`.
2. It returns to `FRONTEND_CALLBACK_URL?code=...&is_new=true|false`.
3. `POST /api/v1/auth/token/exchange` with `{"code": "..."}` within 60 seconds to get the tokens.

For email and password: `POST /api/v1/auth/register`, then `verify-email` with the emailed code and the
password, then `login`. See [Identity](docs/features/01-identity.md).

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
3. Create a QStash token and set `QSTASH_TOKEN`, both signing keys and `JOBS_BASE_URL` (the app's
   public address). Production runs jobs only through QStash.
4. Apply migrations: `DATABASE_URL=... sh scripts/migrate.sh`, or add `DATABASE_URL` as a GitHub
   Actions secret so CI does it on pushes to `main`.
5. Deploy, then check `/health`.

CI and Vercel's automatic deployment run independently: apply a migration before merging code that
needs it.
