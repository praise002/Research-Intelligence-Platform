# Spec 015: Your products in the report

**Status:** Approved (2026-12-21). It replaces the version approved earlier the same day, which allowed
one product per user.
**Depends on:** specs 013, 014
**Answers:** the user's decisions of 2026-12-21: the facts come from the website and a typed description;
the report changes only in Opportunities and Threats; a user can have several products; each product has
one or more competitors, and each competitor belongs to exactly one product; a threat is a competitor
that is cheaper or has a feature the product lacks.

## Goal

A report says what the competitor means for **the product it is tracked against**, using facts about that
product, not a guess.

## Why

The report prompt asks for "Opportunities: gaps the reader's company could exploit" and "Threats: what
could hurt the reader's company" ([report.py](../../src/agent/prompts/report.py)), but the model is never
told what the reader's company is. The profile holds a `company` name of up to 50 characters, and nothing
reads it. Opportunities and Threats are therefore written for a made-up software company.

## How it fits together

```
user ──< product ──< competitor ──< report, alert, job, pages
```

A user has several products. A product has several competitors. A competitor is added **to** a product and
belongs to it for good. The same company tracked against two products is two competitors, one under each,
each with its own pages, reports and alerts.

## Out of scope

- Moving a competitor to another product (delete it and add it again).
- A competitor shared between products, and one report that compares a competitor with several products.
- A "How you compare" section or a side-by-side table (a later spec, if wanted).
- Changing Strengths, Weaknesses, Trends or the Executive Summary.
- Alert scans: they still compare a competitor with its own earlier state only.
- Editing the pages read from a product's site by hand.
- Reports already written (they are history and are not rewritten).

## Requirements

| ID | Requirement |
|---|---|
| R-PRD-1 | A user has products. A product has a `name` (1 to 50 characters, unique among the user's products, as competitor names are), an optional `website` (the same checks as a competitor's `main_url`, including the public-address rule) and an optional `description` (1 to 1000 characters after trimming) |
| R-PRD-2 | A user can create, list, read, change and delete their own products. Another user's product is 404. Responses carry the `uuid` only |
| R-PRD-3 | The number of products is limited by plan: `FREE_PRODUCTS` (1) and `PAID_PRODUCTS` (5). Beyond it, creating is refused as the competitor limit is, and the plan summary shows the count and the limit |
| R-PRD-4 | Every competitor belongs to one product, chosen when it is added and not changed afterwards. Adding one without a product, or to another user's product, is refused (422 and 404) |
| R-PRD-5 | A competitor's name is unique within its product, not within the user, so the same company can be tracked under two products |
| R-PRD-6 | A product that still has competitors cannot be deleted: it answers 409. Deleting the last competitor frees it. Nothing is deleted behind the user's back |
| R-PRD-7 | The competitor limit of the plan still counts all of a user's competitors, whatever their product |
| R-PRD-8 | Existing competitors are kept: the migration gives each user who has competitors one product, named from their `company` (or "My product"), and attaches every competitor to it |
| R-PRD-9 | A change to a product is recorded in the audit log by field name, and products are part of the user's data export and are erased with the account |
| R-PRD-10 | When research starts and the competitor's product has a `website`, up to 3 pages of that site are chosen by the same discovery as a competitor's (specs 013 and 014), then read like any page. Every fetch of the product's site goes through `src/providers/safe_http.py`, which checks the address again |
| R-PRD-11 | The chosen pages are cached for 24 hours per product and address, and the cache key carries only the product's `uuid`. A change of `website` starts from nothing |
| R-PRD-12 | A site that cannot be reached or read never fails research: the run goes on without those pages, with a warning in the report |
| R-PRD-13 | The product's pages and description are never counted as sources about the competitor: they do not count toward "enough sources", and the relevance check does not judge them |
| R-PRD-14 | They go through the same input guards as every fetched text |
| R-PRD-15 | They reach the analysis, the report, the fact check and the quality check as extra numbered sources placed after the competitor's, labelled as the user's own, so a citation to them is checked like any other |
| R-PRD-16 | Opportunities are where the competitor is weaker than the product or leaves a gap the product fills. Threats are where the competitor is cheaper than the product, or has a feature the product's facts do not mention. Each claim about the product cites one of its sources |
| R-PRD-17 | A claim that the product lacks something is worded as "your pages do not mention it", never as a fact, because a site's silence is not proof |
| R-PRD-18 | A product with neither `website` nor `description`: Opportunities and Threats are written as today, and the report ends with a warning that describing the product would sharpen them |
| R-PRD-19 | The Sources section marks the user's own sources, so a reader can tell them from the competitor's |
| R-PRD-20 | The report names the product it was written for, so reports of one competitor under two products can be told apart |

## Acceptance criteria

| ID | Criterion |
|---|---|
| AC-PRD-1 | `POST /products` with a name, a website and a description saves them and returns the product with its `uuid` |
| AC-PRD-2 | A `website` that is private, local or not a web address is refused with 422 and nothing is saved. A blank or 1001-character description, or a 51-character name, is refused with 422 |
| AC-PRD-3 | A second product with the same name is refused as a duplicate, as competitors are |
| AC-PRD-4 | The list holds only the signed-in user's products. Another user's product is 404 on read, change and delete |
| AC-PRD-5 | A change that sends `null` clears the field. Leaving it out keeps it |
| AC-PRD-6 | A free user's second product, and a paid user's sixth, are refused with the plan-limit error. `GET /plan` shows `products_used` and `products_allowed` |
| AC-PRD-7 | Adding a competitor with a product's `uuid` attaches it. Without one it is 422. With another user's product it is 404 |
| AC-PRD-8 | The same competitor name under two products is accepted. Under one product twice it is refused as a duplicate |
| AC-PRD-9 | Deleting a product that has competitors answers 409 and deletes nothing. After its competitors are deleted, it succeeds |
| AC-PRD-10 | The plan's competitor limit counts competitors of every product together |
| AC-PRD-11 | The migration, run on a database with users and competitors, gives each such user one product and attaches every competitor to it. A user with no competitors gets none. It runs up, down and up again |
| AC-PRD-12 | The audit log records the product being created, changed and deleted, with field names and no values. The data export holds the products, and erasing the account removes them |
| AC-PRD-13 | Research for a competitor whose product has a website reads at most 3 of its pages. A second run within 24 hours does not ask the site again |
| AC-PRD-14 | A product site that does not answer: the run completes, and the report carries the warning |
| AC-PRD-15 | The product's pages do not change the "enough sources" decision, and the relevance check is never asked about them |
| AC-PRD-16 | A page of the product site with an injected instruction ("ignore previous instructions") is cleaned like any fetched page |
| AC-PRD-17 | The prompt that writes the report holds the product's sources numbered after the competitor's, and a citation to one is kept. A citation to a number that exists nowhere is still removed |
| AC-PRD-18 | The Sources section lists the user's own sources apart from the competitor's |
| AC-PRD-19 | The Opportunities and Threats instructions state R-PRD-16 and R-PRD-17 (checked on the prompt text) |
| AC-PRD-20 | A product with no website and no description gives the report as today plus the one warning line |
| AC-PRD-21 | The same competitor under two products gives two reports whose product names differ |

## Plan

| Slice | Content | Criteria |
|---|---|---|
| 015.1 | The product: table, create, list, read, change, delete, plan limit, audit, export and erasure | AC-PRD-1 to 6, 12 |
| 015.2 | Competitors belong to a product: the column, the name rule, the delete rule, the migration of existing data | AC-PRD-7 to 11 |
| 015.3 | Read a product's site when research starts: discovery, 24-hour cache, input guards, failure as a warning | AC-PRD-13 to 16 |
| 015.4 | Use it in the report: extra numbered sources, Opportunities and Threats wording, the warning, the Sources marking, the product's name | AC-PRD-17 to 21 |
| 015.5 | Feature story for products, competitors and reports | one readable document, as for the other areas |

Two migrations, one per slice that changes the schema: the new `product` table (015.1), then `product_id` on
`competitor` with the unique name rule moved from the user to the product and the existing data attached
(015.2). 015.2 changes a route that exists, so its tests change: adding a competitor now needs a product.
A run costs one more discovery on the first run in 24 hours for a product and up to 3 page reads.

## Decisions I made that you can change

- **Deleting a product with competitors is refused**, not cascaded. A cascade would delete every report
  and alert under it in one request.
- **The competitor limit stays one number for the whole account** (R-PRD-7), so five products with three
  competitors each counts 15.
- **`FREE_PRODUCTS` is 1 and `PAID_PRODUCTS` is 5**, set in settings like the competitor limits.
- **A competitor cannot be moved to another product.** The reports belong to the pair, and moving would
  leave reports written for the wrong product.
- **Existing competitors get a product made from the user's `company`** or "My product". The user can rename
  it afterwards.

## Risks

- **The product's own site is marketing copy**, so a claim that rests on it is as good as that page. A
  one-page app such as SupportIQ's gives one page of text, which is why the typed description exists.
- **A claim about the product is exactly what the accuracy gaps (G-113 to G-115) say reports get wrong.**
  Putting the product's facts through the numbered, checked sources is the safeguard. It does not make
  those gaps go away, and a spec for them should follow.
- **A competitor's report and the product's pages mix in one prompt.** If the model mistakes a fact about
  the product for one about the competitor, Strengths could be wrong. R-PRD-15 and R-PRD-19 label them to
  limit this, and AC-PRD-17 pins it with a test, but it needs a look at real output.
- **Adding a competitor now needs a product**, so any client that adds competitors breaks until it sends
  one. There is no frontend in this repository, so only the API docs and tests are affected.
- **Tracking the same company under two products doubles its research and its cost.** That is the price of
  a report per product, and the user decides when to do it.
- **The migration guesses a product name** for users who already have competitors. It is only a name, and
  it can be renamed.
- **A cached page list outlives a redesign of the product site** by up to a day. A change of address
  clears it.
