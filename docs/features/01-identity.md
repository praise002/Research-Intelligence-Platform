# Identity: sign-in, tokens and profile

**Last updated:** 2026-12-25
**Specs:** [001 Stabilise](../specs/001-stabilise.md) ·
[002 Conventions](../specs/002-conventions.md) ·
[008 Password and admin sign-in](../specs/008-password-and-admin-auth.md) ·
[019 Restored flag](../specs/019-restored-flag.md)

This document explains how people sign in to ARCIP, stay signed in, sign out and edit their profile.
The specs are the contract; this is the explanation.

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

Ada runs marketing at a small software company and wants to try ARCIP. This repository has no screens
of its own, so what Ada sees comes from a separate web app; the steps below are what happens behind
it.

Ada chooses "Sign in with Google", picks their work account, and lands back in the app. Because this
is their first visit, an account is created from their Google name and email address, and a welcome
email is sent to them. The app receives a short code, not Ada's tokens, and trades the code for them.

An hour later Ada is still working. The app's access token has run out, so it quietly swaps its
refresh token for a new pair. Ada notices nothing.

Ada then fixes the company name on their profile. Before going home they remember signing in on a
shared computer that morning, and choose "Sign out everywhere". No device can renew its sign-in any
more. A device that still holds an unexpired access token can use it until it runs out, at most an
hour later.

Ben does not use Google. Ben registers with an email address and a password, types in the 6-digit code
that arrives, and is signed in. A month later Ben forgets the password, asks for a new code and sets a
new one, which signs every other device out.

When Tunde, the team's admin, disables a departed colleague's account, the colleague is signed out
and refused from then on.

## What it covers and leaves out

| Covered | Not covered |
|---|---|
| Sign-up and sign-in with Google, or with an email and password | Two-step login, other providers |
| Email verification codes, password reset and change | Changing the email address. Export and deletion are in [06 Operations](06-operations.md) |
| Access and refresh tokens, sign-out on one or all devices | Disabling a user, which is in [07 Admin](07-admin.md#users) |
| A welcome email, and reading and editing the profile | Admin accounts, which are in [07 Admin](07-admin.md) |
| A rate limit on sign-in routes | |

## How it works

### Signing in with Google

```
app            ARCIP                        Google
 |  GET /google  |                             |
 |-------------->|---- redirect -------------->|  the person chooses an account
 |               |<--- /google/callback -------|
 |               |  find or create the user
 |               |  create tokens, hold them for 60 seconds under a one-time code
 |<--- redirect to FRONTEND_CALLBACK_URL?code=...&is_new=...
 |  POST /token/exchange {code}
 |<--- {access, refresh}
```

Tokens never appear in an address bar or a server log of URLs: only the one-time code does, and it
works once.

- A new user is created from Google's profile. The first name falls back to the full name, then to
  the start of the email address. A missing family name is allowed. Long names are cut to 50
  characters.
- The email address is stored in lower case.
- A welcome email is queued for new users. If it cannot be sent, sign-in still succeeds.
- Google must say the address is verified, and an account keeps the Google ID it first had.
- A failure returns the browser to `FRONTEND_CALLBACK_URL?error=<err_code>`.

### Signing in with a password

```
POST /register {first_name, last_name, email, password}   -> a 6-digit code is emailed
POST /verify-email {email, otp, password}                 -> {access, refresh}
POST /login {email, password}                             -> {access, refresh}
```

- A password has 8 to 64 characters with upper case, lower case, a digit and a symbol, and must be
  hard to guess (`zxcvbn` score 3 or more). It is stored as an Argon2 hash.
- A code lasts 10 minutes. Codes go out at most every 2 minutes and 4 times an hour. Five wrong tries
  lock the address for an hour. Sign-up and reset codes are kept apart.
- Registering an unverified address again replaces its name and password, but only when a new code is
  sent, so a code always belongs to the password entered with it.
- Verifying needs the code and the password, so a code cannot activate a password somebody else
  chose for the address. Both mistakes answer `invalid_otp`; registering again sends a fresh code,
  within the send limits above. While a limit or lock applies, `register` still answers `201` but
  sends nothing.
- Answers do not show whether an address has an account, except on `register`.

### Forgotten and changed passwords

`forgot-password` emails a code, `verify-reset-otp` trades it for a reset token that works once within
10 minutes, and `reset-password` sets the new password and ends every session. A signed-in user uses
`change-password`, which needs the current one, ends the other sessions and returns a new pair.

### Both ways of signing in

- A Google user can set a password through `forgot-password`, and can then use either.
- Google sign-in is refused for a verified password account.
- If an address was registered with a password but never verified, its Google owner takes the account
  over and that password is removed.

### Tokens

Both are signed JSON Web Tokens carrying the user's ID, email and session ID.

| Token | Lasts | Setting | Checked against |
|---|---|---|---|
| Access | 60 minutes | `ACCESS_TOKEN_EXPIRY` | Its signature, the open session in Redis, then the user in the database |
| Refresh | 7 days | `REFRESH_TOKEN_EXPIRY` | Its signature, and that it is its session's current token |

Refreshing replaces the refresh token: each one works once. The user is read again from the database,
so a disabled account is refused. If two requests try to use the same
refresh token, only one gets a new pair.

### Signing out

- **This device:** the app sends its refresh token, and that session ends.
- **Everywhere:** the app sends its access token, and all of the user's sessions end.

Either way the session's access tokens stop working at once.

### Profile

A user reads and edits their own profile only. Only the fields sent are changed. Names cannot be
blank or null; the company name can be cleared by sending null.

## Data model

The `User` table ([models.py](../../src/auth/models.py)):

| Field | Notes |
|---|---|
| `id` | Integer key, never shown outside |
| `uuid` | Random UUID, returned as `id` |
| `first_name`, `last_name` | Up to 50 characters; the last name may be empty |
| `company` | Optional, editable |
| `email` | Unique, not editable |
| `google_id`, `auth_provider` | Set for Google accounts |
| `password_hash` | Empty until a password is set |
| `is_email_verified` | True for Google accounts, and after the emailed code |
| `is_active` | False blocks the account |
| `deletion_requested_at` | Set while the account waits to be erased. Signing in within 30 days clears it and enables the account |
| `plan` | `free` or `paid`; shown on the profile, not yet used |
| `created_at`, `updated_at` | Set by the database |

Redis holds:

| Key | Holds | Expires |
|---|---|---|
| `sessions:user:<user id>` | Each open session and its current refresh token | 7 days after the latest token |
| `otp:<purpose>:<email>` | An emailed code | 10 minutes |
| `otp:cooldown:`, `otp:sends:`, `otp:attempts:`, `otp:locked:` `<email>` | Limits on codes | 2 minutes to 1 hour |
| `reset_token:<hash>` | The user a reset token belongs to | 10 minutes |
| `login_code:<code>` | A token pair waiting to be collected | 60 seconds |
| `rate_limit:<route>:<address>` | Request count | 60 seconds |

## Service layer

| Part | Role |
|---|---|
| [AuthService](../../src/auth/service.py) | Google sign-in, refresh and sign-out rules |
| [PasswordService](../../src/auth/password_service.py) | Registration, password sign-in, reset and change |
| [sessions.py](../../src/auth/sessions.py) | Token pairs tied to a session, for users and admins |
| [AuthRepository](../../src/auth/repository.py) | Reads and creates users |
| [RedisService](../../src/auth/redis.py) | Sessions, emailed codes and reset tokens |
| [dependencies.py](../../src/auth/dependencies.py) | Reads tokens from requests and finds the current user |
| [security.py](../../src/auth/security.py) | Creates and decodes tokens |
| [ProfileService](../../src/profile/service.py) | Reads and updates the profile |
| [mail.py](../../src/mail.py) | Renders and sends email |

## API reference

Paths start with `/api/v1`. Interactive documentation is at `/api/v1/docs`.

| Method and path | Needs | Does |
|---|---|---|
| `GET /api/v1/auth/google` | nothing; open it in a browser | Redirects to Google |
| `GET /api/v1/auth/google/callback` | called by Google | Finds or creates the user and redirects with a code. Not listed in the interactive documentation |
| `POST /api/v1/auth/register` | `first_name`, `last_name`, `email`, `password` | 201; emails a code |
| `POST /api/v1/auth/verify-email` | `email`, `otp`, `password` | Returns `access`, `refresh` and `restored` |
| `POST /api/v1/auth/resend-otp` | `email` | Sends another code |
| `POST /api/v1/auth/login` | `email`, `password` | Returns `access`, `refresh` and `restored` |
| `POST /api/v1/auth/forgot-password` | `email` | Emails a reset code |
| `POST /api/v1/auth/verify-reset-otp` | `email`, `otp` | Returns `reset_token` |
| `POST /api/v1/auth/reset-password` | `reset_token`, `new_password`, `confirm_new_password` | Sets the password |
| `POST /api/v1/auth/change-password` | access token; `current_password`, `new_password`, `confirm_new_password` | Returns a new pair |
| `POST /api/v1/auth/token/exchange` | `{"code": "..."}` | Returns `access`, `refresh` and `restored` |
| `POST /api/v1/auth/token/refresh` | refresh token | Returns a new pair |
| `POST /api/v1/auth/logout` | refresh token | Signs out this device |
| `POST /api/v1/auth/logout/all` | access token | Signs out everywhere |
| `GET /api/v1/profile` | access token | Returns the profile |
| `PATCH /api/v1/profile` | access token; any of `first_name`, `last_name`, `company` | Updates the profile |

Tokens are sent as `Authorization: Bearer <token>`.

Successful answers have this shape:

```json
{"status": "success", "message": "Profile retrieved", "data": {"first_name": "Ada"}}
```

Failures have this one, and validation failures add an `errors` object naming each field:

```json
{"status": "failure", "message": "Not authenticated", "err_code": "unauthorized"}
```

| `err_code` | Status | Meaning |
|---|---|---|
| `unauthorized` | 401 | No token, or the user no longer exists |
| `invalid_token` | 401 | Bad, expired or already used token |
| `access_token_required` | 401 | A refresh token was sent where an access token is needed |
| `refresh_token_required` | 401 | The reverse |
| `google_auth_failed` | redirect | Google sign-in did not complete |
| `invalid_email_or_password` | 401 | Wrong email or password |
| `account_not_verified` | 403 | The emailed code has not been entered |
| `user_already_exists` | 409 | Registering a verified or Google address |
| `invalid_otp` | 400 | Wrong, expired, used or locked code, or on `verify-email` a wrong password |
| `invalid_current_password` | 422 | Wrong current password |
| `invalid_login_code` | 401 | Unknown, expired or used code |
| `forbidden` | 403 | The account is disabled |
| `not_found` | 404 | Profile not found |
| `validation_error` | 422 | A field is wrong |
| `rate_limit_exceeded` | 429 | Too many requests |

## Security

- Tokens are signed with `JWT_SECRET` using `JWT_ALGORITHM`.
- `SECRET_KEY` signs the short-lived cookie that protects the Google sign-in round trip.
- Per client address and minute ([rate_limit.py](../../src/rate_limit.py)): 5 for register, login,
  resend, forgot, reset and change; 20 for code checks; `AUTH_RATE_LIMIT_PER_MINUTE` (20), shared, for
  Google, exchange and refresh. Sign-out is not limited.
- A verified password account cannot be taken over by signing in with Google using the same address.
- Requests are accepted only for the host names in `ALLOWED_HOSTS` (plus Vercel's own), and browser
  calls only from `BACKEND_CORS_ORIGINS` ([middleware.py](../../src/middleware.py)).
- Each response carries an `X-Request-ID` header that also appears in the logs.

## Third-party services

| Service | Used for | Settings |
|---|---|---|
| Google | Sign-in | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` |
| Resend | Email in production | `RESEND_API_KEY`, `RESEND_FROM_EMAIL` |
| An SMTP server | Email elsewhere | `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USERNAME`, `MAIL_PASSWORD`, `MAIL_FROM` |

## Edge cases

| Situation | What happens |
|---|---|
| Google gives no family name | The account is created with an empty last name |
| The welcome email fails | The failure is logged; sign-in succeeds |
| The code is collected twice, or after 60 seconds | `invalid_login_code` |
| A refresh token is used twice | The second use gets `invalid_token` |
| A disabled user signs in or refreshes | `forbidden` |
| Signing in (password, Google or first verification) while waiting to be erased | The account is restored and `restored` is `true` in the sign-in answer, so an app can say so. It is `false` for every other sign-in, for an account an admin disabled and after the 30 days. Google keeps the flag with the tokens under the one-time code, so it is not in the redirect. `token/refresh` and `change-password` do not return it |
| A user with an empty last name edits it back to empty | Refused: a name cannot be blank |

## Known gaps

- No two-step login, for users or admins.
- There is no limit on wrong passwords per account, only per address.
- `register` shows whether an address already has an account.
- A sign-up code and a reset code share one send limit, so asking for both within 2 minutes sends one.
- Every signed-in request reads Redis; if Redis is down, no request is authenticated.
- Google sign-in and email delivery are tested with stand-ins, not against the real services by the
  automated tests.

## Status

Built and tested locally. Not deployed.
