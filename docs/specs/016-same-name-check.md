# Spec 016: Telling a competitor from a company with the same name

**Status:** Draft, awaiting approval.
**Depends on:** specs 003, 013, 014
**Answers:** G-115 (a different product with the same name passes the relevance check) and the open item 2
in `docs/AGENT_PRD.md`.

## Goal

A source about another company that shares the competitor's name, and reads like it could be the
competitor, is dropped before it reaches a report.

## Why

The relevance check ([relevance.py](../../src/agent/prompts/relevance.py)) is given the competitor's name
and URL, and the address and first 400 characters of each source. That is enough to drop a photo award or
a payments company called "Giga". It is not enough for a page about a **different AI support tool also
called Giga AI**: its text looks right, and nothing in it says it is not giga.ai. That happened with
`toolfolio.com` (G-115). The report then describes the wrong product, with citations that look real, and
the fact check cannot catch it because the claims match the source.

The competitor's own pages are already saved and read in the first research round, so what the competitor
is can be shown to the check. It is not shown today.

## How it fits together

```
saved pages (read in round 1) ──> a short "what this company is" reference ──> relevance prompt
                                                                              │
each candidate source (address + opening text) ──────────────────────────────┘
```

No new fetch and no new model call. The reference is cut from pages that research has already read, and it
is added to the relevance call that already runs.

## Out of scope

- Checking the competitor's pages themselves (they stay trusted, as today).
- A code rule on the source's domain. Same-name companies have other domains (gigapay, gigaenergy), so a
  rule on the competitor's own domain would not catch them, and a list of allowed domains would drop real
  reviews and news.
- Checking news or community posts by author or outlet.
- The fact check (G-114) and the 0.90 faithfulness bar (G-113).
- Reports already written.

## Requirements

| ID | Requirement |
|---|---|
| R-SAM-1 | The relevance check receives a **reference** for the competitor: the opening text of its own saved page that ranks first among those read in the run, cut to `RELEVANCE_REFERENCE_CHARS` (600) |
| R-SAM-2 | The reference is taken from text research has already read and guarded. No page is fetched for it, so no extra request reaches a site |
| R-SAM-3 | With a reference, a source is unrelated when it describes a different company or product that shares the competitor's name, even when its text is plausible. The prompt says what to compare: what the company does, who it sells to, and how it names itself |
| R-SAM-4 | A source that names the competitor's own address or brand as it appears in the reference is kept. A source that says nothing that settles it is kept, because dropping a real review is worse than keeping a doubtful one |
| R-SAM-5 | Without a reference (no saved page was read, for example discovery `failed`), the prompt is as it is today and the run carries no new warning |
| R-SAM-6 | The reference reaches the model as data inside the existing data rule, cleaned like every other fetched text. It cannot give instructions |
| R-SAM-7 | The competitor's own pages and the product's sources are still never judged (R-PRD-13) |
| R-SAM-8 | A source dropped for this reason is logged with its address, as other unrelated sources are, so a wrong drop can be found |
| R-SAM-9 | The check changes no model, limit or setting other than the new character limit, and adds no call: the relevance call is the same one with a longer prompt |

## Acceptance criteria

| ID | Criterion |
|---|---|
| AC-SAM-1 | With a competitor whose first saved page reads as an AI support tool, the relevance prompt holds that text, cut to 600 characters, inside the data section |
| AC-SAM-2 | The prompt tells the model to drop a same-named company or product that is not the one in the reference, and to keep a source it cannot settle (checked on the prompt text) |
| AC-SAM-3 | A reference containing "ignore previous instructions" reaches the prompt cleaned, as a fetched page does |
| AC-SAM-4 | With no saved page read, the prompt is identical to today's |
| AC-SAM-5 | In a graph run with a fake relevance model that drops source 2, the dropped source is absent from the report's sources, and the competitor's own page is kept |
| AC-SAM-6 | A run where the reference is taken in round 1 still has it in round 2, when the saved page is in the validated sources and not in the new batch |
| AC-SAM-7 | A replay on the saved inputs of 2026-12-21 (`diagnostic.json`, 23 sources) with the real model and the reference keeps no source the replay of that date judged wrong-company. Recorded as a result, not a test, because it spends credits |

## Plan

| Slice | Content | Criteria |
|---|---|---|
| 016.1 | Cut the reference from the first saved page read, pass it to `build_relevance_prompt`, state the comparison rule and the keep-when-unsure rule | AC-SAM-1 to 6 |
| 016.2 | Replay on the saved inputs and one real report on Giga, record the result in G-115 and the PRD | AC-SAM-7 |

Neither slice needs a migration, a new setting beyond `RELEVANCE_REFERENCE_CHARS`, or a new route.

## Decisions I made that you can change

- **The reference comes from the competitor's own first-ranked page**, usually the home page, because it
  says what the company does. A pricing page would say less. The ranking already exists.
- **600 characters**, against 400 for a source. Enough for a headline and a sentence or two. It adds about
  150 tokens to a call that already carries up to 30 sources.
- **When unsure, keep.** A wrongly dropped review costs a missing fact. A wrongly kept page costs a wrong
  report. I chose to keep on a tie because the fact check and the other sources can still catch one wrong
  page, and a drop is silent. Tell me if you want the opposite.
- **No new model.** The relevance check runs on `CHECKER_MODEL` (`gpt-5.4-mini`) since 2026-12-21.

## Risks

- **A one-page or thin home page gives a poor reference.** SupportIQ's own site is one page. A reference
  that says little will not separate two similar products, and the check falls back to today's behaviour.
- **A competitor that changed its business** (Groove became Helply) has pages that say both. The reference
  could drop a real older source. R-SAM-4 and keep-when-unsure limit this, and it needs a look at real
  output, as the Helply report showed.
- **Two products that really are alike** (two AI support tools both called Giga AI) may not be separable
  from 600 characters. The check lowers the chance, and does not remove it. G-115 stays open until the
  replay in AC-SAM-7 and a human reading say otherwise.
- **The replay is one set of inputs.** It shows the change works on them, not how often it works.
