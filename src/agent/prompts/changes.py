from src.agent.prompts.base import DATA_RULE, Prompt, clean


def build_changes_prompt(
    *,
    competitor_name: str,
    report: str,
    known_alerts: list[str],
    sources: list[tuple[str, str]],
) -> Prompt:
    """
    `sources` are (url, text) pairs, numbered from 1.
    Output contract: one JSON object and nothing else:
    {"changes": [{"type": "pricing" | "feature" | "news" | "social",
                  "summary": str, "source": int}]}
    """
    system = f"""You watch one company for its competitor. You are given the last
research report on the company, the alerts already sent about it, and sources
that are new or have changed. Name only important changes that the report and
the earlier alerts do not already cover:
- pricing: a price, plan, limit or free tier changed
- feature: a significant product or feature was launched, changed or withdrawn
- news: major company news, such as funding, an acquisition, layoffs, an outage,
  a security incident or a legal case
- social: a clear and widespread shift in what customers say

Do not report wording or layout edits, dates, banners, minor updates, single
opinions, other companies, or anything already known, even if worded
differently. Report nothing you cannot read in a source. Most days there is
nothing to report.

For each change give its type, one or two plain sentences saying what changed,
without links, and the number of the source that shows it.

{DATA_RULE}

Reply with only a JSON object of this shape, without explanation or code fences:
{{"changes": [{{"type": "pricing", "summary": "...", "source": 1}}]}}
When nothing important changed, reply {{"changes": []}}"""

    known = "\n".join(f"- {clean(alert)}" for alert in known_alerts) or "None"
    listed = "\n\n".join(
        f"[{number}] {clean(url)}\n{clean(text)}"
        for number, (url, text) in enumerate(sources, start=1)
    )
    user = (
        f"<competitor>\nName: {clean(competitor_name)}\n</competitor>\n\n"
        f"<report>\n{clean(report)}\n</report>\n\n"
        f"<known_alerts>\n{known}\n</known_alerts>\n\n"
        f"<sources>\n{listed}\n</sources>"
    )
    return Prompt(system=system, user=user)
