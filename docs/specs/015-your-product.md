# Spec 015: Your product in the report

**Status:** Approved (2026-12-21)
**Depends on:** specs 013, 014
**Answers:** the user's decisions of 2026-12-21: the facts come from the website and a typed description; the
report changes only in Opportunities and Threats; one product per user; a threat is a competitor that is
cheaper or has a feature the product lacks.

## Goal

A report says what the competitor means for **the user's own product**, using facts about that product,
not a guess.

## Why

The report prompt asks for "Opportunities: gaps the reader's company could exploit" and "Threats: what
could hurt the reader's company" ([report.py](../../src/agent/prompts/report.py)), but the model is never
told what the reader's company is. The profile holds a `company` name of up to 50 characters, and nothing
reads it. Opportunities and Threats are therefore written for a made-up software company.

## Out of scope

- A "How you compare" section or a side-by-side table (a later spec, if wanted).
- More than one product per user.
- Changing Strengths, Weaknesses, Trends or the Executive Summary.
- Alert scans: they still compare a competitor with its own earlier state only.
- Editing the pages read from the product site by hand.
- Reports already written (they are history and are not rewritten).

## Requirements

| ID | Requirement |
|---|---|
| R-PRD-1 | The profile gains `product_url` (optional, the same checks as a competitor's `main_url`, including the public-address rule) and `product_description` (optional, 1 to 1000 characters after trimming) |
| R-PRD-2 | Both can be set, changed and cleared (`null`) through the existing profile update, and both are returned by the profile |
| R-PRD-3 | A change to either is recorded in the audit log by field name, as the other profile fields are |
| R-PRD-4 | Both are part of the user's data export and are erased with the account |
| R-PRD-5 | When research starts and the user has a `product_url`, up to 3 pages of that site are chosen by the same discovery as a competitor's (specs 013 and 014), then read like any page |
| R-PRD-6 | The chosen pages are cached for 24 hours per user and address, and the cache key carries only the user's `uuid`. A change of `product_url` starts from nothing |
| R-PRD-7 | A site that cannot be reached or read never fails research: the run goes on without those pages, with a warning in the report |
| R-PRD-8 | Pages of the product site and the description are never counted as sources about the competitor: they do not count toward "enough sources", and the relevance check does not judge them |
| R-PRD-9 | Pages of the product site and the description go through the same input guards as every fetched text |
| R-PRD-10 | They reach the analysis, the report, the fact check and the quality check as extra numbered sources placed after the competitor's, labelled as the user's own, so a citation to them is checked like any other |
| R-PRD-11 | Opportunities are where the competitor is weaker than the product or leaves a gap the product fills. Threats are where the competitor is cheaper than the product, or has a feature the product's facts do not mention. Each claim about the product cites one of its sources |
| R-PRD-12 | A claim that the product lacks something is worded as "your pages do not mention it", never as a fact, because a site's silence is not proof |
| R-PRD-13 | With neither `product_url` nor `product_description`, Opportunities and Threats are written as today, and the report ends with a warning that naming the product would sharpen them |
| R-PRD-14 | The Sources section marks the user's own sources, so a reader can tell them from the competitor's |

## Acceptance criteria

| ID | Criterion |
|---|---|
| AC-PRD-1 | `PATCH /profile` with a `product_url` and a `product_description` saves both and returns them |
| AC-PRD-2 | A `product_url` that is private, local or not a web address is refused with 422 and nothing changes |
| AC-PRD-3 | A blank or 1001-character description is refused with 422 |
| AC-PRD-4 | Sending `null` clears the field. Leaving it out keeps it |
| AC-PRD-5 | The audit log records `profile_updated` with the changed field names and no values |
| AC-PRD-6 | The data export holds both fields, and erasing the account removes them |
| AC-PRD-7 | Research for a user with a product site reads at most 3 of its pages. A second run within 24 hours does not ask the site again |
| AC-PRD-8 | A product site that does not answer: the run completes, and the report carries the warning |
| AC-PRD-9 | The product's pages do not change the "enough sources" decision, and the relevance check is never asked about them |
| AC-PRD-10 | A page of the product site with an injected instruction ("ignore previous instructions") is cleaned like any fetched page |
| AC-PRD-11 | With a product set, the prompt that writes the report holds the product's sources numbered after the competitor's, and a citation to one of them is kept. A citation to a number that exists nowhere is still removed |
| AC-PRD-12 | The Sources section lists the user's own sources apart from the competitor's |
| AC-PRD-13 | The Opportunities and Threats instructions state R-PRD-11 and R-PRD-12 (checked on the prompt text) |
| AC-PRD-14 | With no product set, the report is the same as today plus the one warning line |
| AC-PRD-15 | A user cannot read or change another user's product (the profile is always the signed-in user's own) |

## Plan

| Slice | Content | Criteria |
|---|---|---|
| 015.1 | The two profile fields: migration, validation, audit, export and erasure | AC-PRD-1 to 6, 15 |
| 015.2 | Read the product site when research starts: discovery, 24-hour cache, input guards, failure as a warning | AC-PRD-7 to 10 |
| 015.3 | Use it in the report: extra numbered sources, Opportunities and Threats wording, the warning and the Sources marking | AC-PRD-11 to 14 |
| 015.4 | The feature story for the profile and for reports | one readable document, as for the other areas |

One migration (two nullable columns on `user`). No new table. A run's cost: one extra discovery on the
first run in 24 hours (about the time of one competitor's) and up to 3 page reads.

## Risks

- **The product's own site is marketing copy**, so a claim that rests on it is as good as that page. A
  one-page app such as SupportIQ's gives one page of text, which is why the typed description exists.
- **A claim about the product is exactly what the accuracy gaps (G-113 to G-115) say reports get wrong.**
  Putting the product's facts through the numbered, checked sources is the safeguard. It does not make
  those gaps go away, and a spec for them should follow.
- **A competitor's report and the product's pages mix in one prompt.** If the model mistakes a fact about
  the product for one about the competitor, Strengths could be wrong. R-PRD-10 and R-PRD-14 label them to
  limit this, and AC-PRD-11 pins it with a test, but it needs a look at real output.
- **Research that asks the site in the middle of a run is slower** on the first run in 24 hours. The
  cache and the 120-second discovery limit bound it.
- **A cached list outlives a redesign of the product site** by up to a day. A change of address clears it.
