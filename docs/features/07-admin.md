# Admin

**Last updated:** 2026-12-19
**Specs:** [007 Operate](../specs/007-operate.md) ·
[008 Password and admin sign-in](../specs/008-password-and-admin-auth.md) ·
[009 Audit logs](../specs/009-audit-logs.md) ·
[010 Admin users](../specs/010-admin-users.md) ·
[011 Plan limits](../specs/011-plan-limits.md)

This document explains what a superuser can see and do in ARCIP, and what is recorded about it. The
specs are the contract; this is the explanation.

## Contents

1. [A story](#a-story)
2. [What it covers and leaves out](#what-it-covers-and-leaves-out)
3. [How it works](#how-it-works)
4. [Data model](#data-model)
5. [Service layer](#service-layer)
6. [API reference](#api-reference)
7. [Security](#security)
8. [Edge cases](#edge-cases)
9. [Known gaps](#known-gaps)
10. [Status](#status)

## A story

Tunde looks after ARCIP and has a superuser account, made from the command line. This repository has
no screens, so Tunde works through the API or its interactive documentation.

Ada writes in that they cannot sign in. Tunde searches the users for `ada@`, sees that the account is
active and verified and has a password, and sends Ada a reset code. Tunde never sees the code.

A week later the cost list shows one account far ahead of the others. Tunde opens it and disables it
with the reason "scripted use". The account is signed out everywhere at once, its schedule is paused,
its waiting jobs are cancelled and nothing more is emailed to it. Nothing is deleted, so when the
owner explains themself, Tunde enables the account again. The schedule stays paused until the owner
turns it back on.

Bola asks for more research runs before a meeting. Tunde moves Bola to the paid plan and resets
today's count.

Chidi asked for their account to be deleted and then wrote to say it was a mistake. Tunde cancels the
deletion.

Each of these changes is a row in the admin audit log, with who did it, when and from which address.

## What it covers and leaves out

| Covered | Not covered |
|---|---|
| A separate admin sign-in | An admin screen; two-step login; staff invites or permission levels |
| Finding users and reading their account | Editing a user's profile or content; verifying an email by hand |
| Disable, enable, sign out, send a reset code | Seeing or setting a user's password |
| Delete on a user's behalf, and cancel a deletion | Erasing an account at once |
| Change a plan, reset today's runs | Billing |
| Job logs, the review list, costs, audit logs | Changing, hiding or resending a report; a limit that stops spending |

## How it works

### Admin accounts

Admins are separate accounts in the `admin_user` table, never users. No route creates one; a script
does:

```bash
python -m scripts.create_superuser --email you@example.com --name "Your Name"
python -m scripts.create_superuser --email you@example.com --reset-password
python -m scripts.create_superuser --email you@example.com --deactivate   # --force for the last one
```

In development, run it inside the API container (`docker compose exec api ...`).

They sign in at `POST /api/v1/admin/auth/login`, limited to 5 a minute per address. Admin and user
tokens are not interchangeable. The account is read on every request, so deactivating it takes effect
at once.

### Users

An account has one of three statuses:

| Status | Meaning |
|---|---|
| `active` | Can be used |
| `disabled` | Stopped by an admin. It wins over the next one |
| `pending_deletion` | Waiting to be erased |

| Action | What happens | Refused when |
|---|---|---|
| Disable, with a reason | Sessions end, the schedule pauses, unfinished jobs are cancelled and unsent emails dropped. Nothing is deleted. Signing in, resetting the password and registering again do not undo it | Already disabled |
| Enable | The reason is cleared and leftover sessions end. The schedule stays paused. An account waiting to be erased stays inactive until its owner signs in | Not disabled |
| Revoke sessions | The user is signed out everywhere | |
| Send a password reset | The same emailed code as "forgot password", with the same send limits | Unverified or inactive (409), sent too recently (429) |
| Delete, with a reason | The same 30-day deletion as the user's own request. Signing in restores it, unless the account is disabled | Already waiting |
| Cancel a deletion | The account is kept. A disabled one stays disabled; the schedule stays paused | Nothing is waiting |
| Change the plan | `free` or `paid`, from the next request. Competitors over the new cap are kept | Already on that plan |
| Reset runs | Today's count of manual research runs goes to zero | The count cannot be reset (500) |

A reason is 1 to 500 characters. The account holds the latest one.

### Plans

| Plan | Competitors | Manual research runs a day | Settings |
|---|---|---|---|
| free | 3 | 5 | `FREE_COMPETITORS`, `FREE_RUNS_PER_DAY` |
| paid | 15 | 30 | `PAID_COMPETITORS`, `PAID_RUNS_PER_DAY` |

Users see their own figures at `GET /api/v1/profile/usage`.

### Job logs and the review list

**Job logs** are the research jobs and alert scans of every user, newest first. Page discovery,
emails and timers are not jobs and are not listed. A job that failed does not store why.

**The review list** holds reports that scored below `QUALITY_SCORE_THRESHOLD` (4.0) or were rated
`REVIEW_MAX_RATING` (2) stars or less. The list gives the reason, the rating and its comment, never
the score or the text. An admin can read the text of a listed report only, and each reading is
recorded.

### Costs

`/admin/costs` gives each month's totals: model calls, tokens, dollars, searches and Firecrawl
credits. Those totals are complete. `/admin/costs/users` splits a month by user, but only from jobs
still kept, so it can total less. Dollars cover model calls only. How cost is collected, and the
monthly alert, are in [06 Operations](06-operations.md#cost).

### Audit logs

Two tables record who did what and when: `audit_log` for users and `admin_audit_log` for admins. A
row is written with the action, so a failed or unchanged action leaves none.

| Log | Records |
|---|---|
| Users | Registration, sign-in and sign-out, password reset and change, profile, competitor and schedule changes, research requests, ratings, export, deletion and restore |
| Admins | Sign-in and sign-out, password change, reading a report's text, every change to a user above, and the superuser script's actions (actor `script`) |

A row holds the actor's ID and email, the action, what was acted on and the names of changed fields,
never their values. Admin rows also hold the IP address and browser. The database refuses to change
or delete a row for 2 years; the daily cleanup then removes it. Erasing an account keeps its rows but
blanks the email. The logs are not in a user's export.

## Data model

| Table or field | Holds | Defined in |
|---|---|---|
| `AdminUser` | Admin accounts, with `is_superuser` and `is_active` | [admin/models.py](../../src/admin/models.py) |
| `User`: `disabled_at`, `admin_reason`, `is_active`, `deletion_requested_at`, `plan` | What admins change | [auth/models.py](../../src/auth/models.py) |
| `AuditLog`, `AdminAuditLog` | What users and admins did | [audit/models.py](../../src/audit/models.py) |
| `Job` usage fields, `MonthlyUsage` | What the cost routes add up | [research/models.py](../../src/research/models.py), [costs/models.py](../../src/costs/models.py) |

Every record is shown by its UUID; the integer key stays in the database
([spec 012](../specs/012-internal-ids.md)).

## Service layer

| Part | Role |
|---|---|
| [AdminAuthService](../../src/admin/auth_service.py) | Admin sign-in, sessions and the script's account actions |
| [AdminUserService](../../src/admin/users_service.py) | Actions on users, plans and costs |
| [AdminService](../../src/admin/service.py) | Job logs, the review list and reading the audit logs |
| [AdminUserRepository](../../src/admin/users_repository.py) | The user list, counts and cost totals |
| [audit/recorder.py](../../src/audit/recorder.py) | Writes audit rows |

## API reference

Paths start with `/api/v1/admin`. Send the token as `Authorization: Bearer <token>`.

### Signing in

| Method and path | Needs | Does |
|---|---|---|
| `POST /auth/login` | `email`, `password` | Returns `access` and `refresh` |
| `POST /auth/refresh` | admin refresh token | Returns a new pair; each token works once |
| `POST /auth/logout` | admin refresh token | Signs out this device |
| `POST /auth/logout-all` | admin access token | Signs out everywhere |
| `POST /auth/change-password` | admin access token; `current_password`, `new_password`, `confirm_new_password` | Ends other sessions and returns a new pair |

### Superuser routes

Lists take `limit` and `offset`.

| Method and path | Query or body | Does |
|---|---|---|
| `GET /users` | `search` (part of an email or name), `status` | Users, newest first |
| `GET /users/{id}` | | Profile, sign-in methods, status, schedule, counts and the cost of kept jobs |
| `POST /users/{id}/disable` | `reason` | Stops the account |
| `POST /users/{id}/enable` | | Undoes a disable |
| `POST /users/{id}/revoke-sessions` | | Signs the user out |
| `POST /users/{id}/password-reset` | | Emails a reset code |
| `DELETE /users/{id}` | `reason` | Starts the 30-day deletion |
| `POST /users/{id}/cancel-deletion` | | Keeps the account |
| `PUT /users/{id}/plan` | `plan` | Changes the plan |
| `POST /users/{id}/reset-runs` | | Zeroes today's runs |
| `GET /logs` | `status`, `job_type`, `competitor_id`, `date_from`, `date_to` | Jobs with user, competitor, times and cost |
| `GET /reports/review` | | Listed reports with reasons, rating, comment and owner |
| `GET /reports/review/{report_id}` | | One listed report with its text |
| `GET /costs` | | Monthly totals |
| `GET /costs/users` | `month` as `YYYY-MM` | Cost per user, highest first |
| `GET /audit-log` | `actor_id`, `actor_email`, `action` (repeatable), `target_type`, `target_id`, `from`, `to` | What admins did |
| `GET /user-audit-log` | the same | What users did |

`date_from` and `date_to` bound the time a job was created, both inclusive. A time without a zone is
read as UTC, and a date alone means its first moment.

| `err_code` | Status | Meaning |
|---|---|---|
| `unauthorized` | 401 | No token |
| `invalid_email_or_password` | 401 | Wrong email or password |
| `access_token_required` | 401 | Not an admin access token, such as a user's |
| `insufficient_permission` | 403 | An admin who is not a superuser |
| `forbidden` | 403 | The admin account is deactivated |
| `not_found` | 404 | No such user, or no such report on the review list |
| `user_state_conflict` | 409 | The account is not in a state for that action |
| `rate_limit_exceeded` | 429 | Too many requests, or a code was sent too recently |
| `validation_error` | 422 | A wrong field, filter or ID |

## Security

- Every route outside `/auth` needs an active superuser. A claim in a token does not make one.
- No response about a user holds their password hash, tokens or codes. Report text is open only while
  the report is on the review list.
- An admin cannot see a user's password or reset code.
- Users never see quality scores or costs.

## Edge cases

| Situation | What happens |
|---|---|
| An account is disabled while waiting to be erased | It is still erased on time; signing in does not restore it |
| A job is running when its owner is disabled | Its result is not saved |
| An email is being sent at that moment | It still goes |
| An account was made inactive by hand in the database | It shows as `disabled` |
| A user is erased, after the 30 days | Their audit rows stay, without the email |

## Known gaps

Numbers refer to the full list in [Known gaps](../KNOWN_GAPS.md).

- No two-step login, so a stolen password is enough (G-131).
- An admin can cancel a deletion the user asked for, and no email tells the user (G-142).
- Only the latest reason is kept, and the audit log does not copy it (G-143).
- Work started at the very moment of a disable may still run once (G-144).
- No limit stops spending in money, and one person can register several accounts (G-145).
- A user's cost covers only jobs still kept (G-141).
- The review list shows an owner's ID, not their name (G-111).
- The app connects as the tables' owner, so the database password could remove the audit protection
  (G-139).

## Status

Built and tested locally. Not deployed, and no real admin has used these routes.
