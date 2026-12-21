# Verification Report

**Scope:** spec 014 (real pages), slices 014.1 and 014.2, uncommitted: `src/competitors/discovery.py`,
`src/competitors/pipes.py`, the competitors test conftest and `test_discovery.py`, and the docs that describe
them. The untracked spec 015 and its checklist entries are documents only and were not audited.
**Date:** 2026-12-21
**Blockers:** 0
**Major:** 0
**Minor:** 3
**Verdict:** PASS
**Not verified:** the new behaviour over HTTP through the running API and worker. The live check on
2026-12-21 ran discovery inside the dev container against the five real sites, which proved the code but
not the route, the queue message or the database write. The dev worker also needs
`docker compose restart worker` to load this code (G-41).

## Findings

| # | Severity | Location | Finding | Why it matters | Remediation |
|---|---|---|---|---|---|
| 1 | minor | `src/competitors/discovery.py`, `_answering_pages` | The made-up address is not asked for when `robots.txt` forbids it. A site whose `robots.txt` allows only a few named pages, and which answers every address, keeps its guessed paths | A single-page app with an unusual `robots.txt` is saved with up to four pages that are the same page again. Rare, since most such sites allow everything | Accept and record as a limit, or ask for a made-up path that an `Allow` line would cover |
| 2 | minor | the same function | A site that answers unknown addresses with 403 or 404 to bots, but renders `/pricing` on the client, is not caught | Same effect as 1. The check can only see a success status | Accept, as the spec's risk section says |
| 3 | minor | spec 014.2 | The 014.2 live check did not go through the HTTP route and worker, so the slice's "Check yourself" is only half done | A fault in the wiring between route, queue and discovery would not show | Do the check once after `docker compose restart worker` |

Known and not counted: findings 4 and 7 of the spec 013 report (scan clock, rate limit per address) and
G-151's saved pages from another domain, which stay until the next search (stated in the spec).

## Requirement map

| ID | Requirement | Test that proves it | Status |
|---|---|---|---|
| R-SIT-1 | A made-up address that answers success means only the home page is believed | `test_discover_site_that_answers_every_address_saves_only_its_home_page` | proven |
| R-SIT-2 | Also when the made-up address redirects to a page that answers | `test_discover_site_that_redirects_unknown_addresses_home_saves_only_home` | proven |
| R-SIT-3 | A site's own sitemap or `llms.txt` is still believed | `test_discover_site_that_answers_every_address_still_saves_what_it_lists` | proven |
| R-SIT-4 | A made-up address with no answer leaves the common paths judged as before | `test_discover_judges_common_paths_as_before_when_the_made_up_address_fails` | proven |
| R-SIT-5 | Only the competitor's host or a subdomain, ignoring `www.`, in every step | `test_own_pages_keeps_the_site_and_its_subdomains`, `test_own_pages_leaves_out_other_websites` (lookalikes, userinfo), `test_discover_saves_pages_of_the_site_and_its_subdomains_only` | proven |
| R-SIT-6 | Another domain is dropped before anything else is asked, so it is not contacted | the same discovery test records the hosts asked, and `test_discover_a_rebranded_sites_list_of_the_new_domain_is_not_saved` | proven |
| R-SIT-7 | A list of only another domain's pages falls through to the next step | `test_discover_sitemap_of_only_another_domain_falls_through_to_llms_txt`, `test_discover_listings_of_only_another_domain_fall_through_to_common_paths` | proven |
| AC-SIT-1 | Site that answers 200 everywhere saves its home page only | as R-SIT-1 | proven |
| AC-SIT-2 | The same site with a sitemap listing `/pricing` saves it too | as R-SIT-3 | proven |
| AC-SIT-3 | Only `/pricing` exists: home and `/pricing` saved | `test_discover_site_where_only_pricing_exists_saves_home_and_pricing` | proven |
| AC-SIT-4 | Redirect of every unknown address to home: home only | as R-SIT-2 | proven |
| AC-SIT-5 | Made-up address unanswered but `/pricing` answers: `/pricing` saved | as R-SIT-4 | proven |
| AC-SIT-6 | Sitemap with `www.`, a subdomain and another domain: first two kinds, no request to the other | `test_discover_saves_pages_of_the_site_and_its_subdomains_only` | proven |
| AC-SIT-7 | The address given with `www.` still accepts `docs.` and the bare domain | `test_own_pages_accepts_the_bare_domain_when_the_site_is_given_with_www`, `test_discover_accepts_pages_of_the_bare_domain_for_a_site_given_with_www` | proven |
| AC-SIT-8 | Only another domain's pages fall through to `llms.txt`, then the common paths | as R-SIT-7 | proven |
| extra | One different made-up address a search; none when `robots.txt` forbids it | `test_discover_asks_for_one_different_made_up_address_a_search`, `test_discover_does_not_ask_for_a_made_up_address_robots_txt_forbids` | proven (see finding 1) |

I read the diff and the test names and docstrings. I did not open every test body one by one. The ones I
looked at use a `httpx.MockTransport` site, real Postgres and Redis, and the autouse network block, so no
test I saw reaches an outside service.

## Diff review

- `own_pages` builds on `_bare_host`, which returns an empty host for an unparsable address, and an empty
  site makes the filter keep nothing. A competitor's `main_url` always carries a scheme (`_clean_url`), so
  that path is not hit in practice.
- `same_website` now shares `_bare_host`. Its behaviour is unchanged for valid addresses and it no longer
  raises on a malformed one.
- The made-up address is asked in the same concurrent batch as the other probes, so it costs one request,
  not a longer wait.
- OWASP touched: A10 (server-side requests). The made-up address is built from `base_url` and goes through
  the same safe client and robots check as every other probe. Another domain's pages are now never asked,
  which narrows the surface. No secret, no new route, no new input from the user.
- A search of changed and untracked files for keys, tokens and private keys found none.

## Commands run

```
venv/bin/pytest -q --no-header -p no:cacheprovider
1221 passed, 1 warning in 332.84s (0:05:32)

venv/bin/ruff check src tests
All checks passed!

venv/bin/ruff format --check src tests
299 files already formatted
```

`scripts/smoke.py` was not run: it needs the running app and a real token. The discovery code was run
against giga.ai, forethought.ai, usepylon.com, helply.com and usesupportiq.com on 2026-12-21: SupportIQ's
site gave one page, and the four competitors gave 10 each.
