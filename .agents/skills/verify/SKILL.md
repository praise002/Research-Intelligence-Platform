---
name: verify
description: Independently check whether ARCIP work is really finished, for a slice, a spec, the uncommitted changes, or everything ticked so far. Maps each acceptance criterion to a real passing test, runs tests and lint, does a security pass, and writes a severity-ranked report to docs/verification.md. Reports only; fixes nothing unless invoked with --fix. Use before committing code, and when asked to verify, audit, sign off, or check whether something is done.
argument-hint: "[slice id | spec number | changes | all] [--fix]"
---

# verify: is it really done?

A ticked box means someone believed it was done. Check that the test exists, passes, and covers the
claim. This skill **reports**; it does not repair what it measures.

## Rule zero: disclose deviations

Put `Process deviations this run: <none or list>` **at the top of your reply**. Deviations include
reporting something verified without opening the test or running the command, auditing less than the
stated scope, and writing any file other than `docs/verification.md` without `--fix`.

## 1. Scope

Default: ticked slices in `docs/checklist.md` plus uncommitted changes. State the scope in the report.

## 2. Map requirements to proof

Source of truth: the specs in `docs/specs/`, then the decisions table in `docs/REFACTOR_TODO.md`,
then `docs/DESIGN_SPEC.md`. Where the design's stack differs from `docs/FEATURE_PLAN.md`, the plan
wins. One row per acceptance criterion and per todo item in scope:

| ID | Requirement | Test that proves it | Status |
|---|---|---|---|

Flag any requirement with no test, and any ticked item with no proof.

## 3. Confirm the tests are real

Open each test. It must assert the behaviour itself. A missing or weak test means **not verified**.
Check that no test reaches a real external service.

## 4. Run it

`venv/bin/pytest -q` and `venv/bin/ruff check src tests`. Paste output verbatim. Zero tests collected
is a fail. Run `scripts/smoke.py` once it exists. Exercise changed endpoints over HTTP when the app
can run locally. What cannot run is `not verified`, never an assumed pass.

## 5. Review the diff and security

Read the diff in scope for bugs, then work through `references/owasp-top-10.md` for the categories
the scope touches. Search changed and untracked files for secrets, printing only file and line.

## 6. Severity

| Severity | Meaning |
|---|---|
| `blocker` | Data loss, exposed secret, security hole introduced by the change, or the app or tests do not run |
| `major` | A real defect or missed acceptance criterion a user would hit |
| `minor` | Style, naming, clarity, missing explanation |

Known open todo items are listed as `known`, not counted, unless the change claims to fix them or
makes them worse.

## 7. Write `docs/verification.md`

Overwrite each run:

```markdown
# Verification Report

**Scope:** <...>
**Date:** <YYYY-MM-DD>
**Blockers:** <n>
**Major:** <n>
**Minor:** <n>
**Verdict:** <PASS if blockers is 0, otherwise FAIL>
**Not verified:** <none, or what and why>

## Findings
| # | Severity | Location | Finding | Why it matters | Remediation |

## Requirement map

## Commands run
```

## 8. --fix

Only with `--fix`: fix this run's blockers and majors, re-run the proofs, update the report. Ask when
a fix needs an unsettled decision.
