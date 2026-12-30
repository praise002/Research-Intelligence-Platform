# Spec 008: Password sign-in, admin accounts and identity gaps

**Status:** Approved 2026-12-18
**Depends on:** spec 007
**Modelled on:** SupportIQ's `src/identity/`

## Goal

People can sign in with an email and password. Admins are separate accounts with their own login.
The known gaps in [01 Identity](../features/01-identity.md#known-gaps) are closed.

## Out of scope

From SupportIQ's design: two-step login, permission groups, staff invites, the admin IP allowlist and
admin password reset by email (the script resets it). The frontend.

## Requirements

### Password sign-in

| ID | Requirement |
|---|---|
| R-AUTH-1 | Register with name, email and password. A 6-digit code is emailed; no tokens yet |
| R-AUTH-2 | Verifying the code with the registration password marks the email verified and returns tokens. The code can be resent |
| R-AUTH-3 | Login takes email and password. An unverified account is refused |
| R-AUTH-4 | Forgot password: email a code, exchange it for a single-use reset token, set a new password. All sessions end |
| R-AUTH-5 | A signed-in user changes their password. Other sessions end and a new token pair is returned |
| R-AUTH-6 | Codes live in Redis: 10 minutes, 120 seconds between sends, 3 resends an hour, locked for an hour after 5 wrong tries. Sign-up and reset codes are separate |
| R-AUTH-7 | Passwords: 8 to 64 characters with upper case, lower case, digit and symbol, not common, `zxcvbn` score 3 or more. Hashed with Argon2 |
| R-AUTH-8 | Login, verify, resend and forgot-password answer the same for unknown and known addresses. Register is the exception, as in SupportIQ |
| R-AUTH-9 | Register, login and code routes are rate limited per address |

Routes, under `/api/v1/auth`: `register`, `verify-email`, `resend-otp`, `login`, `forgot-password`,
`verify-reset-otp`, `reset-password`, `change-password`. Success and errors use ARCIP's envelopes.
Tokens stay in the response body, as they are now.

### Google and password accounts

| ID | Requirement |
|---|---|
| R-AUTH-10 | Google sign-in is refused unless Google says `email_verified` |
| R-AUTH-11 | A Google account is matched on `google_id` as well as email; a different ID is refused |
| R-AUTH-12 | Google sign-in on a verified password account is refused. On an unverified one, the Google owner takes it over and the password is removed, so nobody can hold another person's address |
| R-AUTH-13 | A Google user can set a password through forgot password, and can then use either |

### Admin accounts

| ID | Requirement |
|---|---|
| R-ADM-1 | Admins are in their own `admin_user` table with `is_superuser`, apart from users. `user.role` is removed |
| R-ADM-2 | `scripts/create_superuser.py` creates, deactivates and resets the password of a superuser. It refuses to deactivate the last active one |
| R-ADM-3 | `/api/v1/admin/auth/login`, `refresh`, `logout`, `logout-all`, `change-password`; login is limited to 5 a minute |
| R-ADM-4 | Admin and user tokens are not interchangeable |
| R-ADM-5 | The existing admin routes require an active superuser |

### Other identity gaps

| ID | Requirement |
|---|---|
| R-IDN-1 | Two first Google sign-ins at once both succeed |
| R-IDN-2 | A failed Google sign-in redirects to `FRONTEND_CALLBACK_URL?error=<err_code>` |
| R-IDN-3 | Signing out cancels that session's access token at once. Each authenticated request makes one Redis read |

## Acceptance criteria

| ID | Criterion |
|---|---|
| AC-AUTH-1 | Register, verify, login works end to end; login before verifying is refused |
| AC-AUTH-2 | The sixth wrong code is refused even if a later one is right; an expired or used code fails |
| AC-AUTH-3 | After a reset, the old password and old sessions fail, and the reset token cannot be reused |
| AC-AUTH-4 | Unknown and known addresses get identical answers on login, resend and forgot-password |
| AC-AUTH-5 | A weak password is refused with 422 |
| AC-AUTH-6 | Unverified Google email and mismatched `google_id` are refused; an unverified password account is taken over |
| AC-ADM-1 | A user token gets 401 on admin routes; an admin token gets 401 on user routes |
| AC-ADM-2 | A deactivated admin is refused on the next request |
| AC-IDN-1 | After logout, the access token gets 401 |
| AC-IDN-2 | Concurrent first sign-ins create one user and both get a code |

## Slices

1. **008.1** Google and sign-out gaps (R-AUTH-10, 11, R-IDN-1 to 3)
2. **008.2** Register, verify, resend, login (R-AUTH-1 to 3, 6 to 9, 12)
3. **008.3** Forgot, reset and change password (R-AUTH-4, 5, 13)
4. **008.4** Admin accounts (R-ADM-1 to 5)

## Effects on existing data

- Existing Google users are marked verified.
- Anyone with `role = admin` loses admin access until the script creates their admin account.
- Tokens issued before this change stop working, so everyone signs in again.
- New dependency: `zxcvbn`.

## Not fixable here

Google sign-in and email delivery are tested with stand-ins. Confirming the real services needs a
manual run with your own Google account and mailbox.

## Choices made while building

- SupportIQ keeps the first password when an unverified address registers again. Here the latest one
  wins, saved only when its code is sent, so someone who registered your address first cannot keep
  their password on your account.
- `resend-otp`, `forgot-password` and code checks never report a cooldown or lock, unlike SupportIQ,
  because only real accounts would get those answers.
- Reset tokens are random values in Redis, not signed tokens.
- `verify-email` also takes the password (approved 2026-12-19), which SupportIQ does not. Without it,
  whoever registered an address first could have its owner activate their password.
