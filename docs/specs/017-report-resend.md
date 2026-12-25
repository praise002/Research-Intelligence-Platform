# Spec 017: Telling the user a report was not emailed, and sending it again

**Status:** Approved (2026-12-22).
**Depends on:** specs 005, 006 (the shared delivery job)
**Answers:** G-10 (the user is not told when delivery gives up, no resend) and G-45 (a mail outage uses up
the 3 attempts and the sweep leaves the report alone).

## Goal

A user can see whether a report's email was sent, is on its way, or was not sent, and can ask for it to
be sent again when it was not.

## Why

After 3 failed attempts the report is kept with `delivered_at` empty and one log line. The API cannot
tell "on its way" from "given up", and nothing can restart the send, so a mail outage of a few minutes
loses the email for good. Reports saved before delivery existed are in the same state.

## Out of scope

- Telling the user by email, push or any other channel. Email is the channel that failed; the answer is
  in the API, where the user already reads reports.
- Sending a report that was delivered, or to another address (spec 005 leaves both out).
- Resending alert emails (the same job could, but alerts have no read route to show the state).
- A new sweep rule: the sweep still leaves a given-up report alone.

## Requirements

| ID | Requirement |
|---|---|
| R-RSD-1 | Every report in a list or on its own carries `delivery_status`: `sent` when `delivered_at` is set, `pending` when `email_pending` is true, otherwise `not_sent` |
| R-RSD-2 | `POST /api/v1/reports/{report_id}/resend` for a `not_sent` report sets `email_pending`, zeroes `delivery_attempts`, clears the lease, queues one `report-delivery` message, and answers 202 with the report's `delivery_status` (`pending`) |
| R-RSD-3 | The report is locked while the state is read and changed, so two requests together queue one message and the second gets 409 |
| R-RSD-4 | A report that is `sent` or `pending` answers 409 `report_not_resendable`, and changes nothing |
| R-RSD-5 | Another user's report, or none, is 404, as for every report route |
| R-RSD-6 | If the message cannot be queued the report stays `pending` and the sweep queues it; the answer is still 202 |
| R-RSD-7 | The resend is delivered by the same job as the first send: same 3 attempts, lease, timeout and idempotency key (`report-<uuid>`, which Resend never accepted for a report that was not sent) |
| R-RSD-8 | A resend is recorded as the audit action `report.resent`, with no report text and no changed fields (the row names the user as every user audit row does) |
| R-RSD-9 | Resends are limited to `RESEND_REQUESTS_PER_HOUR` (5) per user, answered 429 with the existing rate-limit error |
| R-RSD-10 | A report saved before delivery existed is `not_sent` and can be sent the same way |
| R-RSD-11 | No new table. Migration none: the status is derived from existing columns |

## Acceptance criteria

| ID | Criterion |
|---|---|
| AC-RSD-1 | A report with `delivered_at` set shows `sent`; one with `email_pending` shows `pending`; one with neither shows `not_sent`, in the list and on its own |
| AC-RSD-2 | After 3 failed sends (fake mail failing), the report reads `not_sent` |
| AC-RSD-3 | `POST resend` on that report answers 202 and `pending`, queues exactly one `report-delivery` message, and with the mail working the report ends `sent` with `delivered_at` set |
| AC-RSD-4 | `POST resend` on a `sent` report and on a `pending` report answers 409 `report_not_resendable` and queues nothing |
| AC-RSD-5 | Two simultaneous resends of a `not_sent` report: one 202, one 409, one message |
| AC-RSD-6 | Another user's report and an unknown ID answer 404 |
| AC-RSD-7 | With the queue down, the answer is 202, the report is `pending`, and the next sweep queues it |
| AC-RSD-8 | A resend writes one `report.resent` audit row holding no report text |
| AC-RSD-9 | The sixth resend in an hour answers 429, and the report is unchanged |
| AC-RSD-10 | A report with `email_pending` false and `delivered_at` null, as saved before delivery existed, can be resent |
| AC-RSD-11 | `quality_score` is still in no response |
