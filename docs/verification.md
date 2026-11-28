# Verification Report

**Scope:** all uncommitted changes (spec 003, slices 003.1-003.9). Slices of specs 001 and 002 are already committed: their tests were run, but their criteria were not re-audited one by one
**Date:** 2026-11-28
**Blockers:** 0 (1 found and fixed)
**Major:** 1 open (2 found and fixed)
**Minor:** 8 open (1 fixed)
**Verdict:** PASS after fixes (first pass: FAIL on finding 1)
**Not verified:** Vercel, Neon and Upstash; CI on GitHub; a dependency audit (no tool installed); real Google sign-in; email delivery; the changed relevance prompt and similar-query threshold on a Notion-sized list

The tests were written in the same session as the code, so this is not an independent review.

## Fixed in this run

Each fix has a test that failed first.

| # | Fix | Proof |
|---|---|---|
| 1 | Text is cut to 20,000 characters before any pattern runs, and the email and handle patterns are bounded | `test_redact_pii_stays_fast_on_a_long_unbroken_run`, `test_run_all_input_guards_stays_fast_on_a_huge_page`; 3,000,000 characters now take 1.19s in `redact_pii` alone |
| 2 | An unreadable search reply becomes `ServiceError` | `test_search_unreadable_reply_raises_service_error` |
| 3 | A source that cannot be summarised is dropped with a warning; the run fails only if none can be | `test_run_research_source_that_cannot_be_summarised_is_dropped`, `test_run_research_no_source_summarised_fails` |
| 5 | A malformed address scores as weak | `test_credibility_malformed_address_is_weak` |

No real paid run was made after these fixes.

## Findings

Findings as first reported; 1, 2, 3 and 5 are fixed (above).

| # | Severity | Location | Finding | Why it matters | Remediation |
|---|---|---|---|---|---|
| 1 | blocker | `agent/input_guards.py` `redact_pii` | The email pattern slows with the square of the length of an unbroken run of letters or dots: 20,000 characters took 1.2s and 80,000 took 16.7s (reproduced). Fetched pages can be up to 3 MB, and the guards run before text is cut to 15,000 characters | One hostile or odd page can stall the whole process for a very long time. Spec 003 is what feeds web pages to this pattern | Cut text to a safe length before any pattern runs, and bound the pattern's repeats; add a timing test |
| 2 | major | `providers/serper_client.py` `search` | A 200 reply that is not JSON raises `JSONDecodeError`, which nothing catches (reproduced) | A failing search ends the whole run, against AC-PIP-2 | Turn parse and shape errors into `ServiceError` |
| 3 | major | `agent/nodes.py` `summarise_sources` | If one source cannot be summarised, the whole run fails (reproduced with a fake) | One refused page throws away a paid run | Drop that source with a warning; fail only if none can be summarised |
| 4 | major | `requirements/base.txt` (open since the last report, now larger) | Unused large packages remain, and spec 003 added more. About 460 MB was measured for eight unused ones; Vercel's Python limit is 500 MB | Deployment is likely to fail on size (total not measured) | Trim in 007.5 |
| 5 | minor | `agent/scoring.py` `_host` | A malformed address such as `http://[abc` raises `ValueError` (reproduced) | A bad search result could end a run | Treat it as a weak source |
| 6 | minor | `research/service.py` `research` | No ownership check. Only a developer command calls it today | A route in spec 004 could expose another user's competitor | Check the owner and return 404 (noted in spec 004) |
| 7 | minor | `agent/citations.py` | Any bracketed number is read as a citation, so text such as `[2025]` would be removed (read, not reproduced) | Rare loss of text | Limit the pattern to small numbers |
| 8 | minor | `docs/features/` | Slice 003.3 is ticked, but its `02-competitors.md` update and the index are not written | The checklist claims more than exists | Write them in 002.7 |
| 9 | minor | `providers/page_extractor.py` | Redirects followed by Firecrawl are not checked against `robots.txt` (read) | A disallowed page could be read through the backup | Discard results whose final address is not allowed |
| 10 | minor | `competitors/discovery.py` `_from_llms_txt` (open since the last report) | No response size limit; every line is now ranked | A hostile site can use much memory | Stream with a cap |
| 11 | minor | `competitors/service.py`, `auth/service.py` (open since the last report) | DNS lookup without a time limit; duplicate first sign-ins and `email_verified` not handled | Slow or rare failures | As in the last report |
| 12 | minor | existing migration, `scripts/smoke_token.py` (open since the last report) | Enum types survive a full downgrade; smoke users are left behind | Local housekeeping | As in the last report |
| 13 | minor | `docs/DESIGN_SPEC.md`, `config.py` | The design still names Gemini as evaluator; `GEMINI_API_KEY` is required though no role uses it | Confusing setup | Update the text; make the key optional |

Fixed since the last report: model parameters for GPT-5 models (confirmed with real calls).

Quality questions that are not code defects are listed as E-1 to E-16 in
[spec 007](specs/007-operate.md).

## Requirement map

| ID | Test that proves it | Status |
|---|---|---|
| AC-PIP-1 | `test_run_research_with_fakes_returns_complete_report` | verified |
| AC-PIP-2 | failing search, page and community tests in `test_graph.py`, unreadable-reply test | verified |
| AC-PIP-3 | `test_run_research_guards_fetched_text_before_any_model`, `test_input_guards.py` | verified for the tested patterns |
| AC-PIP-4 | `test_unique_near_identical_sources_count_once`, `test_search_repeated_query_makes_no_external_call` | verified (test vectors, not real embeddings) |
| AC-PIP-5 | `test_run_research_too_few_sources_searches_again_until_the_limit`, `test_run_research_low_score_stops_at_the_limit_and_warns` | verified |
| AC-PIP-6 | `test_run_research_removes_citations_without_a_source`; citations of two real reports checked | verified |
| AC-PIP-7 | two real runs on 2026-11-28 with cost shown (6.6 and 6.8 US cents) and a trace | verified by hand |
| AC-PIP-8 | `test_discover_long_sitemap_keeps_useful_pages_listed_late`, `test_discover_leaves_out_pages_without_intelligence`; smoke test on a real site | verified |
| AC-PIP-9 | `test_run_research_unrelated_sources_are_dropped` | verified |
| AC-PIP-10 | `test_run_research_collects_saved_pages_even_when_search_finds_nothing`; second real run | verified |
| R-PIP-10 | `test_usage_and_tracing.py`, real traces | verified |

No test reaches an external service (the test setup refuses outside connections). No secrets matched
the key patterns in 81 changed and new files. Skill folders and `remove.py` were not reviewed and are
not part of the commit.

## Commands run

After the fixes:

```
$ venv/bin/pytest -q
469 passed in 35.82s

$ venv/bin/ruff check src tests ; bash scripts/lint.sh
All checks passed!
155 files already formatted

$ python scripts/smoke.py
15 OK lines, 0 failure(s)

probes
redact_pii: 80,000 characters 0.02s; 3,000,000 characters 1.19s
serper non-JSON 200 raises: ServiceError
one failed summary: run completed
```

First pass, before the fixes:

```
$ venv/bin/pytest -q
451 passed in 32.56s

$ venv/bin/ruff check src tests
All checks passed!

$ bash scripts/lint.sh
All checks passed!
155 files already formatted

$ alembic upgrade head, check, downgrade -1, upgrade head, check   (throwaway database)
every command exit 0; No new upgrade operations detected.

$ python scripts/smoke.py   (local development stack)
15 OK lines, 0 failure(s)

probes
redact_pii: 20,000 letters 1.20s; 80,000 letters 16.74s
serper non-JSON 200 raises: JSONDecodeError
one failed summary: whole run fails
credibility("http://[abc"): ValueError
```
