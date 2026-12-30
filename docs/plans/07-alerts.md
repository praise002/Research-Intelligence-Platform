# Alerts

| | |
|---|---|
| **Status** | **Built, retrospective plan written 2026-11-29 for review. [Verified](../verification.md) once, fixes in progress, not committed, no real scan.** The model's judgement is tested only with stand-ins |
| **Source** | Spec [006](../specs/006-schedules-alerts.md) (R-SCH-4 to 6) |
| **Story** | [features/05-schedules-alerts.md](../features/05-schedules-alerts.md) |
| **Goal** | An important pricing, feature, news or social change reaches the user without waiting for the next report |
| **Depends on** | [06-schedules](06-schedules.md), [05-reports](05-reports.md) |
| **Not in this step** | The design's 5-minute alerts (dropped, D5); filtering, read state or deletion (G-76); alerts without reports (G-72) |

## How it works

1. Once every 24 hours, for each competitor with a report whose owner has an active schedule, a one-step `alert_scan` job is created in the room research leaves.
2. It reads saved pages, one news and two opinion searches and community posts, uncached.
3. Sources with an unchanged fingerprint are skipped; the rest pass the relevance check.
4. The cheap model compares up to 15 of them with the last report and earlier alerts.
5. Code accepts at most 5 changes that name a real source and are not exact repeats; links are stripped and domain names written so they do not link.
6. Each alert is saved and emailed once, with the same retries and sweep as reports.

## Decisions (made)

D5, D34, D40 to D43.

## Data model

| Table | Main columns |
|---|---|
| `alert` | `user_id`, `competitor_id`, `job_id`, `signal_type`, `content`, `source_url`, `email_pending`, `delivery_attempts`, `delivery_lease_until`, `delivered_at` |
| `scansource` | `competitor_id`, `url_hash`, `content_hash`, `seen_at` |

Migrations: `f8b4d2a6c9e1`, `b3f7c1e9d8a4`.

## Endpoints (`/api/v1/alerts`)

| Method | Path | What |
|---|---|---|
| GET | `` | Newest first, content cut to 120 characters |
| GET | `/{id}` | In full |

## Edge cases

| Case | Behaviour |
|---|---|
| Unchanged page | Not judged |
| No report yet | Not scanned |
| No usable sources | Job fails; tried again the next day |
| Relevance check unavailable | All changed sources are judged, so another company's news may alert |
| Page with a changing date | Counts as changed daily (G-69) |
| More than 5 changes | The rest are dropped for good (G-71) |

## Tasks

| # | Task | Slice | Built | Tests |
|---|---|---|---|---|
| T1 | Scan, comparison, email | 006.3 | Yes; **no real scan** (G-64) | `test_scan.py`, `test_changes.py`, `test_alert_delivery.py` |
| T2 | List and read | 006.4 | Yes; no real alert opened (G-75) | `tests/integration/alerts/` |
| T3 | Story | 006.5 | Yes | — |
| T4 | Real scan on a changed test page | — | **No** | — |
| T5 | Verify spec 006, fix, verify again, commit | — | **Verified once; not committed** | — |

## Review findings

| ID | Severity | Finding | Evidence |
|---|---|---|---|
| F-03 | Medium | A report built from cached pages overwrote scan memory, so one change could alert twice (reproduced by the verification). A fix is in the working tree; re-verify it | read |
| F-01 | High | After an address change, scans read the old site as the competitor's own ([02](02-competitors.md)) | read |
| — | Known | Alerts are not checked against their source by a second call (G-67); false and missed alerts are unmeasured; scans spend one-time Firecrawl credits (G-65) | known gaps |

## Open questions for the owner

- Run the real check (G-64) before committing? It spends credits and sends email.

## Change log

| Date | What changed |
|---|---|
| 2026-11-29 | Written from spec 006 and a read of the scan and alert code |
