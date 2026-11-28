# Spec 005: Reports and delivery

**Status:** Draft, awaiting approval
**Depends on:** spec 004

## Goal

Finished reports are saved, emailed, readable, searchable and rated.

## Out of scope

Alerts and schedules (spec 006).

## Requirements

| ID | Requirement |
|---|---|
| R-REP-1 | A completed job saves one report with its source count and internal quality score |
| R-REP-2 | The report is emailed automatically with any warnings; delivery time is recorded |
| R-REP-3 | A failed email is retried and never loses the report |
| R-REP-4 | Users list, read and search their own reports |
| R-REP-5 | One star rating with an optional comment per report |
| R-REP-6 | `quality_score` is never returned to users |

## Acceptance criteria

| ID | Criterion |
|---|---|
| AC-REP-1 | A completed job leads to one stored report and one email |
| AC-REP-2 | List is paginated, newest first, without report bodies |
| AC-REP-3 | Search returns only the user's matching reports |
| AC-REP-4 | Another user's report is 404 |
| AC-REP-5 | A second rating is 409; a rating outside 1-5 is 422 |
| AC-REP-6 | No response contains `quality_score` |
| AC-REP-7 | Fetched text is escaped in the email |

## Design notes and open questions

- Proposed search: Postgres full-text search on report content.
- Sending a real email asks first.

## Tasks

Slices 005.x in [the checklist](../checklist.md), which tracks progress.
