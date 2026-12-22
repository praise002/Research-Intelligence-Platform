# ARCIP research agent: product requirements

| | |
|---|---|
| **Status** | Draft for owner review, updated 2026-12-22. Written from the code, specs 003, 004, 007, 013, 014 and 015, the first evaluation (2026-11-29) and three real runs on 2026-12-21 |
| **Covers** | The research agent: finding and reading sources, writing a competitor report for the user's product, checking it, and scanning for changes for alerts. It does not cover accounts, billing, schedules, email delivery or the admin routes |
| **Numbers from** | Recorded results with their dates. A target marked *proposed* is for the owner to confirm. Nothing here comes from real user traffic: no user has used it yet |

## 1. Job and limits

**Job.** Be the competitive analyst for a small marketing team. Given a competitor and the user's own product, it reads the competitor's saved pages, searches the web, news, reviews and community sites, and writes one cited report: executive summary, a SWOT whose Opportunities and Threats compare the competitor with the user's product, and trends. A second, smaller job watches the competitor's pages and news and raises alerts when something changes.

**It never:**
- states a fact that no collected source supports. A claim carries a citation `[n]`; code, not the model, writes the Sources list and removes any citation or web address that was not collected (R-PIP, AC-PIP-6).
- reports on a different company. A page about another company with a similar name, or one that uses the name as a word, is dropped before the model sees it. This is the least reliable limit today (see 4 and 3).
- treats the user's product as the competitor. The product's description and pages are numbered after the competitor's sources, labelled "(your product)", and never count toward "enough sources" (R-PRD-13, R-PRD-15).
- says the user's product *lacks* something as a fact. A missing feature is worded "your pages do not mention it", because a quiet website is not proof (R-PRD-17).
- puts the product anywhere except Opportunities and Threats (G-157, closed 2026-12-21).
- obeys instructions found in a page, a description or a search result. Fetched text is data. Instruction-like lines are removed and emails, phone numbers and handles are redacted before any model sees it (R-GRD).
- fetches a private or local address, or follows a redirect to one (`safe_http`, spec 001).
- invents a source count, a score or a date. The quality score is internal and never shown in the report.
- stays silent about weak material. Anything the reader should know (unreadable pages, too few sources, an unread product site, a product left undescribed, unsupported claims, an unchecked or ungraded report) is a warning at the top of the report.

## 2. Tools and data

| | Used by the agent |
|---|---|
| Data | The competitor (name, address, up to 5 saved pages ranked by value), the user's product (name, website, description) and the user's plan. Never another user's data: every query is scoped to the signed-in user, and another user's resource is a 404 |
| Collection | Serper search (web, news), two fixed searches written in code (G2, Capterra and Trustpilot; Reddit), Hacker News, Bluesky, direct page fetch with Firecrawl as a backup. Up to 3 pages of the product's own site in the first round, chosen by the same discovery as a competitor's and cached for a day |
| Models | Queries and source summaries: `gpt-5.4-nano` (`QUERY_GENERATOR_MODEL`). The relevance and factuality checks: `gpt-5.4-mini` (`CHECKER_MODEL`, since 2026-12-21). Analysis and report writing: `gpt-5.4-mini` (`SYNTHESIS_MODEL`). Grading: `gpt-6.1-terra` (`EVALUATOR_MODEL`), a different model from the writer. Backup if the writer fails: `gpt-4o-mini`. Embeddings for duplicates: `text-embedding-3-small`. All called directly (OpenAI) |
| Memory | None between runs, apart from the saved pages and the scans' record of what was seen. A running job's state is a checkpoint that exists only until it finishes (spec 004) |
| Source text | Framed as data inside tags, never as instructions (`DATA_RULE`) |
| Limits per run | At most 3 gather rounds (`MAX_RESEARCH_LOOPS`), at most 15 sources (`TARGET_SOURCE_COUNT`), 2 rewrites (`MAX_EVAL_RETRIES`), 270 s per step, 60 s per model call, 3 attempts per step |
| Plans | Runs per day: free 5, paid 30. Products: free 1, paid 5. Competitors: one account-wide limit |
| Cost | Recorded per job (model calls, tokens, search and page-read credits) and summed for an admin alert at `COST_ALERT_THRESHOLD` ($400 a month). The cost of one report is **not yet measured** (see 3) |

## 3. What "good" means

| Measure | Target | Last recorded | Where it comes from |
|---|---|---|---|
| A citation points at a source that was collected | 100% | 100% by design (code removes the rest); unit tests | `tests/unit/agent` |
| Report faithful to its sources (openevals judge, average over the golden set) | 0.90 or more | **0.897** on 2026-12-21 (giga 0.88, notion 0.91, zendesk 0.90), up from 0.873 on 2026-11-29, still under the bar. The judge named speculation and claims wider than their source (G-113). The bar has not been compared with human judgement (G-105) | `evals/`, LangSmith |
| Report relevant to what a marketing manager needs | 0.85 or more | Recorded in the same run; the judge found no distinct next-steps section in two reports (G-118) | same |
| Wrong-company sources kept | 0 | **Not 0 before 2026-12-21** (checks moved to a stronger model that day; seen in one full real run on 2026-12-21: 12 sources, none from another company that was read). A different product named Giga AI passed the check and was reported as Giga (G-115, 2026-11-29). A photo-award page on `giga.global` passed on 2026-12-21. Two of three real Giga reports on 2026-12-21 contained a source about something else | evaluation notes; real runs |
| Unsupported claim flagged in the report | Every one the judge finds | **Not met.** The in-app check said "clean" for all three reports in which the judge found unsupported claims (G-114). The opposite also happens: the warning "may not be supported" appeared on two of three real runs on 2026-12-21 and what it flagged was not captured, so its cause is unknown. It may be noisy as well as blind | same |
| Product kept to Opportunities and Threats | 100% of reports | Before the analysis prompt fix: 0 of 2 (G-157). After it: 4 of 5 real reports (Giga twice, Forethought, Pylon); Helply put two sentences in Trends (G-158). Since then code checks it (a report that mentions or cites the product elsewhere is rewritten, then warned); on the seven saved reports it flags exactly the three that leaked and passes the four that did not. Five reports on four competitors is not a rate | real runs, 2026-12-21 |
| A gap in the product worded as "your pages do not mention it" | 100% | The first and third real reports used "mentions" wording and stated no flat lack (the second was not read for this). Prompt text is tested; behaviour is read by hand | same |
| Alert scan reports only real changes | *proposed* 90% | Not measured (G-106: the evaluation covers writing from saved sources, not collection) | |
| Cost per alert scan | Not set | **Model cost $0.002 to $0.004 per scan, mean about $0.003**, over 8 real scans of 4 competitors on 2026-12-22 (always 2 model calls: relevance and change detection; 4,600 to 11,800 input tokens). Each scan also makes 3 searches and reads 1 to 3 pages with Firecrawl; at list prices that adds about $0.007 to $0.014 (see the cost estimate under the report row), so a scan is about $0.01 to $0.02 in all. A scan a day is about $0.09 of model cost per competitor per month. Run from a script, not through the job queue; the second scan of each competitor did not show the saved fingerprints at work (a flaw in how the script carried them over), so a steady-state saving is not measured | script, `measure_usage` |
| Time to a finished report | *proposed* under 3 minutes | 71 to 128 seconds over the same 7 jobs | `job` table |
| Cost per report | Not set | **Model cost $0.027 to $0.079, mean about $0.05**, over 7 real jobs on 2026-12-21 (4 Giga, Forethought, Pylon, Helply): 21 to 32 model calls and 31,000 to 90,000 input tokens each. Search used 3 to 7 calls and page reading 0 to 4 Firecrawl credits per job; at list prices (2026-12-22, from search results, not the vendors' pages: Serper about $1 per 1,000 searches in a $50 pack; Firecrawl Hobby $19 for 5,000 credits, about $0.004 a credit) that adds about $0.01 to $0.02, so a cold report is about $0.06 to $0.10 in all. For a user with 4 competitors, weekly reports (about 17 a month, roughly $1.30) plus a daily scan on each (about 120 a month, roughly $1.20 to $2.20) come to about $2.50 to $3.50 a month in usage. Firecrawl is a flat monthly fee, and that usage is about 270 credits, inside the free 1,000. Serper's smallest pack is $50 | `job` table |
| Runs per day respected | 100% | Covered by integration tests | spec 011 |

Numbers come from one evaluation run and three real reports about one competitor. They show how the agent behaves on that case, not in general. A real baseline needs more competitors and human-read reports.

## 4. Failure modes and how each is caught

| Failure | Caught by | Result |
|---|---|---|
| Injection or personal data in fetched text, the description or a product page | Input guards before any model (`input_guards.py`): injection lines dropped, contact details redacted | Cleaned text goes on. Whole sources can be discarded |
| A source about another company or something else | A relevance check on the first 400 characters, one call on `CHECKER_MODEL` (`gpt-5.4-mini`) | Dropped. The earlier small model **missed cases** (G-115, a photo award, a quiz site, a payments company); replayed on saved inputs the new one kept none of the wrong ones. Not yet seen in a full real run. If the check itself fails, sources are kept and a warning is added |
| A low-value or duplicate source | Fixed credibility rules on the address (below 0.5 dropped); vector similarity 0.92 or more dropped | Dropped |
| Too few sources | Up to 3 rounds of new queries. Under 5 kept: a warning. None at all: the job fails and no report is written | Warning, or a failed job |
| An unsupported claim | A second call compares the report with the summaries; one correction with a one-use hint that is never stored | Report corrected once. If still unsupported: warning. Found 2026-12-21: it flagged the "your pages do not mention" wording because it holds only the first 1500 characters of the product pages. The check now accepts that wording and runs on `CHECKER_MODEL`; replayed on three saved checks it cleared the two false flags and still caught a planted false claim |
| A citation or address that does not exist | Code removes it (`remove_unsupported_citations`) | Removed |
| A report too short, uncited or missing a section | Output rules | Rewritten with the feedback, up to 2 times, then returned with a warning |
| A weak report | The grader (average of coverage, accuracy, actionability, structure under 4.0) | Rewritten; ungraded reports are returned with a warning |
| The product leaking into other sections, or its page cited for the competitor | The report and analysis prompts (G-157), then a code check on the finished report (G-158), matching the product name as a whole word ("Flow" is not in "workflow") | Rewritten up to 2 times, then returned with a warning |
| The product's site cannot be read | Treated as a warning, never a failure (R-PRD-12) | Report goes on, with a warning |
| Nothing known about the product | A "Describe your product" warning (R-PRD-18) | Prompts as before |
| Research asked for before the competitor's own pages are found | A single request is refused with 409 `competitor_not_ready` while the search is under way (under 15 minutes), and uses no run. "Run now" leaves that competitor out. A scheduled run includes it, with a warning that its pages were still being found | The pages are the most reliable facts, so a manual run waits for them; an unattended run cannot be asked again, so it runs and says why it is weaker |
| The competitor's search for its own pages failed | Research is allowed; the report opens with a warning that its own pages could not be found | Search results alone |
| The writer model fails | Retries with backoff, then the backup model | Report from the backup; the model used is not shown (G-107) |
| A step times out or crashes | Checkpoint and queue redelivery, 3 attempts | Resumes; then marks the job failed |
| One user floods the service | Daily run limit, checked before any model call | 429, no model call |
| Page or search text leaks to a third party | Logs hold ids only; traces hold metadata | See the privacy notes (G-120) |
| A wrong date or stale fact in a source | Not caught. | Open: sources are not dated or compared for freshness |

## 5. How it behaves

**Voice.** Direct and evidence first: the fact, then what it means for the reader. A marketing manager should be able to act on it. No padding (at least 500 words, never more than the evidence supports), no headings the format does not call for, no hedging for its own sake.

**Say what is known.** Where a section has no evidence, it writes "Limited data available for this section". Where sources disagree, it says so. Inference is labelled as inference.

**Opportunities.** Where the competitor is weaker than the product, or leaves a gap the product fills. Each claim about the product cites a "(your product)" source.

**Threats.** Where the competitor is cheaper than the product, or has a feature the product's facts do not mention. The competitor's own source backs what it offers. What the product's pages do not mention is worded as that, not as a lack.

**One part for the product.** The analysis keeps every comparison in one "Against <product>" part; the report uses it only for Opportunities and Threats. Strengths, Weaknesses and Trends describe the competitor alone.

**Sources.** Numbered competitor sources first, then the user's own under "Your product". The list is written by code.

**Alert scans.** A scan reads the competitor's saved pages and a news search, keeps what changed since last time, and raises at most `MAX_ALERTS_PER_SCAN` (5) alerts. It does not read the product's site and writes no full report.

## 6. When it declines or stops

| Situation | What the user sees |
|---|---|
| The competitor has no readable pages and search finds nothing | A failed job and no report |
| Research requested while the competitor's pages are still being found | `competitor_not_ready` (409), nothing started, no run used. A scheduled run goes ahead with a warning |
| The competitor's search for its pages failed | A report with a warning that its own pages could not be found |
| Fewer than 5 sources | A report with a warning at the top |
| The product's site cannot be read | A report with a warning; the description alone is used |
| No product detail at all | A report with the "Describe your product" warning |
| The report could not be checked or graded | A report with a warning that says so |
| Daily run limit reached | 429 `Retry-After`; no work done |
| The model or search service is down | The job retries, then fails; nothing partial is saved as a report |

There is no human in the loop before a report is shown: it is the user's own report, rated by them afterwards (1 to 5 stars). A low rating puts it on the admin review list.

## 7. Evals and when to re-run them

| Eval | Proves | Re-run when |
|---|---|---|
| Unit and integration tests with fake models | Order of steps, numbering, citation removal, warnings, guards, prompt text | Every run of the suite |
| Golden-set evaluation (`evals/`, openevals, LangSmith, saved competitor snapshots) | Faithfulness and relevance of reports written from saved sources | A prompt or model changes; before a release touching them |
| Real run on the dev app | The wording in a real report (see the three 2026-12-21 runs) | A prompt that shapes a section changes |
| Collection evals | Relevance, duplicate and source choices | **Do not exist yet** (G-106) |

Every run with real model calls needs the owner's go-ahead and a cost estimate.

## 8. Open before this is trusted

1. **The fact check still misses subtle overreach.** On the three golden reports (2026-12-21) it said `clean` for all while the judge scored 0.88, 0.91 and 0.90 for misattributed numbers and predictions beyond the sources (G-114). The original 2026-11-29 reports were not kept, so those exact cases cannot be replayed. Mean faithfulness 0.897 is just under the 0.90 bar (G-113): decide whether to tighten the writer or to lower the bar after a human has read them.
2. **Wrong-company sources** can still pass when a page is about another product with the same name and a plausible text. Since spec 016 the relevance check is shown 600 characters of the competitor's own page and drops a same-named page that is not that company. On an invented set it dropped the plausible same-name pages in 5 of 6 draws and kept every real page; on the saved real batches it changed nothing, and one real Giga report had no obvious wrong source. That is a direction, not a rate, and a person has not read the sources (G-115).
3. **Cost per report** now has list prices for search and page reading, but they come from search results, not the vendors' pages or your accounts. Not checked: that the app's counts match what Serper and Firecrawl bill, whether embedding calls are in the job cost, and what a query for more than 10 results costs (2 credits). It covers one competitor set, and repeat runs are cheaper because of caching.
4. **A human reading.** Seven reports on four competitors exist for you to read in `rough/reports-2026-12-21-giga-for-supportiq/` (and three golden reports with the judge's comment on each). A person has to mark which claims are wrong before the 0.90 bar can be trusted (G-105). I cannot do this part.
5. **The product's wider facts.** The SupportIQ PRD (revenue signals, voice, WhatsApp, outcome pricing, African market) goes beyond what its public site says. The agent can only use what the user writes in the description or what the site shows, so a longer description is the way to give it more.

## 9. Out of scope

Human review before a report is shown. Live chat. Voice. Scoring answer quality online in production. Changing prompts, models or limits in this document.
