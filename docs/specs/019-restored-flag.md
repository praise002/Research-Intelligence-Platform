# Spec 019: Telling the app an account was restored

**Status:** Approved (2026-12-25).
**Depends on:** spec 007 (data rights, R-OPS-7), spec 008 (password sign-in)

## Goal

When signing in restores an account that was waiting to be erased, the sign-in answer says so, so a
client can tell the person that the account is back and that its schedule is paused.

## Why

Signing in within the grace period silently restores the account and pauses its schedule. The person
gets no sign of either, and a frontend cannot tell a restore from an ordinary sign-in.

## Out of scope

- Any change to when or how an account is restored.
- A flag on `GET /profile`, `token/refresh` or `change-password`: a restore happens only at sign-in.
- Admin sign-in (admins are not restored this way).
- A new email or audit action; `privacy.account_restored` already exists.

## Requirements

| ID | Requirement |
|---|---|
| R-RST-1 | A new `SignInData` response (the token pair plus `restored: bool`, default `false`) is returned by `POST /auth/login`, `POST /auth/verify-email` and `POST /auth/token/exchange`. `token/refresh` and `change-password` keep `TokenPairData` |
| R-RST-2 | `restored` is `true` only when this sign-in cleared a pending deletion (the account was waiting to be erased, inside the grace period, and was not disabled by an admin). In every other case it is `false` |
| R-RST-3 | For Google sign-in the flag is decided in the callback and kept with the tokens under the one-time code, so `token/exchange` returns it. It does not appear in the redirect URL |
| R-RST-4 | The flag is returned once: the one-time code is consumed as before, and nothing stores the flag after the answer |
| R-RST-5 | The tokens, status codes and error codes of these routes do not change; the extra field is additive |
| R-RST-6 | Admin sign-in and every other route keep their current responses |

## Acceptance criteria

| ID | Criterion |
|---|---|
| AC-RST-1 | Password login of an account with a pending deletion inside the grace period returns `restored: true` and the account is active again |
| AC-RST-2 | Password login of a normal account returns `restored: false` |
| AC-RST-3 | Login of an account whose grace period ended, or that an admin disabled, is refused as before and returns no tokens |
| AC-RST-4 | Google sign-in of an account with a pending deletion: the callback redirect carries no `restored` value, and `token/exchange` of its code returns `restored: true` |
| AC-RST-5 | Google sign-in of a normal or new account: `token/exchange` returns `restored: false` |
| AC-RST-6 | `verify-email` returns `restored: false` for an ordinary verification, and `true` when it cleared a deletion requested before the address was verified |
| AC-RST-7 | A second `token/exchange` of the same code is refused as before |
| AC-RST-8 | `token/refresh`, `change-password` and `/admin/auth/login` responses have no `restored` field |
| AC-RST-9 | The OpenAPI schema for the three sign-in routes shows `restored` |

## Docs to update

`docs/features/` story for accounts and data rights (sign-in and restore), `docs/REFACTOR_TODO.md`
(a decision), `docs/checklist.md`; and in the frontend repository the `F1-auth.md` contract table
and a restore notice (F1.7 or F5).
