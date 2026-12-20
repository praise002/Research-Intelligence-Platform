# Verification Report

**Scope:** spec 013 (finding a competitor's pages again), slices 013.1 to 013.5, all uncommitted: 28 changed
files and 6 new ones
**Date:** 2026-12-20
**Blockers:** 0
**Major:** 1
**Minor:** 7
**Verdict:** PASS
**Not verified:** the new route and the address change over HTTP against the running app (it is on
`:8020` and already lists `/competitors/{id}/discover`, but trying it needs a real user's token, writes
to the development database and fetches a live website; the two new migrations may not be applied
there); a real site's `robots.txt`, `llms.txt` and sitemap; a real queue (QStash); `pip-audit` (not
installed); the `Check yourself` steps of 013.1 to 013.5.

## Findings

| # | Severity | Location | Finding | Why it matters | Remediation |
|---|---|---|---|---|---|
| 1 | major | `migrations/versions/` `2026-06-26_5bf881552f4e`, `2026-11-28_a7c3e91d4b20`, `2026-11-28_b81f4c2a9d37`, `2026-11-28_d93e0b6c4a12`, `2026-12-19_d1f3b5a7c9e2` | Five merged migrations were reformatted by `ruff format` and `ruff check --fix` run over `migrations/` during 013.2 and 013.3. The first has a 410-line diff. A comparison of their syntax trees shows no change to the code, only quotes, wrapping and trailing spaces in one docstring | The project rule is that merged migrations are never edited (A08, append-only). History now differs from what was applied elsewhere, and the diff hides the real change | `git checkout -- migrations/versions/2026-06-26_5bf881552f4e_add_models_tables.py migrations/versions/2026-11-28_a7c3e91d4b20_unique_competitor_name_per_user.py migrations/versions/2026-11-28_b81f4c2a9d37_store_timestamps_with_time_zone.py migrations/versions/2026-11-28_d93e0b6c4a12_drop_user_is_admin.py migrations/versions/2026-12-19_d1f3b5a7c9e2_add_integer_keys.py`, and run ruff on `src tests` only. Not done here: this run only reports |
| 2 | minor | `tests/integration/competitors/test_discovery.py` | R-DIS-12 says a forbidden page is never saved "whichever step found it". Tests cover the sitemap step and the guessed paths, but none has `llms.txt` list a forbidden page | A change to the `llms.txt` path could start saving forbidden pages unnoticed | Add one test: `llms.txt` lists `/pricing`, `robots.txt` forbids it, and it is not returned or requested |
| 3 | minor | `tests/integration/competitors/test_address_change.py::test_change_of_website_drops_the_old_pages_before_answering` | AC-DIS-7 says research requested right after a change "reads none of" the old pages. The test proves the repository call research uses (`list_all_with_sources`) returns no pages, not a research request | The link between the two is by reading the code, not by a test | Start research through the API after the change and assert the run's saved pages are empty |
| 4 | minor | `tests/integration/competitors/test_address_change.py` (AC-DIS-9) | The scan hold is proven on `JobRepository.list_due_for_scan`, not through the scheduler's `_start_due_scans`. The comparison is a job's database `created_at` against `website_changed_at` from the application clock, so a small clock difference could misplace a job created in the same moment as the edit | Hard to hit, and the effect is one scan starting or waiting one tick early or late | Set `website_changed_at` with the database clock, or accept and record it |
| 5 | minor | `src/competitors/service.py` `update_competitor` | Whether the website moved is decided before the row is locked, from the address the request loaded. Two edits at once could compare against a stale address, and the second might not be seen as a move | Rare: a user editing the same competitor twice at the same moment | Lock first, then compare |
| 6 | minor | `src/competitors/discovery.py` `_exists` | A site that answers 200 to every path (a "soft 404") saves four guessed pages that do not exist. The spec asks only for a success answer | The old behaviour, now limited to such sites. Research reads, finds nothing and moves on | Record as a limit; compare each guessed page with the home page if it matters |
| 7 | minor | `src/competitors/router.py` `/discover` | The rate limit counts per client address, not per user, and refused (409) requests count. Users behind one address share 5 a minute | Consistent with the sign-in routes; a shared office address could be limited together | Accept, or key it on the user |
| 8 | minor | `docs/specs/013-rediscovery.md` | R-DIS-14 stands before R-DIS-13, AC-DIS-12 before AC-DIS-11, and slice 013.5 before 013.4 | Cosmetic; slightly confusing | Reorder |

Known, not counted: the development worker does not reload on code changes (G-41), so it must be
restarted before it handles the numbered search messages; research that is already running when a
website changes can still finish with the old site's content (stated in the spec's risks); the two
timing tests (`slow_site`, `time_limit`) use short limits and passed every time they ran (3 runs on their own and each
full run), but are the kind recorded in G-14.

## Fixed after this run (2026-12-20, at the user's request)

Findings 1, 2, 3, 5 and 8 were fixed and the suite run again (see the end of this file); 4, 6 and 7 stay
open as recorded. Finding 1: the five migrations were restored with `git checkout`, and ruff is run on
`src tests` only. Finding 2: `test_discover_does_not_save_or_request_an_llms_txt_page_robots_txt_forbids`.
Finding 3: `test_research_asked_for_after_a_change_of_website_starts_from_no_old_pages`. Finding 5: the
row is locked before the old and new addresses are compared. Finding 8: spec rows reordered.

## Security pass (OWASP)

| Category | Result |
|---|---|
| A01 Access control | `POST /competitors/{id}/discover` and the edit go through `valid_competitor_id`: another user's competitor and an unknown ID give 404 (`test_discover_competitor_of_another_user_returns_404`, `..._unknown_competitor_returns_404`), no token gives 401. The queue endpoint is unchanged and still needs a signature (`test_discovery_endpoint_signed_call_runs_discovery`) |
| A03 Injection | The new deletes use SQLAlchemy statements with bound values. `llms.txt` text is only parsed into addresses and then checked; no model sees it |
| A04 Insecure design | A search request takes the competitor's row lock, so two requests make one search; a stale number or a repeated message changes nothing; limits are 5 a minute, 15 minutes, 500,000 bytes, and 5 more requests a search. The whole search stays within `DISCOVERY_TIMEOUT_SECONDS` |
| A05 Misconfiguration | New settings have lower bounds (`ge=1`); no debug output added |
| A08 Integrity | Two new migrations, each tested up, down and up (`test_migration_discovery`), and `alembic check` passes (`tests/integration/test_database.py`). **Finding 1** breaks the "never edit a merged migration" rule |
| A09 Logging | New log lines carry the address and the error text only; no tokens or personal data. Each request leaves an audit row (`competitor.rediscovery_requested`) |
| A10 SSRF | Every new request (home page, guessed paths, `llms.txt`, `robots.txt`) goes through `SafeAsyncTransport`. A redirect to a private address ends the attempt without being followed (`test_discover_redirect_to_private_address_raises_without_following_it`); relative and Markdown `llms.txt` links are still checked before saving |
| Secrets | No key-like strings in changed or new files (searched; nothing printed) |
| A06 Components | No dependency added; `pip-audit` is not installed, so not run |

## Requirement map

Spec 013 has no entries in `REFACTOR_TODO.md`. IDs are from [the spec](specs/013-rediscovery.md).

| ID | Requirement | Test that proves it | Status |
|---|---|---|---|
| R-DIS-1 | Home page asked; no answer, 429 or 5xx fails the attempt; 3 tries then `failed` | `test_discover_home_page_failing_temporarily_raises[429/500/503]`, `test_discover_site_that_does_not_answer_raises`, `test_run_discovery_of_a_site_that_is_down_ends_as_failed_with_no_pages` | proven |
| R-DIS-2 | Home page plus guessed paths that answer; none made up | `test_discover_no_sitemap_saves_only_pages_that_answer`, `..._and_only_the_home_page_answers_saves_it`, `test_discover_home_page_that_refuses_robots_is_still_reached`, `test_discover_site_where_nothing_exists_raises` | proven |
| R-DIS-3 | `POST .../discover` queues a search, 202 `pending` | `test_discover_failed_competitor_becomes_ready_when_the_site_is_back` | proven |
| R-DIS-4 | 409 while pending or discovering, unless older than 15 minutes | `test_discover_while_a_search_runs_is_refused[pending/discovering]`, `..._requested_long_ago_is_started_again`, `..._requested_minutes_ago_is_still_running` | proven |
| R-DIS-5 | Old pages stay until a search succeeds, then are replaced | `test_discover_ready_competitor_gets_its_pages_replaced`, `test_discover_that_fails_keeps_the_old_pages` | proven |
| R-DIS-6 | Guessed-only result never replaces saved pages | `test_discover_that_finds_only_guessed_pages_keeps_the_old_pages`, `..._saves_them_when_there_are_no_old_ones`, `test_discover_well_known_pages_found_beside_a_listing_are_not_guesses` | proven |
| R-DIS-7 | Rate limit, audit row, 404 for another user | `test_discover_asked_too_often_returns_429`, `test_discover_request_is_recorded_in_the_audit_log`, `test_discover_competitor_of_another_user_returns_404` | proven |
| R-DIS-8 | Host change deletes pages and scan memory and queues a search | `test_change_of_website_drops_the_old_pages_before_answering`, `..._finds_the_new_pages`, `..._forgets_what_the_scans_had_seen` | proven |
| R-DIS-9 | Same host leaves pages alone | `test_change_that_keeps_the_website_keeps_the_pages[4 forms]`, `test_change_of_name_keeps_the_pages` | proven |
| R-DIS-10 | No scan until research asked for after the change has a report | `test_scan_waits_after_a_change_of_website_until_newer_research_has_a_report`, `test_scan_is_due_for_a_competitor_whose_website_never_changed` | proven at the query (finding 4) |
| R-DIS-11 | A search that is not the latest changes nothing | `test_discover_message_of_an_earlier_search_changes_nothing`, `test_search_of_the_old_address_that_ends_after_the_change_saves_nothing`, `test_discover_queued_message_without_a_number_counts_as_search_zero` | proven |
| R-DIS-12 | `robots.txt`-forbidden pages never saved or requested, whichever step | sitemap and guessed paths: `test_discover_leaves_out_sitemap_pages_that_robots_txt_forbids`, `..._robots_rule_for_this_crawler_applies`, `..._site_forbidding_everything_raises_and_requests_no_page`, `..._every_listed_page_is_forbidden_...`; `llms.txt` step: none | partly proven (finding 2) |
| R-DIS-13 | Markdown and relative `llms.txt` links; first 500,000 bytes | `test_discover_reads_markdown_links_in_llms_txt`, `..._resolves_relative_links_...`, `..._with_titles_and_angle_brackets`, `..._several_links_on_one_line_...`, `..._ignores_llms_txt_links_that_are_not_pages[6]`, `..._reads_only_the_first_500000_bytes_...`, `..._drops_the_link_cut_by_...`, `..._stops_downloading_a_huge_llms_txt` | proven |
| R-DIS-14 | Home page and guessed paths always checked and ranked with the listing | `test_discover_adds_a_pricing_page_the_sitemap_did_not_list`, `..._adds_the_home_page_and_guessed_paths_that_answer`, `..._lists_a_well_known_page_once_...`, `..._lists_the_home_page_once_...`, `..._leaves_out_well_known_pages_that_do_not_exist`, `..._keeps_the_listed_pages_when_the_home_page_fails[429/503]`, `..._when_the_site_stops_answering` | proven |
| AC-DIS-1 | Site that does not answer ends `failed`, no pages | `test_run_discovery_of_a_site_that_is_down_ends_as_failed_with_no_pages` | proven |
| AC-DIS-2 | Only pages that answer are saved | `test_discover_no_sitemap_saves_only_pages_that_answer` | proven |
| AC-DIS-3 | `failed` becomes `ready` after the route | `test_discover_failed_competitor_becomes_ready_when_the_site_is_back` | proven |
| AC-DIS-4 | Second request 409; accepted after 15 minutes | as R-DIS-4 | proven |
| AC-DIS-5 | A failed or guess-only search keeps old pages | as R-DIS-5, R-DIS-6 | proven |
| AC-DIS-6 | 404 for another user; 429 when too frequent | as R-DIS-7 | proven |
| AC-DIS-7 | Pages gone before the response; research reads none | `test_change_of_website_drops_the_old_pages_before_answering` | proven for the response; research by its repository call only (finding 3) |
| AC-DIS-8 | An old search that ends later saves nothing | `test_search_of_the_old_address_that_ends_after_the_change_saves_nothing` | proven |
| AC-DIS-9 | No scan until a newer report | R-DIS-10 tests | proven at the query (finding 4) |
| AC-DIS-10 | Forbidden page not saved or requested; forbid-all ends `failed` after one attempt | `test_discover_site_forbidding_everything_raises_and_requests_no_page`, `test_run_discovery_of_a_site_forbidding_robots_ends_as_failed_at_once` | proven |
| AC-DIS-11 | Markdown and relative links saved; big file read to the limit | as R-DIS-13 | proven |
| AC-DIS-12 | Unrelated sitemap, `/pricing` answering, saved | `test_discover_adds_a_pricing_page_the_sitemap_did_not_list` | proven |

Tests open and read: each asserts the pages, status codes, queued messages or error code themselves.
None reaches a real service: every site is an `httpx.MockTransport`, and the suite's network block
(`block_external_network`) is on.

## Commands run

```
$ venv/bin/pytest -q --no-header -p no:cacheprovider
1190 passed, 1 warning in 193.17s (0:03:13)

$ venv/bin/ruff check src tests
All checks passed!

$ python -m alembic heads
f5b7d9e1a3c6 (head)
```

Also seen in the full run: `tests/integration/test_database.py` (`alembic check`: models and migrations
agree) and `tests/integration/test_migration_discovery.py` (up, down, up) pass.

`scripts/smoke.py` was not run, for the reasons under "Not verified".

After the fixes (2026-12-20):

```
$ venv/bin/pytest -q --no-header -p no:cacheprovider
1192 passed, 1 warning in 198.81s (0:03:18)

$ venv/bin/ruff check src tests
All checks passed!
```
