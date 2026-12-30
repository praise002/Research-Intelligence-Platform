# Competitors and page discovery

**Last updated:** 2026-11-29
**Specs:** [001 Stabilise](../specs/001-stabilise.md) ·
[002 Conventions](../specs/002-conventions.md) ·
[003 Research pipeline](../specs/003-research-pipeline.md) (page ranking) ·
[004 Research jobs](../specs/004-research-jobs.md) (background discovery)

This document explains how a user keeps a list of competitors and how ARCIP picks the pages worth
watching on each one's website. The specs are the contract; this is the explanation.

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

Ada keeps losing deals to a rival, call it Brightdesk. Ada adds it by name and web address, typing
just `brightdesk.example`. ARCIP fills in the `https://` and saves it at once, marked as pending. In
the background it looks through the site's own list of pages, and a little later the competitor is
ready, with up to ten of them: the home page and pricing first, then product and feature pages, then
news and blog posts. The careers and privacy pages are not there.

A week later Ada tries to add "Brightdesk" again and is told they are already tracking it. When
Brightdesk moves to a new website, Ada edits the entry. ARCIP drops the old pages at once and finds the
new site's pages. Until she has a report about the new site, no change alerts are sent. If a search ever
fails, Ada can ask ARCIP to search again.

Their colleague Bola uses ARCIP too. Bola cannot see Ada's list, and if Bola guesses the ID of one
of Ada's competitors, ARCIP answers that there is no such thing.

When Ada requests research on Brightdesk, the saved pages are where it starts. If she asks a moment after adding it, before the pages are found, ARCIP says to try again shortly and uses none of her runs. "Run now" leaves such a competitor out. A scheduled run does not: nobody is there to ask again, so it runs, and its report opens with a warning that the pages were still being found.

## What it covers and leaves out

| Covered | Not covered |
|---|---|
| Add, list, view, rename, re-address and delete competitors | Sharing competitors between users or teams |
| Discovering and ranking up to ten pages when a competitor is added, and again on request | Rediscovering on a timer, or editing the page list by hand |
| Refusing addresses that are not public | Watching for changes (see [05](05-schedules-alerts.md)) |
| Discovery in the background, with its status (see also [03-research](03-research.md)) | Pages that are neither listed nor at a common path |

## How it works

### Adding a competitor

1. The address is tidied: spaces and a final slash are removed, and `https://` is added if no scheme
   is given.
2. It must resolve only to public addresses.
3. The competitor is added to one of the user's products (see the products in the profile), and the name must be new within that product. The same company can be added under two products, once under each, with its own pages, reports and alerts.
4. The competitor is saved with `discovery_status` `pending`, and the answer is sent.
5. A queued job (see [background jobs](03-research.md#background-jobs)) finds the pages, within
   `DISCOVERY_TIMEOUT_SECONDS` (120) for the whole search, and saves them together with the status
   `ready`.

| `discovery_status` | Meaning |
|---|---|
| `pending` | Waiting for a worker |
| `discovering` | Pages are being looked for |
| `ready` | The pages are saved |
| `failed` | The job could not be queued, or failed `JOB_STEP_ATTEMPTS` (3) times |

### Discovery

Three steps are tried in order. Each runs only if the one before found nothing usable
([discovery.py](../../src/competitors/discovery.py)).

| Step | Source |
|---|---|
| 1 | The site's sitemaps, found through `robots.txt` and common locations |
| 2 | The site's `llms.txt`: Markdown links, relative links and bare addresses, from its first 500,000 bytes |
| 3 | The home page and four guessed paths (`/pricing`, `/features`, `/blog`, `/about`), kept only if they answer. First a made-up address is asked for: a site that answers that too answers everything, so only its home page is kept |

Step 3 also runs beside step 1 or 2, so that a page a large site's sitemap missed is still found. The
pages it finds join the listed ones and are ranked with them. When it finds no listing at all, its
pages stand alone, and a later search does not replace saved pages with them.

### Choosing the ten pages

Only pages on the competitor's own website are kept: its host or a subdomain, ignoring `www.`. A page
of another domain, such as a new owner's, is dropped before anything is asked of it. The rest are
ranked by their address ([pipes.py](../../src/competitors/pipes.py)), using word lists in
[constants.py](../../src/competitors/constants.py). No model is involved.

| Order | Pages |
|---|---|
| 1 | Home page and pricing |
| 2 | Product, features, platform and solutions |
| 3 | Changelog, releases, news, press and blog |
| 4 | Everything else |

- Careers, jobs, contact, login, sign-up and legal pages are left out.
- Within a group, shallow pages come before deep ones.
- English comes first: sitemaps filed under another language are not read, and pages in other
  languages rank after all English ones.
- An English regional copy such as `/en-gb/pricing` counts as the same page as `/pricing`, and the
  plain one is preferred.
- Repeats that differ only by a final slash or `#` part count once.

## Data model

Defined in [models.py](../../src/competitors/models.py).

| Table | Fields |
|---|---|
| `Competitor` | `id`, `user_id`, `name` (up to 50 characters), `main_url`, `discovery_status`, `discovery_attempts`, `created_at`, and the product it belongs to. A product cannot have two with the same name. A competitor keeps its product for good |
| `CompetitorSource` | `id`, `competitor_id`, `url`, `source_type`, `last_scraped_at`, `created_at` |

`source_type` can be `website`, `social`, `news` or `review`; discovery records `website`.
`last_scraped_at` is not filled in yet. `discovery_run` numbers the searches, so a queued message of an earlier one changes nothing; `website_changed_at` holds back change alerts until newer research has a report. Deleting a competitor deletes its pages and other records
that depend on it.

## Service layer

| Part | Role |
|---|---|
| [CompetitorService](../../src/competitors/service.py) | The rules: ownership, unique names, safe addresses, saving |
| [CompetitorRepository and CompetitorSourceRepository](../../src/competitors/repository.py) | Database access |
| [SiteDiscovery](../../src/competitors/discovery.py) | Finds pages |
| [dependencies.py](../../src/competitors/dependencies.py) | Loads a competitor only for its owner |

## API reference

All routes need an access token (see [01-identity](01-identity.md)), sent as
`Authorization: Bearer <token>`.

| Method and path | Body or query | Returns |
|---|---|---|
| `GET /api/v1/competitors` | `limit` (1 to 100, default 20), `offset` | A page of competitors, oldest first, with `meta` giving `total`, `limit` and `offset` |
| `POST /api/v1/competitors` | `product_id`, `name`, `main_url` | 201 with the competitor, `discovery_status` and an empty `sources` |
| `GET /api/v1/competitors/{competitor_id}` | | The competitor with `discovery_status` and `sources` |
| `PATCH /api/v1/competitors/{competitor_id}` | `name` and/or `main_url` | The updated competitor. A `main_url` on another website (the host, ignoring `www.`) drops the saved pages and the scans' memory, and queues a new search |
| `POST /api/v1/competitors/{competitor_id}/discover` | | 202 with the competitor, `discovery_status` `pending`. Searches again; the saved pages stay until a search lists pages, then are replaced. At most 5 a minute per address |
| `DELETE /api/v1/competitors/{competitor_id}` | | 204, no body |

The list does not include pages; view one competitor to see them.

| `err_code` | Status | Meaning |
|---|---|---|
| `not_found` | 404 | No such competitor, or it belongs to someone else |
| `competitor_already_exists` | 409 | This user already has that name |
| `competitor_limit_reached` | 409 | The plan's cap is reached: 3 free, 15 paid (spec 011) |
| `discovery_in_progress` | 409 | A search is running; after 15 minutes it is taken to be lost |
| `competitor_not_ready` | 409 | Research was requested while the pages are still being found (`pending` or `discovering`, under 15 minutes). No run is used. Ask again when the status is `ready` |
| `unsafe_url` | 422 | The address is not a public website, or cannot be resolved |
| `validation_error` | 422 | A field is missing, blank, null or malformed |

## Security

- Every address given by a user or listed by a site is checked: private, loopback and link-local
  targets are refused, also after redirects
  ([safe_http.py](../../src/providers/safe_http.py)).
- Another user's competitor is reported as not found, so IDs cannot be probed.
- A unique rule in the database stops two same-named competitors in one product even when two requests arrive
  together.
- Discovery is limited in time, in redirects and in the number of pages read.

## Third-party services

None. Discovery contacts only the competitor's own website and the addresses it points to. It costs
nothing.

## Edge cases

| Situation | What happens |
|---|---|
| The site has no sitemap or `llms.txt` | The home page and those guessed paths that answer are saved |
| The site does not answer | The attempt fails and is tried again; after 3, `failed` |
| The site answers every address (a one-page app) | Only its home page is saved from step 3; pages its own sitemap or `llms.txt` lists are still believed |
| `robots.txt` forbids a page | It is not saved. If it forbids every page, `failed` at once |
| The site is slow | Pages found before the time limit are kept; with none, the home page and guessed paths are checked |
| A listed page points to a private address | It is dropped and the next best takes its place |
| Only excluded pages are listed | The next step is tried |
| Names differing only in capital letters | Both are accepted |
| The queue is down when a competitor is added | It is saved, with discovery `failed` |
| The same discovery message arrives twice | The pages are saved once |

## Known gaps

- **A company with pages on a second domain** (docs on `example.io` for `example.com`) loses those pages.
- **Large sites.** A very large site may still be read only in part. The home page and the four
  common paths are now always checked, so a missed pricing page is found, but a page with an
  unusual address can still be missed.
- **A failed search** leaves a competitor with no saved pages. Research is still allowed, and its report opens with a warning that the competitor's own pages were not found.
- **Research already running** when the website changes can still finish with the old site's content.
- Ranking relies on English words in addresses.

## Status

Built and tested, and checked against the local app. Not deployed. Competitors saved before page
ranking was added keep their old pages until deleted and added again.
