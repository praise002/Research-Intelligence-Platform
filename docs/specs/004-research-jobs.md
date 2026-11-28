# Spec 004: Research jobs

**Status:** Draft, awaiting approval
**Depends on:** spec 003

## Goal

A user starts research and it runs reliably in the background.

## Out of scope

Report endpoints and email (spec 005); schedules (spec 006).

## Requirements

| ID | Requirement |
|---|---|
| R-JOB-1 | `POST /research/trigger` creates a job for an owned competitor and returns at once |
| R-JOB-2 | At most `ON_DEMAND_JOBS_PER_DAY` manual runs per user, enforced atomically |
| R-JOB-3 | QStash calls signed endpoints; unsigned calls are refused |
| R-JOB-4 | Each pipeline step finishes within 300 seconds, saves its state and publishes the next |
| R-JOB-5 | A repeated delivery changes nothing; a failed step resumes from the last saved state |
| R-JOB-6 | Job status moves pending, running, completed or failed, and users can read it |
| R-JOB-7 | Competitor page discovery runs as a job |

## Acceptance criteria

| ID | Criterion |
|---|---|
| AC-JOB-1 | Trigger returns 202 with a job ID; another user's competitor is 404 |
| AC-JOB-2 | The call after the daily limit is 429, also when sent concurrently |
| AC-JOB-3 | A bad or missing signature is 401 and runs nothing |
| AC-JOB-4 | Delivering a step twice creates one report |
| AC-JOB-5 | A step that keeps failing marks the job failed after its retries |
| AC-JOB-6 | Adding a competitor returns without waiting for discovery |
| AC-JOB-7 | A full run works locally through the QStash development server |

## Design notes and open questions

- Free QStash allows 1,000 messages a day: count messages per job.
- Needs a place to store pipeline state between steps (a new table and migration).
- Open: whether a competitor shows a `discovering` state while its pages are found.
- A full real run took 263 seconds (2026-11-28), close to the 300-second step limit: split it.
- Discovery reads only part of a very large site within 20 seconds; a job can allow longer.
- `ResearchService.research` does not check ownership: the trigger route must.

## Tasks

Slices 004.x in [the checklist](../checklist.md), which tracks progress.
