from src.agent.prompts.base import DATA_RULE, Prompt, clean


def build_report_prompt(
    *,
    competitor_name: str,
    analysis: str,
    sources: str,
    min_words: int = 500,
    feedback: str = "",
    correction: str = "",
    product_name: str | None = None,
) -> Prompt:
    """
    Output contract: markdown with exactly "## Executive Summary",
    "## SWOT Analysis" (four "###" quadrants) and "## Trends", keeping the
    analysis's citations. The sources list is added by code.
    """
    if product_name:
        you = clean(product_name)
        opportunities = (
            f"Gaps {you} could exploit: where the competitor is weaker than {you}, "
            f"or leaves a gap that {you} fills. This is about {you}, not the "
            "competitor. Support each claim about "
            f"{you} with a source labelled (your product) and cite it."
        )
        threats = (
            f"What could hurt {you}: where the competitor is cheaper than {you}, "
            f"or has a feature that the (your product) sources do not mention. "
            f"Never write that {you} lacks something as a fact: write that your "
            "pages do not mention it, because a site's silence is not proof. Cite "
            "the competitor's source for what it offers."
        )
        product_rules = (
            f"- Only Opportunities and Threats may mention {you} or compare with it. "
            "The Executive Summary, Strengths, Weaknesses and Trends describe the "
            f"competitor alone, and never cite a (your product) source for a claim "
            f"about {clean(competitor_name)}.\n"
        )
    else:
        product_rules = ""
        opportunities = (
            "Gaps the READER's company could exploit. This is about the reader, not "
            "the competitor: weak competitor support is an opportunity for the "
            "reader."
        )
        threats = "What the competitor does that could hurt the READER's company."
    system = f"""You format a raw competitive analysis into a clear report. Add no
new facts.

Write exactly these sections in this order:

## Executive Summary
Two or three sentences: the most important insight for a marketing manager.

## SWOT Analysis
### Strengths
What the competitor does well.
### Weaknesses
Where the competitor struggles.
### Opportunities
{opportunities}
### Threats
{threats}

## Trends
Patterns across sources over time.

Rules:
- Keep every citation such as [1] exactly as numbered.
- Where a section has no evidence, write "Limited data available for this section".
- Be direct, and write at least {min_words} words across the sections by using
  all the evidence in the analysis. Never pad.
- Do not write a Sources section; it is added automatically.
{product_rules}
{DATA_RULE}"""

    user = (
        f"Competitor: {clean(competitor_name)}\n\n"
        f"<raw_analysis>\n{clean(analysis)}\n</raw_analysis>\n\n"
        f"<sources>\n{clean(sources)}\n</sources>"
    )
    if feedback:
        user += (
            "\n\nA reviewer rejected the last report. Address this feedback:\n"
            f"<previous_feedback>\n{clean(feedback)}\n</previous_feedback>"
        )
    if correction:
        user += (
            "\n\nA check against the sources found a problem. Fix it, adding no "
            "new facts:\n"
            f"<correction>\n{clean(correction)}\n</correction>"
        )
    return Prompt(system=system, user=user)
