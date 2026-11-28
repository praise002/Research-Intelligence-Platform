# Verification Report

**Scope:** all uncommitted changes and every ticked slice (001.1-001.7, 002.1-002.5, parts of 001.8 and 002.6)
**Date:** 2026-11-28
**Blockers:** 0
**Major:** 2
**Minor:** 5
**Verdict:** PASS (no blockers). Fix finding 1 before deploying and finding 2 before the research pipeline.
**Not verified:** Vercel, Neon and Upstash; CI on GitHub; real Google sign-in; email delivery; any real LLM or Serper call

## Findings

| # | Severity | Location | Finding | Why it matters | Remediation |
|---|---|---|---|---|---|
| 1 | major | `requirements/base.txt` | Large packages nothing in `src` imports are installed (`pyarrow`, `scipy`, `pandas`, `numpy`, `scikit-network`, `langchain-community` and others: about 460 MB for the eight measured). Vercel's Python limit is 500 MB | The deployment is likely to fail on size (not measured exactly) | Keep only what the code imports; add the rest with the spec that needs it |
| 2 | major | `providers/llm_client.py` `_call` | Sends `max_tokens` and `temperature`. Developers report that GPT-5 models reject both with a 400; the configured models are `gpt-5.4-*` | Synthesis and query generation may fail on first real use (not verified: no live call) | Send `max_completion_tokens`, set temperature only where supported, confirm with one real call |
| 3 | minor | `migrations/versions/2026-06-26_*` (existing) | `alembic downgrade base` then `upgrade head` fails: enum types are not dropped. The four new migrations reverse correctly | A full reset needs a new database | Drop the types in a follow-up |
| 4 | minor | `competitors/discovery.py` `_from_llms_txt` | No response size limit | A hostile site can use much memory | Stream with a cap |
| 5 | minor | `competitors/service.py` `_ensure_public_url` | The DNS lookup has no time limit | A slow DNS server delays the request | Add a timeout |
| 6 | minor | `auth/service.py` `sign_in_with_google` | Two simultaneous first sign-ins of one user would raise an unhandled duplicate error; `email_verified` is not checked (read, not reproduced) | Rare 500; trust rests on Google's profile | Handle the integrity error; require a verified email |
| 7 | minor | `scripts/smoke_token.py` | Guarded only by `ENVIRONMENT`; leaves a user behind | Wrong settings could add users to a real database | Refuse non-local database hosts |

Found and fixed during this run, before this report: the running app returned 500 on every database
route because not all models were loaded (`tests/unit/test_model_registry.py` now covers it); the dev
image no longer built on Debian bullseye.

## Requirement map

| ID | Proof | Status |
|---|---|---|
| AC-STB-1, 2 | `test_project_loads.py`, `test_config.py` | verified |
| AC-STB-3, 4, 9 | competitor and profile tests, smoke | verified |
| AC-STB-5 | `test_safe_http.py`, `test_discovery.py`, smoke | verified |
| AC-STB-6, 8 | `test_google_signin.py` (Google replaced), `test_tokens.py` | verified offline |
| AC-STB-7 | `test_contract.py`, smoke | verified |
| AC-STB-10 | `test_llm_client.py` | verified offline |
| AC-STB-11 | `test_input_guards.py` | verified |
| AC-STB-12 | none | **not verified** |
| AC-STB-13 | commands below | verified |
| AC-STB-14 | `test_removed_services.py` | verified |
| AC-CNV-1 | search finds no `commit()` in repositories; mid-failure test | verified |
| AC-CNV-2 | search finds no router importing a repository and no module-level instances | verified |
| AC-CNV-3, 4 | `test_contract.py`, pagination test | verified |
| AC-CNV-5 | `test_models_match_migrations` | verified |
| AC-CNV-6 | tests and lint locally; CI file not run | **partly verified** |
| AC-CNV-7 | tests use real containers and dependency overrides; a few also patch internals to force failures | verified |
| R-09, R-10, R-44, R-46 | host and URL tests only | **real services not verified** |
| R-39 to R-43, R-47 | files read; lint script passes; dev stack builds and runs | verified locally |

No test reaches an external service. No secrets matched the key patterns; `.env` and `rough/` are ignored.

## Commands run

Re-run before commit (no source file changed since the review above): `pytest -q` 189 passed;
`ruff check src tests` and `scripts/lint.sh` passed; smoke test 0 failures; no secrets matched.
`docs/DESIGN_SPEC.md` has a stray command line that is left out of the commit.

```
$ venv/bin/pytest -q
189 passed in 48.21s

$ venv/bin/ruff check src tests
All checks passed!

$ alembic upgrade head, downgrade to 5bf881552f4e, upgrade head, check
No new upgrade operations detected.

$ python scripts/smoke.py   (inside the Docker development stack)
14 OK lines, 0 failure(s)

$ pip check   (in the API container)
No broken requirements found.

http://localhost:8020/health 200, /api/v1/docs 200, /admin/ 404, /api/v1/auth/google 302 to Google
Both email templates render.
```
