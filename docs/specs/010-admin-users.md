# Spec 010: Admin user management and costs

**Status:** Approved (2026-12-19)
**Depends on:** specs 008 and 009
**Modelled on:** SupportIQ's admin tenant-user and cost routes

## Goal

A superuser can find a user, help them with their account, stop their access, and see what model
calls cost.

## Out of scope

Staff invites, permission groups and two-step login; creating or editing a user's profile or content;
erasing an account at once; verifying an email by hand; a limit
that stops spending; the frontend.

## Routes

All under `/api/v1/admin`, for superusers only. A user token gets 401.

| Route | Does |
|---|---|
| `GET /users` | Users, newest first, paged. Filters: `search` (part of an email or name), `status` |
| `GET /users/{id}` | One user: profile, plan, sign-in methods, verified, status, reason, dates, schedule status, counts of competitors, jobs and reports, and the model cost of their kept jobs |
| `POST /users/{id}/disable` | Body `reason`. Stops the account |
| `POST /users/{id}/enable` | Undoes a disable |
| `POST /users/{id}/revoke-sessions` | Signs the user out everywhere |
| `POST /users/{id}/password-reset` | Emails the user a reset code. The admin never sees it |
| `DELETE /users/{id}` | Body `reason`. Starts the same 30-day deletion as the user's own request |
| `POST /users/{id}/cancel-deletion` | Stops a waiting deletion, whoever asked for it |
| `GET /costs` | Monthly totals, newest first, paged |
| `GET /costs/users?month=YYYY-MM` | Cost per user for one month, highest first, paged |

`status` is `active`, `disabled` (by an admin) or `pending_deletion`. A disabled account that is
also waiting to be erased shows as `disabled`, with its erase date.

## Data

`user` gains `disabled_at` and `admin_reason` (1 to 500 characters). Neither is in the user's export.
Both are erased with the account.

## Requirements

| ID | Requirement |
|---|---|
| R-ADM-1 | Disabling ends every session, pauses the schedule, cancels unfinished jobs and drops unsent emails. It deletes nothing |
| R-ADM-2 | A disabled user cannot sign in by password or Google, reset their password, register again or be sent a code, the refused attempt changes nothing, and signing in does not undo it |
| R-ADM-3 | Enabling clears `disabled_at` and `admin_reason` and ends any session left over. The schedule stays paused. An account waiting to be erased stays inactive until its owner signs in |
| R-ADM-4 | Disabling an account that is waiting to be erased does not stop the erasure |
| R-ADM-5 | Deleting on a user's behalf behaves as `DELETE /profile` does: signing in within 30 days restores it |
| R-ADM-6 | A password reset uses the existing code flow and its send limits. It is refused for an unverified or inactive account (409), and 429 within the send limit |
| R-ADM-7 | Repeating disable, enable or delete changes nothing and answers 409. An unknown user is 404 |
| R-ADM-8 | Each change writes one `admin_audit_log` row targeting the user: `admin.user_disabled`, `admin.user_enabled`, `admin.user_sessions_revoked`, `admin.user_password_reset_sent`, `admin.user_deletion_requested`, `admin.user_deletion_cancelled`. The reason is not copied into the log |
| R-ADM-9 | No response holds a password hash, token, code or report text |
| R-ADM-10 | Costs are dollars for model calls. Monthly totals are complete. Per-user figures come from jobs still kept (90 days, and not those of deleted competitors), and the response says so |
| R-ADM-11 | Cancelling a deletion clears the request and reactivates the account. A disabled account stays disabled and keeps its reason. The schedule stays paused. It is refused when no deletion is waiting (409) |

## Acceptance criteria

| ID | Criterion |
|---|---|
| AC-ADM-1 | The list finds a user by part of their email or name, and filters by each status |
| AC-ADM-2 | After disable, the user's tokens get 401, both sign-ins are refused, and no job or email of theirs remains pending |
| AC-ADM-3 | A disabled account waiting to be erased is not restored by signing in, and is erased on time |
| AC-ADM-4 | After enable, the user can sign in; their schedule is paused |
| AC-ADM-5 | An admin deletion is restored by signing in within 30 days, and erased after |
| AC-ADM-6 | Each change writes exactly its audit row; a refused one writes none |
| AC-ADM-7 | A user token gets 401 on every route |
| AC-ADM-8 | Cost totals match the stored usage, per month and per user |
| AC-ADM-9 | After an admin cancels a deletion, the account is not erased and its owner can sign in; a disabled one still cannot |

## Slices

1. **010.1** `disabled_at`, disable, enable, revoke sessions (R-ADM-1 to 4)
2. **010.2** User list and detail
3. **010.3** Password reset, deletion and cancelling it (R-ADM-5, 6, 11)
4. **010.4** Costs (R-ADM-10)

Closes known gaps G-86 (a disabled user's work carries on) and G-126 (restoring a disabled account).
