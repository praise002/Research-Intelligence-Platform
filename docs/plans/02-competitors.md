# Competitors and page discovery

| | |
|---|---|
| **Status** | **Built, retrospective plan written 2026-11-29 for review.** Not deployed. **One high finding (F-01)** |
| **Source** | Specs [001](../specs/001-stabilise.md), [002](../specs/002-conventions.md), [003](../specs/003-research-pipeline.md) (R-PIP-12), [004](../specs/004-research-jobs.md) (R-JOB-7) |
| **Story** | [features/02-competitors.md](../features/02-competitors.md) |
| **Goal** | A user lists the companies to watch; the platform finds each one's most useful pages |
| **Depends on** | [04-research-jobs](04-research-jobs.md) for the queue |
| **Not in this step** | Suggesting competitors, rediscovery on request, editing the saved pages |

## How it works

1. `POST /competitors` checks that the address is public, saves the competitor and queues discovery.
2. The job walks the sitemaps (through the safe HTTP transport), else `llms.txt`, else guesses `/pricing`, `/features`, `/blog`, `/about`. The whole search has 120 seconds.
3. Pages are ranked by address: home and pricing, then product, then news and blog, then the rest. Careers, contact, login and legal pages are left out. English comes first. At most 10 are saved.
4. `discovery_status` moves `pending` → `discovering` → `ready` or `failed`.

## Decisions (made)

D21 (English first), D29 (discovery status), D26 (research starts from up to 5 saved pages, trusted as the competitor's own).

## Data model

| Table | Main columns |
|---|---|
| `competitor` | `user_id`, `name` (unique per user), `main_url`, `discovery_status`, `discovery_attempts` |
| `competitorsource` | `competitor_id`, `url`, `source_type`, `last_scraped_at` |

Deleting a competitor removes its pages, jobs, reports, ratings, alerts and scan memory.

## Endpoints (`/api/v1/competitors`)

| Method | Path | What |
|---|---|---|
| GET | `` | List, oldest first, paginated |
| POST | `` | Add; returns at once |
| GET | `/{id}` | With its pages |
| PATCH | `/{id}` | Name or address. Pages are **not** rediscovered |
| DELETE | `/{id}` | Remove it and everything under it |

## Edge cases

| Case | Behaviour |
|---|---|
| Private or loopback address | 422 |
| Same name twice, also at once | 409 |
| Another user's competitor | 404 |
| Discovery cannot be queued | Kept, marked `failed` |
| Research requested during discovery | Runs without saved pages (G-40) |

## Tasks

| # | Task | Slice | Built | Tests |
|---|---|---|---|---|
| T1 | CRUD, uniqueness, safe addresses | 001.3, 002.2 | Yes | `tests/integration/competitors/test_competitors.py` |
| T2 | Page ranking | 003.3 | Yes | `.../test_discovery.py` |
| T3 | Discovery as a job | 004.4 | Yes | `.../test_discovery_job.py` |

## Review findings

| ID | Severity | Finding | Evidence |
|---|---|---|---|
| F-01 | **High** | **After `main_url` changes, research still reads the old site's pages as the competitor's own.** Pages are not rediscovered or removed, ranking does not filter by host, and saved pages skip the relevance check. A corrected typo or a rebrand puts the wrong company in reports and alerts | run (ranking keeps old-host pages); read (`research/pipes.py`, `agent/nodes.py` `_relevant`) |
| F-02 | Medium | **An unreachable site ends as `ready`** with four guessed paths. `discover` always returns something, so `SourceDiscoveryFailed` cannot happen in normal use and `failed` mostly means "could not be queued" | run (offline, every request failing) |
| F-13 | Low | `last_scraped_at` is returned by the API and never set | read |
| F-14 | Low | Names are unique case-sensitively: "Grey" and "grey" are two competitors | read |
| — | Known | `llms.txt` links written as Markdown are not read; a failed discovery cannot be retried (G-40) | checklist 002.7 |

## Proposed fixes (need approval)

| # | Fix | Size |
|---|---|---|
| P1 | When `main_url`'s host changes: delete the saved pages, set `pending`, queue discovery, and clear scan memory | small |
| P2 | Save guessed paths only if they answer; if the home page cannot be reached, mark `failed` | small |
| P3 | `POST /competitors/{id}/discover` to retry | small |

## Open questions for the owner

- Approve P1 to P3? (Recommended: P1 before any scheduled run is relied on.)
- Should deleting a competitor delete its reports? Today it does ([11](11-data-rights.md)).

## Change log

| Date | What changed |
|---|---|
| 2026-11-29 | Written from the specs, a read of the code and two offline probes |
