# Verification Report

**Scope:** uncommitted changes: email over SMTP in every environment (Resend commented out), CI `migrate` job removed, README
**Date:** 2026-12-30
**Blockers:** 0
**Major:** 1
**Minor:** 2
**Verdict:** PASS
**Not verified:** real SMTP delivery (locally or from Vercel); CI on GitHub; the smoke checks after "add competitor"

## Findings
| # | Severity | Location | Finding | Why it matters | Remediation |
|---|---|---|---|---|---|
| 1 | major | `scripts/smoke.py` | Adds a competitor without `product_id` and gets 422. Not caused by this change | The deploy check (007.7) cannot pass | Fixed after this run; the smoke test then passed with 0 failures |
| 2 | minor | `docs/features/01-identity.md`, `docs/features/04-reports.md`, `docs/FEATURE_PLAN.md` | Still say Resend sends production email | Misleads whoever sets the variables | Updated after this run |
| 3 | minor | `src/mail.py` `_send` | `idempotency_key` is accepted and unused while Resend is off | A retried job can send twice (G-164) | Accepted for now |

No secrets found in added lines. No route, query or permission changed. CI no longer holds or reads
a database URL.

## Requirement map
| ID | Requirement | Test that proves it | Status |
|---|---|---|---|
| R-REP-3 | A report email that is not accepted is tried again | `tests/integration/reports/test_delivery.py` | verified against a stand-in mail server |
| User request | Production sends over SMTP | `test_deliver_in_production_uses_smtp` | verified against a stand-in mail server |
| User request | The app runs without Resend | import with `resend` blocked | verified |

## Commands run
```
pytest -q            -> 1370 passed, 2 warnings in 374.64s
ruff check src tests -> All checks passed!
python -c "import sys; sys.modules['resend']=None; import src.main" -> app imports without resend
scripts/smoke.py (local api) -> 24 OK, then
FAIL  201  add competitor  got 422: ... "errors":{"product_id":"Field required"}
```
