# Reports and delivery

**Last updated:** 2026-12-22
**Specs:** [005 Reports and delivery](../specs/005-reports.md), [017 Report resend](../specs/017-report-resend.md)

This document explains what happens to a finished report: how it is saved, emailed, read, searched
and rated. [03 Research](03-research.md) explains how it is written. The spec is the contract; this
is the explanation.

## Contents

1. [A story](#a-story)
2. [What it covers and leaves out](#what-it-covers-and-leaves-out)
3. [How it works](#how-it-works)
4. [Data model](#data-model)
5. [Service layer](#service-layer)
6. [API reference](#api-reference)
7. [Security](#security)
8. [Third-party services](#third-party-services)
9. [Edge cases](#edge-cases)
10. [Known gaps](#known-gaps)
11. [Status](#status)

## A story

Ada asked ARCIP to research a rival, call it Brightdesk. When the research finishes, the report is
saved and then emailed to the address on Ada's account. At the top is a warning that one page could
not be read, so Ada knows the picture may be incomplete.

One morning a mail outage had lasted longer than ARCIP's three tries, so a report for another rival never
reached Ada's inbox. Her list shows it as `not_sent`. She asks ARCIP to send it again, and a minute later it
is in her inbox.

A month later Ada's colleague asks when Brightdesk last mentioned an enterprise plan. Ada searches
their reports for "enterprise" and gets only the reports that mention it, newest first. Ada opens
one, finds the passage and follows the numbered source to check it.

The report missed Brightdesk's new API price, so Ada gives it three stars and says why. When Ada
tries to change the rating later, ARCIP answers that the report is already rated.

Bola, who also uses ARCIP, cannot see Ada's reports. If Bola guesses the ID of one, ARCIP answers
that there is no such thing.

## What it covers and leaves out

| Covered | Not covered |
|---|---|
| Saving one report for each completed research job (alert scans write none) | Editing a report, or deleting one on its own |
| Emailing it to its owner, with its warnings | Sending it to anyone else |
| Showing whether the email was sent, and sending it again if it was not | Resending a report that was already sent |
| Listing, reading and searching your own reports | Sharing reports between users or teams |
| One rating of 1 to 5 stars, with an optional comment | Changing or removing a rating |
| | Scheduled research and alerts (see [05](05-schedules-alerts.md)) |

## How it works

### From research to inbox

```
research job finishes
        |
        v
report saved, job marked completed   (one transaction)
        |
        v
"report-delivery" message queued
        |
        v
email sent  ---- fails ----> delivered again (3 attempts in all)
        |
        v
delivered_at recorded
```

Saving and emailing are separate, so a mail problem never loses a report: it can always be read
through the API.

### Delivery

[delivery.py](../../src/jobs/delivery.py), shared with alert emails, handles one queued message;
[reports/delivery.py](../../src/reports/delivery.py) says what a report email contains.

- It counts the attempt and holds the report for `JOB_LEASE_SECONDS` (300). Another delivery of the
  same message is told to wait.
- The send has `EMAIL_TIMEOUT_SECONDS` (30).
- On success it records `delivered_at`. A sent report is not sent again.
- A report is marked as pending (`email_pending`) from when research saves it until it is sent or
  given up.
- On failure it releases the report and asks the queue to deliver again, after
  `JOB_RETRY_DELAY_SECONDS` (60).
- After `JOB_STEP_ATTEMPTS` (3) failures it logs `report.delivery.failed` and stops. The report is
  kept, with `delivered_at` empty and `delivery_status` `not_sent`. The log names the kind of error, not
  its text. The user can then [send it again](#sending-it-again).
- If the message cannot be queued when the research finishes, the research queue's next delivery of
  the last step queues it.

### Delivery status

Every report carries `delivery_status`, worked out from the columns above and not stored:

| `delivery_status` | When | Meaning |
|---|---|---|
| `sent` | `delivered_at` is set | The email went out |
| `pending` | `email_pending` is true | Being sent, or waiting to be |
| `not_sent` | neither | Given up on after 3 failures, or saved before email delivery existed |

### Sending it again

`POST /api/v1/reports/{report_id}/resend` works only on a `not_sent` report. Under a lock on the report
it sets `email_pending`, zeroes the attempts and the lease, writes the audit row `report.resent`, and
queues the same `report-delivery` message with a new dedup ID (`resend-<id>-<seconds>`). The answer is
202 with `delivery_status` `pending`. From there it is the first send again: 3 attempts, the same lease,
timeout and idempotency key. If the queue is down the report stays `pending` and the sweep queues it.

A report that is `sent` or `pending` is refused with 409, so two clicks send one email. A user may ask
`RESEND_REQUESTS_PER_HOUR` (5) times an hour, counted in Redis under `rate_limit:resend:<user id>`;
refused asks count too.

### The sweep

A message can still be lost: the queue may be down for longer than it retries, or stop delivering.
A sweep runs every `DELIVERY_SWEEP_INTERVAL_SECONDS` (900) and queues up to 100 reports (and, for
[alerts](05-schedules-alerts.md), up to 100 of those) that are
still pending, are older than `DELIVERY_SWEEP_AFTER_SECONDS` (900) and are not being sent. It does
not add attempts: the limit of 3 still applies.

In development the worker's timer starts it. In production a QStash schedule has to call the sweep
route; **that schedule is not set up yet.**

### The email

The subject is `New report: <competitor name>`. The body is the report, turned from Markdown into
HTML inside [report.mjml](../../templates/report.mjml). Warnings appear at the top because research
writes them there. The internal quality score is not included.

Production sends through Resend, with the report's ID as an idempotency key so that a repeat is not
sent twice. Other environments send through the configured SMTP server.

### Search

Adding `q` to the list searches the text of your reports.

| You type | You get reports that |
|---|---|
| `enterprise pricing` | mention both words |
| `"free plan"` | contain the phrase |
| `api or webhook` | mention either |
| `pricing -careers` | mention pricing and not careers |

English word endings are ignored, so `prices` also finds `pricing`. Results are newest first, not
ordered by relevance. Only report text is searched, including its source addresses and warnings.
Common words such as "the" match nothing on their own, and currency signs are ignored.

The search uses PostgreSQL full-text search with an index on the report text.

## Data model

Defined in [models.py](../../src/reports/models.py).

| Table | Fields |
|---|---|
| `Report` | `id`, `user_id`, `competitor_id`, `job_id`, `content` (Markdown), `quality_score` (internal), `sources_count`, `status`, `created_at`, `delivered_at`, `email_pending`, `delivery_attempts`, `delivery_lease_until` |
| `Feedback` | `id`, `report_id`, `user_id`, `rating`, `comment`, `created_at` |

A job has at most one report, and a report at most one rating; the database enforces both. Research
saves reports with `status` `completed`. Deleting a competitor deletes its reports and their ratings.
Reports older than 12 months are removed, except each competitor's newest: see
[06 Operations](06-operations.md#retention).

## Service layer

| Part | Role |
|---|---|
| [ReportService](../../src/reports/service.py) | Ownership, listing, search and ratings |
| [ReportDeliveryService](../../src/reports/delivery.py) | Sends one report and records the outcome |
| [ReportRepository and FeedbackRepository](../../src/reports/repository.py) | Database access |
| [ResearchStepService](../../src/research/runner.py) | Saves the report and queues its email |
| [mail.py](../../src/mail.py) | Builds and sends the email |
| [dependencies.py](../../src/reports/dependencies.py) | Loads a report only for its owner |

## API reference

All routes need an access token (see [01-identity](01-identity.md)), sent as
`Authorization: Bearer <token>`.

| Method and path | Body or query | Returns |
|---|---|---|
| `GET /api/v1/reports` | `q` (up to 200 characters), `limit` (1 to 100, default 20), `offset` | A page of reports, newest first, without their text, with `meta` giving `total`, `limit` and `offset` |
| `GET /api/v1/reports/{report_id}` | | The report with `content` and its `feedback`, or `null` |
| `POST /api/v1/reports/{report_id}/resend` | | 202 with `id` and `delivery_status` (`pending`) |
| `POST /api/v1/reports/{report_id}/feedback` | `rating` (whole number, 1 to 5), `comment` (optional, up to 2000 characters) | 201 with the rating |
| `GET /api/v1/reports/{report_id}/feedback` | | The rating |

Each report in a list or on its own has `id`, `status`, `sources_count`, `created_at`,
`delivered_at`, `delivery_status` and `competitor`. The competitor carries its `product_id` and `product_name`, so two
reports on a company tracked under two products can be told apart. Opportunities and Threats compare
the competitor with that product; see [08 Products](08-products.md#in-the-report).

| `err_code` | Status | Meaning |
|---|---|---|
| `not_found` | 404 | No such report, it belongs to someone else, or it has no rating yet |
| `feedback_already_exists` | 409 | The report is already rated |
| `report_not_resendable` | 409 | The report was sent, or is being sent |
| `rate_limit_exceeded` | 429 | More than 5 resends in an hour |
| `validation_error` | 422 | A value is missing, out of range, too long or malformed |

The queue calls two more routes, which users cannot:

| Method and path | Body | Notes |
|---|---|---|
| `POST /api/v1/jobs/report-delivery` | `report_id` | Needs the queue's signature, otherwise 401. In development Celery does this work without the route |
| `POST /api/v1/jobs/report-sweep` | `{}` | The same; called on a timer |

## Security

- Another user's report is reported as not found, for reading and for rating.
- `quality_score` is in no response and not in the email.
- A resend is only for the report's owner, is limited per user, and its audit row holds no report text.
- A report quotes pages from the internet, so the email treats its text as untrusted: HTML is shown
  as text, `javascript:` and similar links are not made clickable, and images are turned off, so
  opening the email loads nothing from the addresses in the report.
- The competitor's name is escaped in the email, and line breaks are removed from the subject.
- The API returns `content` as Markdown, as written. An app that displays it must not run HTML in it.
- Search text is passed to the database as a value, never as part of the query.

## Third-party services

| Service | Used for | Settings |
|---|---|---|
| Resend | Email in production | `RESEND_API_KEY`, `RESEND_FROM_EMAIL` |
| An SMTP server | Email elsewhere | `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USERNAME`, `MAIL_PASSWORD`, `MAIL_FROM` |
| QStash | Queues delivery in production | See [03 Research](03-research.md) |

## Edge cases

| Situation | What happens |
|---|---|
| The mail server is down | The send is tried 3 times; the report can still be read |
| The email template is broken | It counts as a failed attempt |
| The same delivery message arrives twice | One email is sent |
| The competitor is deleted before the email goes out | Nothing is sent |
| The email message is lost | The next sweep queues it |
| A report is deleted while being rated | 404 |
| Two ratings arrive together | One is saved, the others get 409 |
| Two resends arrive together | One is saved and queued, the other gets 409 |
| The queue is down at a resend | 202; the report is `pending` and the sweep queues it |
| A blank comment | Saved without a comment |
| A search with no match | An empty page, not an error |

## Known gaps

The full list for review, with numbers, is in [Known gaps](../KNOWN_GAPS.md).

- **No real report email has been sent.** Delivery is tested with a stand-in mail server.
- **Production has no sweep schedule yet,** so there an email whose message is lost is not recovered.
- **The user is not told** when delivery gives up, except by `delivery_status` when they read their
  reports (G-160). Alert emails cannot be resent (G-161).
- **A duplicate is possible** with SMTP if a send succeeds but recording it fails.
- **Older reports** saved before email delivery was added are not sent on their own, but show `not_sent`
  and can be resent.
- **Search** is tuned for English and does not rank by relevance.
- **Ratings** cannot be changed. Only admins act on them, through the review list in
  [07 Admin](07-admin.md).

## Status

Built and tested locally. Not deployed. Resend and QStash have not been used (nor for a resend), the email has not been
checked in a real mail client, and no report from real research has been opened through these routes.
