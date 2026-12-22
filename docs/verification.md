# Verification Report

**Scope:** the 13 commits after `7aa0ca8` on `stabilise-001` (2026-12-21): report and analysis prompt rules (G-157), the relevance and factuality checks on `CHECKER_MODEL`, the product-section output guard (G-158), research waiting for a competitor's pages, and the agent PRD. 14 source files changed.
**Date:** 2026-12-22
**Blockers:** 0
**Major:** 1
**Minor:** 2
**Verdict:** PASS (no blockers; one major to fix)
**Not verified:** Real-model behaviour of the new prompts and checks beyond the seven real reports and the replays recorded on 2026-12-21 (credits). The new refusal was not exercised over HTTP on the dev app. The PRD's numbers were read against the commits, not re-measured.

## Findings

| # | Severity | Location | Finding | Why it matters | Remediation |
|---|---|---|---|---|---|
| 1 | major (fixed) | `src/agent/output_guards.py` `check_product_sections` | The product name is matched as a plain substring (`name in line.lower()`). A product named "Flow" fails on the word "workflow" in the Executive Summary; "Pay" on "payment"; "AI" on almost any line. Reproduced: `check_product_sections(report, "Flow", {2})` returns failed for a report whose only mention is "workflow" | Such a user's reports are rewritten twice for nothing (extra cost), then shown with a false warning on every report | Match the name as a whole word (`\b` around the escaped name, case-insensitive); add a test with "Flow" and "workflow" |
| 2 | minor (fixed) | `src/evals/runner.py` `experiment_metadata` | The experiment records the summary, synthesis, grader and judge models but not `CHECKER_MODEL`, which now runs the relevance and factuality checks | Two evaluation runs with different checker models look the same in LangSmith (G-107) | Add `checker_model` to the metadata |
| 3 | minor (fixed: option C, 2026-12-22) | `src/research/scheduled.py`, `run_all` | A competitor skipped because its pages are still being found is left out of the whole run; on a weekly schedule that is a week without its report. The user is told only by the "1 of 2" message on run-now, not on a schedule | A new competitor added just before the schedule fires is silently missed for a week | Either document it (done in the feature story) or start it once its search ends |

Known, not counted: G-113 (faithfulness 0.897 against 0.90), G-114 (fact check misses subtle overreach), G-115 (a same-named product can pass), G-105, G-106.

## Requirement map

| ID | Requirement | Test that proves it | Status |
|---|---|---|---|
| G-157 | The product appears only in Opportunities and Threats (prompts) | `test_the_report_prompt_keeps_the_product_out_of_the_other_sections`, `test_the_analysis_prompt_keeps_the_product_to_one_labelled_part` | Proven on prompt text; behaviour read by hand on 7 real reports |
| G-158 | A report that names or cites the product elsewhere is rewritten, then warned | `test_output_guards.py` (pass case, citation, name, no-product), `test_a_report_that_keeps_leaking_the_product_is_rewritten_then_warned` (3 formatter calls, warning at the top) | Proven, but see finding 1 |
| G-114/G-115 | Relevance and factuality checks run on `CHECKER_MODEL` | `test_call_factuality_check_uses_the_checker_model_and_closed_verdicts`, `test_call_relevance_check_uses_the_checker_model_and_validates`, `test_settings_default_models_are_all_priced` (checker differs from the small model) | Proven |
| Fact check accepts "your pages do not mention" | `test_the_analysis_and_fact_check_prompts_know_the_own_sources` (prompt text) | Proven on text; replayed on 3 saved checks, not a rate |
| Research waits for pages | `test_trigger_while_pages_are_being_found_is_refused_and_costs_nothing`, `test_trigger_works_once_the_pages_are_saved`, `test_trigger_after_a_search_was_lost_goes_ahead`, `test_run_now_skips_competitors_still_being_searched`, `test_dispatch_leaves_out_a_competitor_whose_pages_are_still_being_found` | Proven |
| A failed search is allowed, with a warning | `test_trigger_after_a_failed_search_goes_ahead`, `test_a_run_after_a_failed_search_carries_the_warning` | Proven |
| Product-section guard on real data | Replayed on the 7 saved reports: flags the 3 that leaked, passes the 4 that did not | Shown, not a test |

## Review of the diff

- `is_searching` is one function now used by the competitor service, the research service and the scheduler; the old private method delegates to it.
- The refusal comes before the daily-limit check, so a refused request uses no run; `run_all` charges only for the competitors it starts.
- The product name and the cleaned description still pass through `clean()` and the input guards; no new external call; the replay scripts live in the scratchpad, not the repository.
- OWASP categories checked: A01 (the not-ready refusal comes after the ownership check, so another user's competitor is still 404), A04 (a user-chosen product name drives a rewrite loop: finding 1 shows how a name can cause wasted calls, bounded by 2 retries), A09 (the new guard logs only a fixed event name). Secret search over the changed files: no matches.

## Commands run

```
venv/bin/pytest -q --no-header -p no:cacheprovider
1316 passed, 1 warning in 388.50s (0:06:28)

venv/bin/ruff check src tests
All checks passed!

venv/bin/ruff format --check src tests
319 files already formatted
```

## After `--fix` (2026-12-22)

Finding 1: the product name is matched as a whole word, case-insensitively (`(?<!\w)name(?!\w)`); two tests added ("Flow" inside "workflow" passes; "FLOW" as a word still fails). Finding 2: `checker_model` is in the experiment metadata, with its test. Finding 3 stays open: it needs a decision on starting a skipped competitor once its search ends. Re-run: `venv/bin/pytest -q` 1318 passed, 1 warning in 397.39s (0:06:37); `ruff check` and `ruff format --check` clean.

Finding 3: a scheduled run now includes a competitor whose pages are still being found, and its report opens with "The competitor's own pages were still being found when this report started, so it rests on search results alone." Run-now still leaves it out.
