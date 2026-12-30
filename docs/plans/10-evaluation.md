# Quality evaluation

| | |
|---|---|
| **Status** | **Not built (the in-run grader is part of [03](03-research-pipeline.md)). Proposed plan 2026-11-29, waiting for review** |
| **Source** | Spec [007](../specs/007-operate.md) R-OPS-3, 4; AC-OPS-3; findings E-1 to E-16; `DESIGN_SPEC.md` Evaluation Framework; D15 |
| **Goal** | Know whether reports and alerts are right, compare prompt and model changes, and review bad ones |
| **Depends on** | [03](03-research-pipeline.md), [07](07-alerts.md), [08](08-admin.md) |
| **Not in this step** | Automatic evals on every pull request (cost); holding reports for human review before delivery (D8) |

## Where it stands

| Piece | Today |
|---|---|
| In-run grade | openevals rubric, 4.0 bar, uncalibrated (E-2); grader and writer both OpenAI (E-3) |
| Golden dataset | `evals/golden_dataset/` files are empty |
| RAGAS, promptfoo | Empty placeholder files; D15 chose openevals with LangSmith |
| Ratings | Stored; nothing reads them (G-27) |
| Real evidence | Two full runs, one worker run |

## Decisions (proposed)

| # | Decision | Why |
|---|---|---|
| EVA-D1 | Golden set of 8 competitors with hand-written known facts, built from **saved source snapshots** | Repeatable; a live web changes the answer |
| EVA-D2 | Scores: faithfulness ≥ 0.90, relevance ≥ 0.85, known-fact recall ≥ 0.75, source precision ≥ 0.80 | The design's targets, computed with openevals |
| EVA-D3 | A second set for alerts: pairs of pages with and without real changes; measure false and missed alerts | Alerts are unmeasured (G-64) |
| EVA-D4 | Judge on a different provider from the writer | E-3 |
| EVA-D5 | `GET /admin/reports/review`: score under 4.0 or rating of 2 or less | R-OPS-4 |
| EVA-D6 | Each prompt builder carries a version recorded in trace metadata; A/B by running both on the golden set | Meets "prompt versions can be compared" without a flag system |
| EVA-D7 | Delete the RAGAS and promptfoo placeholders | Avoids a second toolchain |

## Data model

No new tables. Datasets live in `evals/` and LangSmith.

## Endpoints

| Method | Path | Auth |
|---|---|---|
| GET | `/api/v1/admin/reports/review` | admin |

## Edge cases

| Case | Behaviour |
|---|---|
| Report with no score | Listed as ungraded |
| Judge call fails | The example is reported as unscored, never as passed |
| Admin reads a user's report in review | Needs EVA open question 1 |

## Tasks

| # | Task | Size | Built |
|---|---|---|---|
| T1 | Approve decisions; set the budget for eval runs | small | |
| T2 | Collect and label the golden snapshots (needs a person) | large | |
| T3 | Eval command and LangSmith datasets (asks before spending) | medium | |
| T4 | Alert set and scores | medium | |
| T5 | Review list endpoint | small | |
| T6 | Work through E-1 to E-16 with the scores; record changes | large | |

Checklist slice: 007.3. T2 to T6 are much bigger than one slice; split it.

## Open questions for the owner

1. May an admin read a user's report content during review? (This changes ADM-D4.)
2. Who labels the golden set?
3. EVA-D1 to D7.

## Verification

Nothing built yet.

## Change log

| Date | What changed |
|---|---|
| 2026-11-29 | Draft |
