# Spec 011: Plan limits

**Status:** Approved (2026-12-19)
**Depends on:** specs 004 and 010

## Goal

Bound what one account can spend on search and models.

## Out of scope

Billing and payment; a money limit on the whole app or on one user; limits on scheduled runs other
than through the competitor cap; spotting one person with several accounts.

## Limits

| Plan | Competitors | Manual research runs a day | Settings |
|---|---|---|---|
| free | 3 | 5 | `FREE_COMPETITORS`, `FREE_RUNS_PER_DAY` |
| paid | 15 | 30 | `PAID_COMPETITORS`, `PAID_RUNS_PER_DAY` |

The run settings replace `ON_DEMAND_JOBS_PER_DAY`. The numbers are starting points, to be revisited
once real costs are known.

## Routes

| Route | Does |
|---|---|
| `GET /api/v1/profile/usage` | The signed-in user's plan, competitors used and allowed, runs used and remaining, and when the count resets |
| `PUT /api/v1/admin/users/{id}/plan` | Body `plan`. Superusers only |
| `POST /api/v1/admin/users/{id}/reset-runs` | Sets the user's run count to zero. Superusers only |

## Requirements

| ID | Requirement |
|---|---|
| R-LIM-1 | Adding a competitor beyond the plan's cap is refused (409), also when requests arrive together |
| R-LIM-2 | An account already over its cap keeps its competitors, and they are still researched. It cannot add more |
| R-LIM-3 | The daily run limit follows the plan at the time of the request. A day is still 24 hours from the first run (D27) |
| R-LIM-4 | A run whose job could not be queued is not counted |
| R-LIM-5 | If usage cannot be read, `GET /profile/usage` fails; it never reports a full allowance |
| R-LIM-6 | A plan change and a reset each write one admin audit row. Setting the plan the user already has answers 409 |

## Acceptance criteria

| ID | Criterion |
|---|---|
| AC-LIM-1 | A free user can add 3 competitors and not a 4th; after a change to paid they can |
| AC-LIM-2 | Two simultaneous additions at one below the cap add exactly one |
| AC-LIM-3 | A user moved to free with 10 competitors keeps all 10 |
| AC-LIM-4 | The 6th manual run of a free user is 429; a paid user's is accepted |
| AC-LIM-5 | A run that could not be queued leaves the count unchanged |
| AC-LIM-6 | The usage route matches the competitors and runs used |
| AC-LIM-7 | After a reset the user can run again |

## Slices

1. **011.1** Competitor cap (R-LIM-1, 2)
2. **011.2** Run limit per plan and refunds (R-LIM-3, 4)
3. **011.3** Usage route (R-LIM-5)
4. **011.4** Admin plan and reset routes (R-LIM-6)

Closes known gap G-59 as far as competitors go, and G-66.
