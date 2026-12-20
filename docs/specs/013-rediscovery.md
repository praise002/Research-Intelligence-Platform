# Spec 013: Finding a competitor's pages again

**Status:** Approved (2026-12-20)
**Depends on:** spec 004

## Goal

A user never gets research about an old website, and can tell when a site's pages were not found and
ask again.

## Out of scope

Adding or removing single pages by hand; rediscovering on a timer; merging names that differ only in
capitals (G-87).

## Requirements

### When a site cannot be reached

| ID | Requirement |
|---|---|
| R-DIS-1 | When the sitemaps and `llms.txt` give nothing, the home page is requested. No answer, a 429 or a 5xx counts as a failed attempt, tried up to 3 times, then `failed` |
| R-DIS-2 | If the home page answers, it is saved, plus those of the four guessed paths that answer with success. A page that does not exist is never saved |
| R-DIS-12 | A page that the site's `robots.txt` forbids to `CRAWLER_USER_AGENT` is never saved or requested by discovery, whichever step found it. If that leaves nothing, the attempt ends `failed` without retrying |
| R-DIS-13 | `llms.txt` links written in Markdown, `[name](address)`, and relative ones are read as well as bare addresses; only the first 500,000 bytes are read |
| R-DIS-14 | Whatever the sitemaps list, the home page and the four guessed paths are also checked. Those that answer and that `robots.txt` allows join the ranking, so a large site's pricing page cannot be missed because its sitemap was read only in part |

### Asking again

| ID | Requirement |
|---|---|
| R-DIS-3 | `POST /api/v1/competitors/{id}/discover` queues a new search and answers 202 with `discovery_status` `pending` |
| R-DIS-4 | It is refused with 409 `discovery_in_progress` while a search is `pending` or `discovering`, unless that search was requested more than 15 minutes ago |
| R-DIS-5 | Old pages stay until the new search succeeds, and are then replaced. A failed search keeps them |
| R-DIS-6 | A search that reaches only the guessed paths never replaces pages already saved; it ends `ready` with the old pages |
| R-DIS-7 | It is limited per minute, is recorded in the user's audit log, and answers 404 for another user's competitor |

### Changing the address

| ID | Requirement |
|---|---|
| R-DIS-8 | When an edit changes the website (the host, ignoring `www.` and `http`/`https`), the old pages and the alert scan's memory are deleted at once, and a new search is queued |
| R-DIS-9 | An edit that keeps the host leaves the pages alone |
| R-DIS-10 | After such a change, no alert scan runs for the competitor until research requested after the change has saved a report |
| R-DIS-11 | A search started before the latest one saves nothing and changes no status |

Earlier reports and alerts are kept as history.

## Acceptance criteria

| ID | Criterion |
|---|---|
| AC-DIS-1 | Adding a competitor whose site does not answer ends `failed` with no pages |
| AC-DIS-2 | With no sitemap or `llms.txt`, only the home page and the guessed paths that answer are saved |
| AC-DIS-3 | A `failed` competitor whose site is back becomes `ready` after `POST .../discover` |
| AC-DIS-4 | A second request during a search gets 409; after 15 minutes it is accepted |
| AC-DIS-5 | A rediscovery that fails, or reaches only guesses, leaves the old pages unchanged |
| AC-DIS-6 | Another user's competitor gets 404; too many requests get 429 |
| AC-DIS-7 | Changing the host removes the old pages before the response is sent, and research requested right after reads none of them |
| AC-DIS-8 | A search of the old address that finishes after the change saves nothing |
| AC-DIS-9 | No scan is started after a host change until a newer report exists |
| AC-DIS-10 | A page forbidden by `robots.txt` is not saved or requested; a site forbidding everything ends `failed` after one attempt |
| AC-DIS-11 | Markdown and relative `llms.txt` links are saved, and a file over 500,000 bytes is read only to that point |
| AC-DIS-12 | A site whose sitemap lists only unrelated pages, with `/pricing` answering, saves `/pricing` among its pages |

## Plan

| Slice | Content | Criteria |
|---|---|---|
| 013.1 | Check the home page and guessed paths before saving, obeying `robots.txt` | AC-DIS-1, 2, 10 |
| 013.2 | The route, the run number and replacing pages | AC-DIS-3 to 6 |
| 013.3 | Address changes | AC-DIS-7 to 9 |
| 013.4 | Read Markdown and relative `llms.txt` links, with a size limit | AC-DIS-11 |
| 013.5 | Always check the well-known pages, not only when listings give nothing | AC-DIS-12 |

Migrations add to `competitor`: a search number and when it was requested (013.2), and when the
website last changed (013.3). The queue message carries the search number, which also makes its
deduplication ID new each time. A message queued before this change counts as search 0.

## Risks

- A site that blocks automated requests to its home page with a 403 counts as reached, but may end
  with the home page alone.
- Research already running when the address changes can still finish with the old site's content.
- Competitors already saved with made-up pages keep them until the user asks again.
