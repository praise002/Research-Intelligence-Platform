---
name: implement
description: Implement exactly one slice from docs/checklist.md for ARCIP (Automated Research & Competitive Intelligence Platform), test-first - write the failing test from the slice's acceptance criterion, then the minimal code to pass it, prove it with real pasted command output, and tick the checklist. Refuses to write feature code for a spec that is not approved. Use when asked to implement, build, code, or continue a slice or spec ("build slice 3", "go", "continue spec 001", "what's next?").
argument-hint: "[slice number, e.g. 001.3]"
---

# implement: one slice, test first, proven

## Rule zero: disclose deviations

If you depart from this process (skipped or reordered a step, ticked without pasted output, edited
files outside the slice, ran a different proof command, found the checklist disagreeing with the
code), say so **at the top of your reply** under `Process deviations this run`. If none, write
`Process deviations this run: none.`

## 1. Read the state, every run

Read `docs/checklist.md`, the slice's spec in `docs/specs/`, and the decisions table in
`docs/REFACTOR_TODO.md`. If memory disagrees with the files, the files win.

- `docs/checklist.md` missing → stop and say so.
- The slice's spec is not marked approved → stop and ask for approval. Do not write code.
- The spec for a milestone is not written yet → write the spec and its slices, ask for approval, stop.

## 2. Pick and announce one slice

Use the slice named by the user, otherwise the first unchecked one. Say if an earlier slice it
depends on is unticked. Announce: slice, acceptance criteria, what you will build, and the **exact
proof command**. One slice per run.

## 3. Read the context

The slice's fields, the requirements and acceptance criteria it cites, the todo items it cites, and
the code it touches. Load the `fastapi-ai-backend-style` skill before writing code. Use
`fastapi-best-practices` or `fastapi` only for questions it does not cover, and the LangSmith skills
for tracing and evals.

Project rules that are easy to break:

- Layout is flat `src/<domain>/`; flow is router → service → repository.
- Services take repositories in `__init__` and `session` as a method parameter. Repositories flush; services commit.
- Success `{status, message, data}`; errors `{status: "failure", message, err_code}` (from spec 002 on).
- Another user's resource returns 404, never 403.
- Input guards run before any model sees fetched text. Fetched URLs are checked for private addresses.
- Settings come from `settings`. Never read or print the contents of `.env`.

## 4. Write the failing test first

Name it `test_{function}_{scenario}`. Assert status code and body, not just "no error". Run it and
confirm it fails **for the expected reason**, not a typo or import mistake (unless the import is the
defect). Tests use the real Postgres and Redis containers from `tests/conftest.py`, replace
dependencies through `app.dependency_overrides`, and never call real external services.

## 5. Minimal implementation

Enough to pass. No library or layer the spec did not agree on. A database change gets one new,
reviewed Alembic migration, tested with `upgrade head` and `downgrade -1`; never edit a merged one.
If the spec does not settle something, ask; record the answer in the decisions table.

## 6. Prove it

Never tick on inspection. Run and paste the output verbatim:

| Proof | Command |
|---|---|
| The slice's tests | `venv/bin/pytest <paths> -v` |
| Nothing else broke | `venv/bin/pytest -q` |
| Lint | `venv/bin/ruff check src tests` |
| Boots and serves (slices that change app behaviour) | `venv/bin/python scripts/smoke.py` against the running app |

Zero tests collected is a fail. If a command cannot run (no Docker, no account), leave the slice
unticked and name the command and why.

`scripts/smoke.py` is an httpx script reading `BASE_URL` (default `http://localhost:8000`), one
`OK`/`FAIL` line per behaviour, non-zero exit on failure. The first slice that needs it creates it;
later slices add lines. Ask before any check that spends API credits or sends email.

## 7. Tick and report

1. Tick the slice in `docs/checklist.md` and its `R-` items in `docs/REFACTOR_TODO.md`. Record plan changes under `Revisions`.
2. Commit only when the user asks. Run `verify` first when the commit contains code. Stage only this slice's files, check the staged diff for secrets, and branch first if on `main`.
3. Reply:

```
Process deviations this run: <none, or the list>

Slice: <id and title>
Proof command: <exact command>
<pasted output>

Files changed: <list>
Check yourself: <from the slice>
Checklist: <what was ticked or revised>
Commit: <sha and subject, or "not committed">

Next: <next unchecked slice>
```

Do not start the next slice unless asked.
