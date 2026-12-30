# Accounts and profile

| | |
|---|---|
| **Status** | **Built, retrospective plan written 2026-11-29 for review.** Not deployed |
| **Source** | Specs [001](../specs/001-stabilise.md), [002](../specs/002-conventions.md); `DESIGN_SPEC.md` Auth and Profile |
| **Story** | [features/01-identity.md](../features/01-identity.md) |
| **Goal** | A user signs in with Google, keeps a session safely and edits their profile |
| **Depends on** | [00-foundation](00-foundation.md) |
| **Not in this step** | Password sign-in, other providers, account deletion and export ([11](11-data-rights.md)), roles beyond the unused `admin` ([08](08-admin.md)) |

## How it works

1. `GET /auth/google` redirects to Google. The callback matches the user **by email**, or registers one, and sends a welcome email (best effort).
2. The browser is redirected to `FRONTEND_CALLBACK_URL` with a one-time code (60 seconds, single use). No token appears in a URL.
3. `POST /auth/token/exchange` trades the code for an access token (60 minutes, stateless) and a refresh token (7 days, its ID listed in Redis).
4. Refresh rotates the pair: the user is reloaded, and only the request that removes the old ID gets new tokens.
5. Logout removes one ID, or all of them.

## Decisions (made)

| # | Decision | Why |
|---|---|---|
| A1 | Google is the only provider; an email registered another way is refused | One identity per email |
| A2 | Access tokens are not checked in Redis | No lookup per request. After logout an access token still works for up to 60 minutes |
| A3 | Auth routes are limited to 20 a minute per client address; the forwarded address is trusted only on Vercel | Shared across serverless instances |

## Data model

| Table | Main columns |
|---|---|
| `user` | `email` (unique), `google_id` (unique), `auth_provider`, `first_name`, `last_name`, `company`, `is_active`, `role` (`user`, `admin`), `plan` |
| Redis | `user_sessions:{id}` (refresh token IDs), `login_code:{code}`, `rate_limit:auth:{address}` |

## Endpoints (`/api/v1`)

| Method | Path | Auth | Limited |
|---|---|---|---|
| GET | `/auth/google` | none | yes |
| GET | `/auth/google/callback` | none | yes |
| POST | `/auth/token/exchange` | code | yes |
| POST | `/auth/token/refresh` | refresh token | yes |
| POST | `/auth/logout` | refresh token | no |
| POST | `/auth/logout/all` | access token | no |
| GET, PATCH | `/profile` | access token | no |

## Edge cases

| Case | Behaviour |
|---|---|
| No family name | Stored empty; sign-up succeeds |
| Welcome email fails | Logged; sign-in succeeds |
| Refresh token reused, or used twice at once | One succeeds, the rest get 401 |
| Disabled user | Refused at sign-in, refresh and every request |

## Tasks

| # | Task | Slice | Built | Tests |
|---|---|---|---|---|
| T1 | Sign-up, welcome email, token lifetimes, one-time code | 001.5 | Yes | `tests/integration/auth/` |
| T2 | Layering and envelopes | 002.3 | Yes | `tests/integration/profile/` |
| T3 | Real Google sign-in checked by hand | 001.5 | **Not recorded** | — |

## Review findings

| ID | Severity | Finding | Evidence |
|---|---|---|---|
| F-04 | Medium | Google's `email_verified` is never checked, and a returning user is matched by email alone: the stored `google_id` is not compared with the new `sub`. Recommended: refuse unverified emails and match on `google_id` | read, `src/auth/service.py` `sign_in_with_google` |
| F-12 | Low | The OAuth session cookie is not marked HTTPS-only, and `/api/v1/docs` is public in every environment | read, `src/middleware.py`, `src/main.py` |
| — | Low | `user.plan` is stored and returned, but nothing depends on it | read |

## Open questions for the owner

- Fix F-04 before hosting? (Recommended: yes.)
- Keep API docs public in production?

## Change log

| Date | What changed |
|---|---|
| 2026-11-29 | Written from the specs and a read of the auth and profile code |
