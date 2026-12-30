# Products: what the reports compare against

**Last updated:** 2026-12-21
**Specs:** [015 Your products in the report](../specs/015-your-product.md)

A report on a competitor is only useful to someone who knows what to compare it with. This document
explains how a user tells ARCIP about their own products, how competitors hang under them, and how
that changes what a report says.

## Contents

1. [A story](#a-story)
2. [What it covers and leaves out](#what-it-covers-and-leaves-out)
3. [How it works](#how-it-works)
4. [In the report](#in-the-report)
5. [Data model](#data-model)
6. [API reference](#api-reference)
7. [Security](#security)
8. [Edge cases](#edge-cases)
9. [Known gaps](#known-gaps)
10. [Status](#status)

## A story

Ada's company makes SupportIQ, which answers support tickets. Before, a report on Brightdesk talked
about Brightdesk and guessed at "your company". Now Ada adds SupportIQ as a product, with its website
and a sentence about what it does, then adds Brightdesk and three others as competitors of SupportIQ.

When Ada asks for research on Brightdesk, ARCIP also reads a few pages of SupportIQ's site. The report
still describes Brightdesk from Brightdesk's sources, but its Opportunities say where Brightdesk is
weaker than SupportIQ, and its Threats say where Brightdesk is cheaper or has a feature SupportIQ's
pages never mention, worded as "your pages do not mention it" because a quiet website is not proof.

Ada's company also has a second product, an internal dashboard. Brightdesk competes with that too, so
Ada adds Brightdesk again under the second product. It is a separate competitor with its own pages,
reports and alerts.

## What it covers and leaves out

| Covered | Not covered |
|---|---|
| Several products per user, each with a name, an optional website and an optional description | Moving a competitor to another product (add it again under the other) |
| Competitors that belong to one product for good | Competitors with no product |
| The product's site and description as facts in each report | Rewriting the other sections of a report |
| A warning when nothing is known about the product | Judging whether the product's own claims are true |

## How it works

1. The user adds a product (`POST /products`). Plan limits: `FREE_PRODUCTS` (1) and `PAID_PRODUCTS` (5),
   counted while the user's row is locked so two requests cannot both pass the limit.
2. Each competitor is added with a `product_id`. A name may appear once per product. The plan's
   competitor limit is still one number for the whole account.
3. A product that has competitors cannot be deleted (409 `product_has_competitors`); the product row
   is locked while checking, so a competitor cannot be added at the same moment.
4. When research starts, the competitor's product (id, name, website, description) is saved in the
   job's state. In the first round of a requested run, up to `PRODUCT_PAGE_LIMIT` (3) pages of the site
   are chosen by the same discovery that finds a competitor's pages, and the choice is cached for
   `PRODUCT_PAGES_TTL` (a day) under the product's uuid and a hash of the address. Pages are fetched
   through the safe fetcher and pass the input guards. Alert scans read nothing.
5. A site that cannot be read, or has no text, is one warning on the report; the run goes on.

Existing competitors were moved under one product per user, named from the user's `company` or
"My product", by migration `b7d9f1c3e5a8`.

## In the report

- The product's facts are extra numbered sources placed after the competitor's: first "Your
  description of <name>" (the typed text, cleaned of instruction-like lines and personal data), then
  the pages. All three prompts (analysis, report, fact-check) show the same numbers, labelled
  "(your product)", and the analysis is told never to attribute them to the competitor.
- A citation to them is kept; one past the last source is removed.
- `## Sources` lists the competitor's first, then `### Your product`. They do not count towards the
  "recommended minimum 5 sources" warning.
- **Opportunities:** where the competitor is weaker than the product, or leaves a gap it fills.
- **Threats:** where the competitor is cheaper, or has a feature the product's facts do not mention,
  worded as "your pages do not mention it", never as a fact that the product lacks it.
- With no product, or one with neither a website nor a description, the prompts are as before and the
  report opens with one warning, "Describe your product ...".
- Report and alert lists show `competitor.product_name`.

## Data model

Defined in [models.py](../../src/products/models.py).

| Table | Fields |
|---|---|
| `Product` | `id`, `user_id`, `name` (up to 50 characters), `website`, `description` (1 to 1000 characters), `created_at` |
| `Competitor` | gains `product_id` (required, no cascade). Unique on (`product_id`, `name`) |

Deleting an account removes its products with everything else.

## API reference

Routes need an access token. Another user's product is reported as not found.

| Method and path | Body or query | Returns |
|---|---|---|
| `GET /api/v1/products` | `limit`, `offset` | A page of products |
| `POST /api/v1/products` | `name`, optional `website`, `description` | 201 with the product |
| `GET /api/v1/products/{product_id}` | | The product |
| `PATCH /api/v1/products/{product_id}` | any of the three; `website` and `description` may be null | The product |
| `DELETE /api/v1/products/{product_id}` | | 204 |

`/profile/usage` shows `products_used` and `products_allowed`. Audit rows: `product.created`,
`product.updated` (field names only), `product.deleted`.

| `err_code` | Status | Meaning |
|---|---|---|
| `product_already_exists` | 409 | The user already has a product with this name |
| `product_limit_reached` | 409 | The plan's product limit is used |
| `product_has_competitors` | 409 | It still has competitors: delete them first |
| `unsafe_url` | 422 | The website is not a public address |
| `not_found` | 404 | No such product, or it is someone else's |
| `validation_error` | 422 | Blank or too-long values, a malformed website |

## Security

- The website is fetched only through the safe fetcher: private addresses are refused, also after
  redirects.
- The description and pages pass the same prompt-injection and personal-data guards as any fetched
  text, before a model sees them.
- Products are in the data export and the erasure.

## Edge cases

- A one-page site that answers every address gives one page, not many.
- Changing a product's website uses a new cache key, so the new site is read next time.
- Research on a product with a website that is down still produces a report, with a warning.

## Known gaps

- Whether the model really writes good Opportunities and Threats has not been checked with a real run
  (it spends model credits).
- Report accuracy gaps G-113 to G-115 in [KNOWN_GAPS](../KNOWN_GAPS.md) are separate.

## Status

Built, tested and verified (2026-12-21), not deployed.
