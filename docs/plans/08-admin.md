# Admin job logs

| | |
|---|---|
| **Status** | **Not built. Proposed plan 2026-11-29, waiting for the owner's review.** Spec 007 is a draft |
| **Source** | Spec [007](../specs/007-operate.md) R-OPS-1, AC-OPS-1; `DESIGN_SPEC.md` `GET /admin/logs` |
| **Goal** | An admin sees what ran, what failed and why |
| **Depends on** | [04-research-jobs](04-research-jobs.md). Feeds [09](09-observability-cost.md) and [10](10-evaluation.md) |
| **Not in this step** | Managing users, retrying jobs from the admin, a dashboard UI |

## Where it stands

| Piece | Today | What it means here |
|---|---|---|
| Roles | `user.role` and `RoleChecker` exist; nothing uses them | Reuse; the role is read from the database on each request |
| First admin | No way to create one except editing the database | Needs a command (ADM-D1) |
| Schemas | `JobFilterParams` and `JobRead` are in `research/schemas.py`, unused | Adjust and reuse |
| Failure reason | Not stored (F-07) | Needs columns, or admins still read logs |

## Decisions (proposed)

| # | Decision | Why |
|---|---|---|
| ADM-D1 | `scripts/make_admin.py <email>`; no endpoint grants roles | Smallest surface |
| ADM-D2 | Add `job.error_code` and `job.error_message` (at most 500 characters, the application error's message or the exception type; no fetched text or addresses) | Answers "why did it fail" without leaking data |
| ADM-D3 | `GET /admin/logs` filters by status, type, competitor, user and date range; newest first, paginated; shows duration | The design's filters plus user |
| ADM-D4 | Admins see job metadata and competitor name, never report content | Least access |

## Data model

| Change | Detail |
|---|---|
| `job` | `+ error_code`, `+ error_message`; index on `created_at` |
| `job` | Drop the unused `queue_message_id` |

## Endpoints (`/api/v1/admin`)

| Method | Path | Auth |
|---|---|---|
| GET | `/logs` | admin |

## Edge cases

| Case | Behaviour |
|---|---|
| Not an admin | 403 |
| `date_from` after `date_to` | 422 |
| Jobs from before the migration | Error fields empty |

## Tasks

| # | Task | Size | Built |
|---|---|---|---|
| T1 | Approve spec 007's admin part, with ADM-D1 to D4 | small | |
| T2 | Migration and storing the failure reason in `runner.py` and the dispatchers | small | |
| T3 | `src/admin/` router, service, repository query | small | |
| T4 | Admin command | small | |
| T5 | Tests: 403, each filter, pagination, no content or secrets in responses | small | |

Checklist slice: 007.1.

## Open questions for the owner

- ADM-D1 to D4. Should alert scans be hidden by default, since there is one a day per competitor?

## Verification

Nothing built yet.

## Change log

| Date | What changed |
|---|---|
| 2026-11-29 | Draft |
