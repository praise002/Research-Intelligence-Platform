# Verification Report

**Scope:** spec 015, slices 015.2 (competitors belong to a product), 015.3 (read a product's site), 015.4 (use it in the report), and the uncommitted changes around them (015.5 docs, test adjustments)
**Date:** 2026-12-21
**Blockers:** 0
**Major:** 0
**Minor:** 3
**Verdict:** PASS
**Not verified:** Real research against live model services (spends credits): whether the model writes sound Opportunities and Threats and the "your pages do not mention it" wording is checked on prompt text only. The 015.4 code was not exercised on the dev app over HTTP.

## Findings

| # | Severity | Location | Finding | Why it matters | Remediation |
|---|---|---|---|---|---|
| 1 | minor (fixed) | `src/agent/nodes.py` `_product_unreadable` | Decides that "the site already has its own warning" by looking for the word "website" in any warning text | A future warning that mentions a website would silently hide the "Describe your product" warning | Keep a named constant for the unreadable-site warning and compare with it |
| 2 | minor (closed by a real run) | `tests/unit/agent/test_product_report.py` | The Opportunities and Threats wording is pinned by substrings ("cheaper", "feature") only | A rewrite that keeps the words but loses the meaning would pass | Do one real run on SupportIQ against giga.ai and read the report (already in the spec's risks) |
| 3 | minor (fixed) | `docs/features/README.md`, `docs/features/08-products.md` | The story says 015.2 to 015.4 are unverified | Stale as soon as this passes | Update the State column when committing |

Known, not counted: G-113 to G-115 (report accuracy), G-152 to G-155.

## Requirement map

| ID | Requirement | Test that proves it | Status |
|---|---|---|---|
| AC-PRD-7 | Competitor attaches to a product; none is 422; another user's is 404 | `test_product_link.py`: `test_add_competitor_attaches_it_to_the_product`, `..._without_a_product_is_422`, `..._to_another_users_product_is_404` | Proven |
| AC-PRD-8 | Same name under two products accepted; twice under one refused | `test_same_competitor_under_two_products_is_accepted`, `test_same_competitor_twice_under_one_product_is_refused`, `test_renaming_into_a_name_used_in_the_same_product_is_refused` | Proven |
| AC-PRD-9 | Product with competitors: 409, nothing deleted; succeeds afterwards | `test_product_with_competitors_cannot_be_deleted`, `test_product_can_be_deleted_once_its_competitors_are_gone` | Proven |
| AC-PRD-10 | Competitor limit counts all products | `test_competitor_limit_counts_every_product_together` | Proven |
| AC-PRD-11 | Migration gives each such user one product, none for users without competitors, up/down/up | `test_migration_competitor_product.py` (both tests); `alembic check` showed no drift | Proven |
| AC-PRD-13 | At most 3 pages, cached for a day | `test_site.py`: `test_reader_returns_at_most_three_pages_in_ranked_order`, `test_reader_asks_the_site_once_in_a_day`, cache key and address-change tests | Proven |
| AC-PRD-14 | Unreachable site: run completes with a warning | `test_an_unreadable_site_warns_and_the_run_goes_on`, `test_pages_that_give_no_text_count_as_unreadable` | Proven |
| AC-PRD-15 | Product pages do not change the "enough sources" decision; relevance never sees them | `test_the_products_pages_do_not_change_what_counts_as_enough_sources`, `test_the_relevance_check_is_never_asked_about_the_products_pages` | Proven |
| AC-PRD-16 | Injected instruction cleaned | `test_an_injected_instruction_on_the_products_site_is_cleaned` (site) and `test_an_injected_instruction_in_the_description_is_cleaned` (description) | Proven |
| AC-PRD-17 | Own sources numbered after the competitor's, a citation kept, a missing one removed | `test_the_products_sources_are_numbered_after_the_competitors`, `test_the_analysis_the_fact_check_and_the_report_all_see_the_same_numbers`, `test_a_citation_to_a_product_source_is_kept_and_to_a_missing_one_removed` | Proven |
| AC-PRD-18 | Sources section lists own apart | `test_the_sources_section_lists_the_users_own_apart` | Proven |
| AC-PRD-19 | Prompt text states R-PRD-16 and R-PRD-17 | `test_the_report_prompt_states_what_an_opportunity_and_a_threat_are` and the other prompt tests | Proven on text only (finding 2) |
| AC-PRD-20 | No website and no description: as today plus one warning | `test_a_product_with_no_website_and_no_description_gets_one_warning`, `test_research_with_no_product_at_all_gets_the_same_warning`, `test_a_described_product_gets_no_such_warning` | Proven |
| AC-PRD-21 | Same competitor under two products: reports differ by product name | `tests/integration/reports/test_product_name.py` | Proven |
| R-PRD-13 | Product sources never count as the competitor's | `test_the_products_sources_do_not_count_as_the_competitors` | Proven |
| R-PRD-10 | Every fetch goes through `safe_http` | Product site uses the same discovery and extractor; `test_site.py` runs with the offline network block on | Proven |

## Review of the diff

- Migration `b7d9f1c3e5a8` is a new file (no merged one edited); it backfills before setting NOT NULL, and the downgrade documents its failure case. The FK is NO ACTION so an account erasure cascades; the ORM relationship orders the deletes (tested in the erasure test).
- `add_competitor` locks the product row until the commit, so a concurrent product delete cannot orphan a competitor; another user's product answers 404.
- The description is cleaned of injection lines and personal data before it reaches a prompt; the product name goes through `clean()` in each prompt; only the product's uuid is in the cache key.
- OWASP categories checked: A01 (ownership 404s on product and competitor), A03 (prompt injection guards on product text), A10 (SSRF: product website uses the safe fetcher and the public-address check on write). Nothing found. Secret search over changed and untracked files: no matches.

## Commands run

```
venv/bin/pytest -q --no-header -p no:cacheprovider
1302 passed, 1 warning in 382.35s (0:06:22)

venv/bin/ruff check src tests
All checks passed!

venv/bin/ruff format --check src tests
318 files already formatted
```

## After the report

Finding 1 fixed: the warning is a named constant and is matched exactly. Finding 3 fixed: the story's state is updated. Finding 2 stays open: it needs one real research run, which spends credits and has not been approved. The agent tests were re-run after the change (127 passed); the full suite had passed just before it.

## Real run (2026-12-21)

One research job on the dev app for Giga under the SupportIQ product (completed, 9 competitor sources plus 2 own, `### Your product` listed apart as [10] and [11]). Opportunities were drawn from SupportIQ's page (free plan, one queue for chat and email, grounded replies) against Giga's demo-led, unpriced motion. Threats named Giga's voice and outcome claims and fast rollout, worded as what SupportIQ's page "mentions", with no flat claim that the product lacks something. Problems seen, recorded as G-157: the Executive Summary also compared with SupportIQ and cited [11] for a claim about Giga, and the report carried the "may not be supported" warning. Not a blocker.
