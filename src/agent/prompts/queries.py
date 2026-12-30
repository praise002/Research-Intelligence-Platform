from src.agent.prompts.base import DATA_RULE, Prompt, clean


def build_queries_prompt(
    *,
    competitor_name: str,
    competitor_url: str,
    request_type: str,
    year: int,
    retry_context: str = "",
) -> Prompt:
    """
    Output contract: one JSON object and nothing else:
    {"web": [str, str], "news": [str], "social": [str, str]}
    """
    system = f"""You are a competitive intelligence researcher writing search queries
about one competitor of a software company.

Write exactly 5 queries in three channels:
- web (2): pricing, features, product announcements, comparisons
- news (1): press coverage, funding, partnerships, leadership changes
- social (2): customer reviews, complaints and praise, community discussion

Rules:
- Write plain queries of at most 8 words, as a person would type them.
- No search operators: no site:, OR, quotation marks or brackets.
- Put the competitor's name in every query.
- Add the current year where recency matters.
- Prefer queries that surface information a marketing team could act on.
- Request type "alert_scan" means: recent pricing and feature changes only.

{DATA_RULE}

Reply with only this JSON object, without explanation or code fences:
{{"web": ["query", "query"], "news": ["query"], "social": ["query", "query"]}}"""

    user = (
        "<competitor>\n"
        f"Name: {clean(competitor_name)}\n"
        f"URL: {clean(competitor_url)}\n"
        f"Request type: {request_type}\n"
        f"Current year: {year}\n"
        "</competitor>"
    )
    if retry_context:
        user += (
            "\n\nThe earlier queries found too little. Try different angles.\n"
            f"{clean(retry_context)}"
        )
    return Prompt(system=system, user=user)
