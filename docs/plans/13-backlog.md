# Backlog: in the design or the gaps, but in no spec

| | |
|---|---|
| **Status** | **Not built, not planned. Listed 2026-11-29 so each can be accepted or dropped** |
| **Source** | `DESIGN_SPEC.md`, [KNOWN_GAPS](../KNOWN_GAPS.md), this review |
| **Goal** | Nothing promised is forgotten by accident |

## Promised by the design

| # | Item | Today | Recommendation | Size | Decision |
|---|---|---|---|---|---|
| B-01 | Trends over time across reports | Not built (F-06) | Build after evaluation exists | medium | |
| B-02 | Tell the user a competitor may have rebranded when nothing recent is found | Job fails silently | Build as an email after repeated empty runs, with F-01's fix | small | |
| B-03 | One cached scrape shared by all users watching the same company | Pages and exact searches are shared; the similar-query cache is per competitor record | Leave until two users overlap | small | |
| B-04 | Prompts with few-shot examples | None | Test in [10](10-evaluation.md) | small | |
| B-05 | Human review before delivering a report scoring 3.0 to 3.9 | Replaced by automatic delivery with warnings (D8) | Drop | — | |
| B-06 | Success measures: 15 or more sources, 30 minutes, under $2, 99% scheduled success, 80% good ratings | Not measured (the real runs kept 9 sources, about 7 cents) | Report them from [09](09-observability-cost.md) | small | |
| B-07 | Frontend (seven pages) | Not in this repository (D9) | Separate project; it must render report Markdown safely (G-29) | large | |
| B-08 | Alerts within 5 minutes | Daily scans (D5, D34) | Keep dropped; revisit with revenue | — | |

## Raised while building

| # | Item | Gap | Recommendation | Size | Decision |
|---|---|---|---|---|---|
| B-09 | Resend a report, and tell the user an email failed | G-10, G-45 | Build before real users | small | |
| B-10 | Change or remove a rating | G-24 | Build | small | |
| B-11 | Show the next scheduled run | G-62 | Build | small | |
| B-12 | Filter, mark read and delete alerts | G-76 | With the frontend | small | |
| B-13 | Turn alerts off without pausing reports | G-72 | Build | small | |
| B-14 | Retry a failed page discovery | G-40 | With [02](02-competitors.md) P3 | small | |
| B-15 | Limits per user or plan | G-59, F-08 | Build before real users | medium | |
| B-16 | Search by relevance and competitor name | G-18, G-19 | Later | small | |

## Change log

| Date | What changed |
|---|---|
| 2026-11-29 | First list |
