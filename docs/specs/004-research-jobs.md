# Spec 004: Research jobs

**Status:** Approved 2026-11-28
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
| R-JOB-3 | In production QStash calls signed endpoints; unsigned calls are refused. In development a Celery worker runs the same steps (D13) |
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
| AC-JOB-7 | A full run works locally through a Celery worker |

## Design notes

- Five kinds of step (gather, summarise, write, check, evaluate) over the graph's own nodes. A job
  takes 5 to 13 queue messages, plus retries; discovery takes 1. Free QStash allows 1,000 a day (D30).
- `JobCheckpoint` holds an unfinished job's state, step number and lease. It is removed when the job
  ends (D31).
- A finished job saves one report; reading and emailing reports are spec 005 (D28).
- A competitor shows `discovery_status`: pending, discovering, ready or failed (D29).
- Discovery in a job may take up to `DISCOVERY_TIMEOUT_SECONDS` (120).

## Changes

- 2026-11-29: Celery replaces the QStash development server for development, at the user's request
  (R-JOB-3, AC-JOB-7, D13).

## Tasks

Slices 004.x in [the checklist](../checklist.md), which tracks progress.
