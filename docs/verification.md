# Verification Report

**Scope:** uncommitted changes: Vercel build fixes (requirements, `.vercelignore`, region), Dockerfile, CI cache path, closed schedule gaps
**Date:** 2026-12-30
**Blockers:** 0
**Major:** 0
**Minor:** 2
**Verdict:** PASS
**Not verified:** the Docker image build (stopped: the download ran at about 24 kB/s); CI on GitHub; email, Google sign-in, a research run and the smoke test on the deployed app

## Findings
| # | Severity | Location | Finding | Why it matters | Remediation |
|---|---|---|---|---|---|
| 1 | minor | `Dockerfile.dev` | Now also copies `requirements.txt`; the image was not built | A broken dev image would show only at the next rebuild | Run `docker compose build api` |
| 2 | minor | Vercel | Dependencies are installed at a cold start (G-165) | Slow first request | Trim dependencies further |

No secrets found in added lines, and no pinned package was lost in the move. No route, query or
permission changed.

## Requirement map
| ID | Requirement | Proof | Status |
|---|---|---|---|
| AC-OPS-7 / 007.7 | The app runs on Vercel | `/health` 200, a signed job 200 and a bad login 401, called through QStash | partly: the smoke test was not run |

## Commands run
```
pytest -q            -> 1370 passed, 2 warnings in 412.14s
ruff check src tests -> All checks passed!
scripts/lint.sh      -> All checks passed, 335 files already formatted
uv pip install -r requirements.txt (clean venv) + import src.main, src.evals -> imports
vercel deploy --prod -> ready, https://arcip.vercel.app
docker build -f Dockerfile.dev -> not finished
```
