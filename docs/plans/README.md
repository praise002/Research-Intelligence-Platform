# Feature plans

| | |
|---|---|
| **Status** | **Written 2026-11-29 for the owner's review.** Plans 00 to 07 describe what is built; 08 to 12 propose what is not; 13 lists what no spec covers |
| **Checked against** | `stabilise-001` at `12507a4` plus the uncommitted spec 006 work, which was being changed during the review (see [Changed during the review](#changed-during-the-review)) |
| **Format** | After SupportIQ's `docs/plans/` |
| **Authority** | These plans explain and review. [Specs](../specs/) remain the contract, [the checklist](../checklist.md) tracks progress, [FEATURE_PLAN](../FEATURE_PLAN.md) holds the stack and milestones. Nothing proposed here is approved |

Plans 00 to 07 were written **after** the code, so they record decisions rather than precede them.
The review was done by reading the code, running the tests and two offline probes. No real model,
search, email or hosting service was called. It is a review for planning, not a security audit.

## Items at a glance

| # | Plan | Spec | State | Biggest open point |
|---|---|---|---|---|
| 00 | [Foundation](00-foundation.md) | 001, 002 | Built | CI never run |
| 01 | [Accounts and profile](01-accounts.md) | 001, 002 | Built | Google email not checked as verified (F-04) |
| 02 | [Competitors and discovery](02-competitors.md) | 001-004 | Built | **Old site read after an address change (F-01)** |
| 03 | [Research pipeline](03-research-pipeline.md) | 003 | Built, run for real | Stale pages; quality unmeasured |
| 04 | [Research jobs](04-research-jobs.md) | 004 | Built, run locally | Real QStash untried; failures not stored |
| 05 | [Reports](05-reports.md) | 005 | Built, verified | No real email sent |
| 06 | [Schedules](06-schedules.md) | 006 | Built, verified once, **being fixed, not committed** | No real scheduled run |
| 07 | [Alerts](07-alerts.md) | 006 | Built, verified once, **being fixed, not committed** | No real scan |
| 08 | [Admin job logs](08-admin.md) | 007 | Proposed | Failure reason must be stored |
| 09 | [Observability and cost](09-observability-cost.md) | 007 | Partly built | Cost not stored |
| 10 | [Evaluation](10-evaluation.md) | 007 | Proposed | Golden set is empty |
| 11 | [Retention and data rights](11-data-rights.md) | 007 | Proposed | Nothing expires or exports |
| 12 | [CI and hosting](12-hosting.md) | 007 | Config only | Never deployed |
| 13 | [Backlog](13-backlog.md) | none | Unplanned | Accept or drop each |

Caching, AI reliability and source etiquette are inside 03. Run now is in 06.

## Review of what was built

**Overall:** the layering, ownership checks, safe fetching and repeat-safe job handling are
consistent across domains, and the tests pass. The weak side is proof against real services, and a
few behaviours that the tests do not cover.

### Findings

| ID | Severity | Finding | Plan | New in this review |
|---|---|---|---|---|
| F-01 | **High** | After a competitor's address changes, research and scans still read the old site as the competitor's own | [02](02-competitors.md) | yes |
| F-02 | Medium | Discovery of an unreachable site ends as `ready` with guessed paths | [02](02-competitors.md) | yes |
| F-03 | Medium | Week-old cached pages can reach reports. The repeat alerts this caused have a fix in the working tree | [03](03-research-pipeline.md) | yes |
| F-04 | Medium | Google `email_verified` and `google_id` are not checked | [01](01-accounts.md) | yes |
| F-05 | Medium | Spec 006 is uncommitted, and fixes made after its [verification](../verification.md) are not re-verified | [06](06-schedules.md), [07](07-alerts.md) | no |
| F-06 | Medium | "Trends over time" is promised, but reports never see earlier reports | [03](03-research-pipeline.md) | yes |
| F-07 | Medium | Job failure reasons and costs are not stored | [04](04-research-jobs.md) | partly (E-14) |
| F-08 | Medium | No ceiling on spending per user | [06](06-schedules.md) | partly (G-59) |
| F-09 | Medium | Production queue behaviour unproven; stuck jobs not swept | [04](04-research-jobs.md) | no |
| F-10 | Medium | 21 unused packages | [00](00-foundation.md) | partly |
| F-11 to F-19 | Low | Dead code, unused fields, same-provider backup, names not redacted, cookie and docs settings, disabled users' waiting work | each plan | mostly |

### Changed during the review

A spec 006 verification (2 major, 5 minor findings) was written while this review ran, and source files
changed after it. Seen in the working tree at 08:36 on 2026-11-29, **read only, not re-tested here**:

| Verification finding | In the working tree |
|---|---|
| 1. A very long source address breaks saving | Scan memory keyed on a hash; migration `b3f7c1e9d8a4` |
| 2. Research overwrites scan memory (part of F-03) | Research only adds missing fingerprints |
| 3. One bad schedule stops the tick | Failures are caught per schedule |
| 4. Bare domains stay in alert text | Domains are written so they do not link |
| 5. Settings have no lower bound | Minimum of 1 |
| 6. Missing tests | Not checked |
| 7. Stale row in `FEATURE_PLAN.md` | Updated |

### Suggested order

1. Decide F-01 and F-04; fix them as their own slices.
2. Make one real report, scheduled run and alert scan to your own address (G-01, G-54, G-64). It spends credits and sends email.
3. Finish the spec 006 fixes, verify again and commit.
4. Review plans 08 to 12, then update and approve spec 007.
5. Build 007.1 to 007.7 in checklist order, splitting 007.3.

## Decisions waiting for you

| Where | Question |
|---|---|
| [02](02-competitors.md) | Approve the discovery fixes; keep reports when a competitor is deleted? |
| [03](03-research-pipeline.md) | Freshness against search cost; build trends or drop the promise? |
| [05](05-reports.md) | Confirm G-06, G-07, G-08, G-18, G-25 |
| [06](06-schedules.md) | A competitor limit per user? |
| [08](08-admin.md) to [12](12-hosting.md) | The proposed decisions in each |
| [13](13-backlog.md) | Accept or drop each item |

## Verification

Run on 2026-11-29, **before** the late changes listed above.

| Check | Result |
|---|---|
| `venv/bin/pytest -q` | 787 passed in 93s |
| `bash scripts/lint.sh` | Ruff check and format check pass |
| Offline probe: ranking after an address change | Old-site pages kept (F-01) |
| Offline probe: discovery with every request failing | Four guessed paths returned (F-02) |
| Not checked | Real providers, email, QStash, Neon, Upstash, Vercel, CI, dependency vulnerabilities, migrations up and down |

Other findings are from reading the code and are marked "read" in their plan.

## Change log

| Date | What changed |
|---|---|
| 2026-11-29 | First version of all plans |
