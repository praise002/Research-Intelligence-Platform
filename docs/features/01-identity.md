# Identity: sign-in, tokens and profile

**Last updated:** 2026-11-28
**Specs:** [001 Stabilise](../specs/001-stabilise.md) ·
[002 Conventions](../specs/002-conventions.md)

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

When Tunde, a developer on the team, needs to disable a departed colleague, they mark that account
inactive in the database. The colleague's next request is refused. There is no admin screen for this.

## What it covers and leaves out

| Covered | Not covered |
|---|---|
| Sign-up and sign-in with Google | Email and password sign-in |
| Access and refresh tokens, sign-out on one or all devices | Other sign-in providers |
| A welcome email | Email verification codes, password reset |
| Reading and editing the profile | Changing the email address, deleting the account or exporting data (spec 007, not built) |
| A rate limit on sign-in routes | Admin screens and admin routes (spec 007, not built) |

## How it works

### Signing in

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

### Tokens

Both are signed JSON Web Tokens carrying the user's ID, email and role.

| Token | Lasts | Setting | Checked against |
|---|---|---|---|
| Access | 60 minutes | `ACCESS_TOKEN_EXPIRY` | Its signature, then the user in the database |
| Refresh | 7 days | `REFRESH_TOKEN_EXPIRY` | Its signature, and the list of active sessions in Redis |

Refreshing replaces the refresh token: each one works once. The user is read again from the database,
so a disabled account is refused and a changed role takes effect. If two requests try to use the same
refresh token, only one gets a new pair.

### Signing out

- **This device:** the app sends its refresh token, which is removed from the active sessions.
- **Everywhere:** the app sends its access token, and all of the user's sessions are removed.

Access tokens are not looked up in Redis, so signing out does not cancel one that has already been
issued.

### Profile

A user reads and edits their own profile only. Only the fields sent are changed. Names cannot be
blank or null; the company name can be cleared by sending null.

## Data model

The `User` table ([models.py](../../src/auth/models.py)):

| Field | Notes |
|---|---|
| `id` | Random UUID |
| `first_name`, `last_name` | Up to 50 characters; the last name may be empty |
| `company` | Optional, editable |
| `email` | Unique, not editable |
| `google_id`, `auth_provider` | Set at sign-up |
| `is_active` | False blocks the account |
| `role` | `user` or `admin` ([enums.py](../../src/auth/enums.py)); no route uses `admin` yet |
| `plan` | `free` or `paid`; shown on the profile, not yet used |
| `created_at`, `updated_at` | Set by the database |

Redis holds:

| Key | Holds | Expires |
|---|---|---|
| `user_sessions:<user id>` | IDs of the user's active refresh tokens | 7 days after the latest token |
| `login_code:<code>` | A token pair waiting to be collected | 60 seconds |
| `rate_limit:auth:<address>` | Request count | 60 seconds |

## Service layer

| Part | Role |
|---|---|
| [AuthService](../../src/auth/service.py) | Google sign-in, token pairs, refresh and sign-out rules |
| [AuthRepository](../../src/auth/repository.py) | Reads and creates users |
| [RedisService](../../src/auth/redis.py) | Active sessions and one-time codes |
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
| `POST /api/v1/auth/token/exchange` | `{"code": "..."}` | Returns `access` and `refresh` |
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
| `google_auth_failed` | 401 | Google sign-in did not complete |
| `invalid_login_code` | 401 | Unknown, expired or used code |
| `forbidden` | 403 | The account is disabled |
| `not_found` | 404 | Profile not found |
| `validation_error` | 422 | A field is wrong |
| `rate_limit_exceeded` | 429 | Too many requests |

## Security

- Tokens are signed with `JWT_SECRET` using `JWT_ALGORITHM`.
- `SECRET_KEY` signs the short-lived cookie that protects the Google sign-in round trip.
- Sign-in, callback, exchange and refresh share a limit of `AUTH_RATE_LIMIT_PER_MINUTE` (20) per
  client address ([rate_limit.py](../../src/rate_limit.py)). Sign-out is not limited.
- An account that was not created through Google cannot be taken over by signing in with Google using
  the same address: the attempt is refused.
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
| A disabled user signs in, refreshes or calls the API | `forbidden` |
| A user with an empty last name edits it back to empty | Refused: a name cannot be blank |

## Known gaps

- Google's `email_verified` flag is not checked.
- Two first sign-ins by the same person at the same moment can end in a server error for one of them.
- A failed Google sign-in answers the browser with raw error JSON instead of returning to the app.
- Signing out does not cancel access tokens already issued (up to 60 minutes).
- Password hashing and a role check exist in the code, but nothing uses them yet.
- Google sign-in and email delivery are tested with stand-ins, not against the real services by the
  automated tests.

## Status

Built and tested locally. Not deployed.
