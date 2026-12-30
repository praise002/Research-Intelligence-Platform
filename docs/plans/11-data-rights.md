# Retention, export and deletion

| | |
|---|---|
| **Status** | **Not built. Proposed plan 2026-11-29, waiting for review** |
| **Source** | Spec [007](../specs/007-operate.md) R-OPS-6, 7; AC-OPS-5, 6; `DESIGN_SPEC.md` Privacy |
| **Goal** | Old data expires; a user can take their data and delete their account |
| **Depends on** | [05](05-reports.md), [07](07-alerts.md) |
| **Not in this step** | A legal review; zero-retention agreements with model providers |

## Where it stands

| Data | Today |
|---|---|
| Reports, jobs, alerts | Kept for ever |
| Source embeddings, query cache | Pruned after a day, but only when a later run writes |
| `querycacheentry` | Scoped by competitor ID with no foreign key: outlives a deleted competitor until pruned |
| Account | No delete or export endpoint. Database rows cascade from `user` |
| Outside the database | Redis sessions and counters; LangSmith traces; Resend logs; Sentry |

## Decisions (proposed)

| # | Decision | Why |
|---|---|---|
| RET-D1 | A daily timer deletes reports older than 12 months (with ratings) and finished jobs older than 90 days | The design's 12 months; job rows are logs |
| RET-D2 | Alerts expire after 12 months too | The spec does not say |
| RET-D3 | **Keep each competitor's newest report**, however old | Scans need it and stop without one |
| RET-D4 | `GET /profile/export` returns one JSON file: profile, competitors and pages, schedule, jobs, reports, ratings, alerts | Simple; split into a job only if too slow or over Vercel's 4.5 MB response limit |
| RET-D5 | `DELETE /profile` needs a fresh sign-in (token issued in the last 10 minutes); deletes at once, then Redis keys | The design allows 30 days; immediate is simpler |
| RET-D6 | LangSmith retention set to the shortest plan option and stated in the privacy notice | Traces hold report text |

## Data model

No new tables. The export reads every table that has `user_id` directly or through a parent; a test lists them so a new table cannot be forgotten.

## Endpoints (`/api/v1`)

| Method | Path | Auth |
|---|---|---|
| GET | `/profile/export` | user |
| DELETE | `/profile` | user, fresh sign-in |
| POST | `/jobs/retention` | QStash signature |

## Edge cases

| Case | Behaviour |
|---|---|
| Delete during a running job | The step finds no checkpoint and saves nothing |
| Delete with a pending email | Delivery finds no record and stops |
| Access token still valid afterwards | 401, since the user is gone |
| Export larger than the response limit | See RET-D4; test with a year of daily reports |
| Cleanup run twice | No further effect |

## Tasks

| # | Task | Size | Built |
|---|---|---|---|
| T1 | Approve RET-D1 to D6 | small | |
| T2 | Retention task and timers | medium | |
| T3 | Export, with the table-coverage test | medium | |
| T4 | Account deletion, including Redis | medium | |
| T5 | Tests: only expired rows removed; nothing of a deleted user remains | medium | |

Checklist slice: 007.4.

## Open questions for the owner

- RET-D1 to D6.
- Should deleting a **competitor** keep its reports until they expire? Today they are deleted at once.

## Verification

Nothing built yet.

## Change log

| Date | What changed |
|---|---|
| 2026-11-29 | Draft |
