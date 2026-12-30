# Spec 009: Audit logs

**Status:** Approved (2026-12-19)
**Depends on:** spec 008
**Modelled on:** SupportIQ's `src/audit/` and `docs/specs/audit.md`

## Goal

A superuser can find out who did what and when, for a support case, a security incident or a dispute.

## Out of scope

A log that users can read; failed logins (they stay in the application logs); reads other than an
admin opening a report's text; work done by timers and workers; the frontend.

## Data

Two tables, as SupportIQ has.

| Column | `audit_log` (users) | `admin_audit_log` (admins) |
|---|---|---|
| `id` | UUID | UUID |
| `actor_id` | the user; not a foreign key | the admin; not a foreign key |
| `actor_email` | copied when written | copied when written |
| `action` | code | code |
| `target_type`, `target_id` | the row acted on; the account for sign-ins, sign-outs and run now | the row acted on |
| `changed_fields` | column names only, never values | column names only |
| `ip`, `user_agent` | | from the request; empty for the script |
| `created_at` | set by the database | set by the database |

SupportIQ's `tenant_id`, `reason` and before/after values are left out: ARCIP has no tenants, and
admins cannot yet change another account.

## Actions

| `audit_log` action | Written when |
|---|---|
| `auth.registered` | a password account is verified, or a Google account is created |
| `auth.login` | password login, Google sign-in, email verification |
| `auth.logout`, `auth.sessions_revoked` | sign-out on one device, or all |
| `auth.password_reset_completed`, `auth.password_changed` | reset, change |
| `profile.updated` | a profile field changes |
| `competitor.created`, `competitor.updated`, `competitor.deleted` | |
| `research.requested` | run research, run now |
| `schedule.updated` | schedule saved, paused or activated with a change |
| `report.rated` | |
| `privacy.exported`, `privacy.deletion_requested`, `privacy.account_restored` | |

| `admin_audit_log` action | Written when |
|---|---|
| `admin.login`, `admin.logout`, `admin.sessions_revoked`, `admin.password_changed` | the admin auth routes |
| `admin.report_read` | a report's text is opened from the review list |
| `admin.created`, `admin.deactivated`, `admin.password_reset` | the superuser script; the actor is `script` |

## Requirements

| ID | Requirement |
|---|---|
| R-AUD-1 | Each action writes one row in the same transaction. If the action rolls back, or changes nothing, no row is written. A research request is recorded with the jobs it creates, even if queueing them then fails; a sign-out's row is committed just after Redis ends the session |
| R-AUD-2 | No row holds a password, hash, token, code, or any report, comment or page text. There is no free-text column |
| R-AUD-3 | `changed_fields` is refused unless each name is a column of the target's table |
| R-AUD-4 | Append-only: a database trigger refuses updates, and refuses deleting a row younger than 2 years |
| R-AUD-5 | The daily cleanup deletes rows older than 2 years |
| R-AUD-6 | `GET /api/v1/admin/audit-log` (admin actions) and `GET /api/v1/admin/user-audit-log`, superusers only, newest first, paged. Filters: `actor_id`, `actor_email`, `action` (repeatable), `target_type`, `target_id`, `from`, `to`. An unknown filter is 422 |

## Acceptance criteria

| ID | Criterion |
|---|---|
| AC-AUD-1 | Each listed action produces exactly its row, with actor and target |
| AC-AUD-2 | A failed or no-op action produces no row |
| AC-AUD-3 | No column of any row contains a password, code or token used in the test |
| AC-AUD-4 | A direct update, and a delete of a recent row, are refused by the database |
| AC-AUD-5 | Cleanup removes a 25-month-old row and keeps a 23-month-old one |
| AC-AUD-6 | A user token gets 401 on both routes; filters narrow the results |

## Erased accounts

When an account is erased (spec 007, AC-OPS-6), its rows keep what happened and when, but the email
is blanked in the same transaction. This is the only update the trigger allows, and only on
`audit_log`. The logs are not part of the user's data export.

## Slices

1. **009.1** Tables, trigger, recorder, retention (R-AUD-1 to 5)
2. **009.2** User actions
3. **009.3** Admin actions and the two routes (R-AUD-6)
