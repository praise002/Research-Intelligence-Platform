# Verification Report

**Scope:** spec 015, slice 015.1 (the product), uncommitted: the new `src/products/` domain, migration
`a6c8e0b2d4f7`, and the edits to plans, audit actions, the user model, privacy export, config, route and error
registration, the shared text helpers, and their tests. Specs 013 and 014 were verified and committed earlier.
**Date:** 2026-12-21
**Blockers:** 0
**Major:** 0
**Minor:** 3
**Verdict:** PASS
**Not verified:** the new routes over HTTP in the running dev app. The dev database does not have the new
migration yet, and the app container has the old code. The routes were exercised through the test client
against real Postgres and Redis.

## Findings

| # | Severity | Location | Finding | Why it matters | Remediation |
|---|---|---|---|---|---|
| 1 | minor | `tests/integration/products/test_products.py` | Paging is tested with `limit` only; `offset` has no test | A mistake in `offset` would show only for users with several products | Add one test with an offset when 015.2 touches the list |
| 2 | minor | `src/products/service.py`, `_ensure_public` | The website is checked for a public address when it is saved. A name that later resolves to a private address would still be stored | A stored address is only dangerous when fetched. Slice 015.3 fetches it, and it must go through `safe_http`, which checks again at each request | Carry this into 015.3 as a stated requirement: never fetch a product's website except through `safe_http` |
| 3 | minor | slice 015.1 "Check yourself" | The routes were not tried in the running dev app | A fault in wiring that the test client hides (a missing container rebuild) would show only there | Run `docker compose up --build`, apply the migration, and create a product through the API docs |

Known and not counted: findings 4 and 7 of the spec 013 report, G-151's saved pages from another domain, G-154
and G-155.

## Requirement map

| ID | Requirement | Test that proves it | Status |
|---|---|---|---|
| R-PRD-1 | Product fields, name unique per user, website checked, description 1 to 1000 after trimming | `test_add_product_saves_and_returns_it`, `test_add_product_with_only_a_name_is_accepted`, the two parametrised refusal tests, `test_add_product_with_a_name_in_use_is_refused` | proven |
| R-PRD-2 | Create, list, read, change and delete; another user's product is 404; responses carry the `uuid` only | `test_list_shows_only_my_products`, `test_get_another_users_product_is_404`, `test_update_changes_only_the_fields_sent`, `test_delete_removes_the_product` | proven |
| R-PRD-3 | Plan limit 1 and 5, and the plan summary | `test_free_plan_allows_one_product`, `test_paid_plan_allows_five_products`, `test_usage_shows_products_used_and_allowed`, `test_usage_matches_what_was_used` | proven |
| R-PRD-9 | Audit by field name, export, erasure | `test_product_changes_are_recorded_by_field_name`, `test_export_holds_everything_of_the_user_and_nothing_else`, `test_run_after_thirty_days_leaves_no_data_of_the_user`, `test_run_erases_only_the_account_that_asked`, `test_every_table_is_placed` | proven |
| AC-PRD-1 | `POST /products` saves and returns with a `uuid` | `test_add_product_saves_and_returns_it` | proven |
| AC-PRD-2 | A private, local or non-web website, a blank or oversize description or name: 422, nothing saved | `test_add_product_with_a_website_that_is_not_public_is_refused` (four cases, and the list is empty after), `test_add_product_with_a_bad_name_or_description_is_refused` (four cases), `test_update_to_a_website_that_is_not_public_changes_nothing` | proven |
| AC-PRD-3 | A duplicate name is refused | `test_add_product_with_a_name_in_use_is_refused`, `test_update_to_a_name_in_use_is_refused` | proven |
| AC-PRD-4 | The list holds only the user's; another's is 404 on read, change and delete | `test_list_shows_only_my_products`, `test_get_another_users_product_is_404` | proven (see finding 1) |
| AC-PRD-5 | `null` clears; leaving out keeps | `test_update_with_null_clears_a_field`, `test_update_changes_only_the_fields_sent`, `test_update_cannot_clear_the_name` | proven |
| AC-PRD-6 | A free user's second and a paid user's sixth are refused; the summary shows the counts | the limit tests above, and `test_deleting_a_product_makes_room_for_another` | proven |
| AC-PRD-12 | Audit rows by field name only; export holds products; erasing removes them | as R-PRD-9 | proven |
| extra | A migration that can go down and up | `test_product_table_can_be_removed_and_created_again`, and `alembic check` against a database upgraded to head: no drift | proven |

I opened the new test files in full. They use the real Postgres and Redis containers, a fake DNS resolver
injected through `get_product_service`, and the autouse network block. No test reaches an outside service.

## Diff review

- The product limit is counted under a lock on the user's row, as the competitor limit is, so two requests
  cannot both take the last place. The unique constraint backs up the name check.
- `_ensure_public` runs only when the website is new or changed, so a name-only edit makes no DNS lookup.
- The audit target check (`_target`) refuses a field that is not a column of `product`, so no value can leak
  into the log. The test confirms the description's text never appears in `changed_fields`.
- `clean_name` and `clean_web_address` moved to `src/utils/text.py`. Their behaviour is unchanged and the
  competitor tests that exercise them pass.
- OWASP touched: A01 (broken access control: ownership by `valid_product_id`, 404 for others), A03
  (injection: control characters removed from names and descriptions), A10 (server-side requests: the website
  is checked now and not fetched in this slice). No secret, no new outside call.
- A search of changed and untracked files for keys, tokens and private keys found none.

## Commands run

```
venv/bin/pytest -q --no-header -p no:cacheprovider
1256 passed, 1 warning in 312.37s (0:05:12)

venv/bin/ruff check src tests
All checks passed!

venv/bin/ruff format --check src tests
311 files already formatted

pytest (a one-off check in the scratchpad: alembic upgrade head, then alembic check, on a fresh database)
1 passed in 6.23s
```

`scripts/smoke.py` was not run: it needs the running app and a real token.
