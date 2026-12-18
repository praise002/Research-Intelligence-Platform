# Spec 007: Operate

**Status:** Approved 2026-11-29
**Depends on:** spec 006

## Goal

The platform can be observed, evaluated, kept compliant and deployed.

## Out of scope

The frontend.

## Requirements

| ID | Requirement |
|---|---|
| R-OPS-1 | Admins view job logs with filters |
| R-OPS-2 | One correlation ID follows a request through jobs, logs, Sentry and LangSmith |
| R-OPS-3 | A golden dataset is scored with LangSmith and openevals; prompt versions can be compared |
| R-OPS-4 | Low-scoring and low-rated reports are listed for review |
| R-OPS-5 | Monthly cost is tracked, with an alert at the threshold |
| R-OPS-6 | Reports older than 12 months and old jobs are removed |
| R-OPS-7 | Users can export and delete their data |
| R-OPS-8 | Failures of the database or an external service fail fast and are reported |
| R-OPS-9 | CI passes on GitHub, and the app is deployed to Vercel with Neon and Upstash |

## Acceptance criteria

| ID | Criterion |
|---|---|
| AC-OPS-1 | A non-admin gets 403 on admin routes |
| AC-OPS-2 | One ID finds a job in logs and its trace |
| AC-OPS-3 | An evaluation run reports faithfulness and relevance against set thresholds |
| AC-OPS-4 | Cost crossing the threshold sends one alert |
| AC-OPS-5 | Cleanup removes only expired rows |
| AC-OPS-6 | Export contains all of a user's data; deletion leaves none |
| AC-OPS-7 | CI is green and the preview deployment passes the smoke test |

## Design notes and open questions

- Metrics come from Sentry and LangSmith only; Prometheus does not suit a serverless app (D44).
- No circuit breaker: short timeouts, limited retries and a report to Sentry (D45).
- Trim unused packages before deploying: the install is likely over Vercel's size limit.
- Closes acceptance criteria AC-STB-12 and AC-CNV-6.

## Findings to revisit at evaluation (007.3)

Open on 2026-11-28, from building spec 003. The evidence is two real runs on one competitor, three on
Notion (collection only) and small spot checks, so treat the numbers as starting points.

### Report quality

| ID | Finding | Evidence so far | What to measure or decide |
|---|---|---|---|
| E-1 | The unsupported-claims warning appears even after the one correction | Both full real runs ended `contradicts_source` | Label claims by hand against their sources. Is the checker too strict, or does the writer overreach? The checker sees summaries, not page text |
| E-2 | The quality bar is uncalibrated | Threshold 4.0; the final scores were 4.0 and 4.5; each run needed one retry | Compare grades with human scores on the golden set. Find what causes the first attempt to fail |
| E-3 | The grader is not independent of the writer | Writer, grader and backup are all OpenAI; the backup grader is `gpt-4o-mini` | Compare against a Gemini grader |
| E-4 | Citations can be few or uneven | The first real report cited 4 of 15 sources | Score citation coverage, and whether each citation supports its sentence |
| E-5 | The 500-word minimum may invite padding | Not tested | Check long reports for repetition |

### Sources

| ID | Finding | Evidence so far | What to measure or decide |
|---|---|---|---|
| E-6 | The relevance check is lightly proven | New prompt: 3 of 3 dropped and 5 of 5 kept on 8 sources; one full run dropped 16 correctly | Precision and recall on labelled sources for names such as Notion, Figma and Giga. It reads only the first 400 characters |
| E-7 | Same-name companies reach the report when the check fails | A network fault let several "Giga" businesses through, with a warning | Whether to fail or retry the run instead |
| E-8 | Credibility rules are a hand-written list | Not tested against judgement | Whether dropped and kept sources agree with a reviewer |
| E-9 | Duplicate threshold is a guess | 0.92; one duplicate in the real runs, closest other pair 0.86 | Label near-duplicate pairs |
| E-10 | Similar-query cache rarely helps | 0.90 not yet seen hitting in a real run | Hit rate and wrong reuse; drop it if it stays unused |
| E-11 | The injection filter is pattern matching | Unit tests only | Adversarial pages |
| E-12 | The source type can be wrong | A competitor's own blog was labelled social | Type by address, not by the search that found it |
| E-13 | Good sources are lost | 18 to 23 of 34 to 38 pages unreadable; search redirect links cannot be used; Bluesky posts for ordinary words are off-topic | Which losses matter to report quality |

### Cost and operation

| ID | Finding | Evidence so far | What to measure or decide |
|---|---|---|---|
| E-14 | Cost is logged, not stored (stored since 007.2, D47) | About 7 US cents of model cost per run; search and Firecrawl credits are not totalled | Store per job (R-OPS-5) |
| E-15 | Prices are maintained by hand | `LLM_PRICES`; `gemini-3.8-flash` doubles on 2027-01-01 | Review on each model change |
| E-16 | Network faults degrade runs and traces | One run lost two checks; trace uploads failed at times | Retry policy and alerts (R-OPS-8) |

## Tasks

Slices 007.x in [the checklist](../checklist.md), which tracks progress.
