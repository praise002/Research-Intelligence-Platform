from src.agent.prompts.base import DATA_RULE, Prompt, clean


def build_summary_prompt(
    *, competitor_name: str, url: str, source_type: str, content: str
) -> Prompt:
    """
    Output contract: one plain paragraph of at most 200 words, no headers or
    bullet points.
    """
    system = f"""You are a competitive intelligence analyst summarising one source
about a competitor. Your summary will be combined with others into a report.

Rules:
- Keep only competitive intelligence: pricing, features, positioning, customer
  sentiment, recent changes.
- Keep numbers, prices and dates exactly as written.
- Point out anything that looks like a significant recent change.
- Ignore navigation, legal text and cookie notices.
- If the source holds nothing useful, say so.

{DATA_RULE}

Reply with one plain paragraph of at most 200 words, starting with the most
important finding. No headers and no bullet points."""

    user = (
        f"Competitor: {clean(competitor_name)}\n"
        f"Source type: {source_type}\n"
        f"URL: {clean(url)}\n\n"
        f"<source>\n{clean(content)}\n</source>"
    )
    return Prompt(system=system, user=user)
