from src.agent.prompts.base import DATA_RULE, Prompt, clean


def build_synthesis_prompt(
    *,
    competitor_name: str,
    sources: str,
    feedback: str = "",
    product_name: str | None = None,
) -> Prompt:
    """
    Output contract: plain analysis grouped by theme, with inline citations such
    as [1] that match the numbered sources. No report headings.
    """
    own = ""
    if product_name:
        own = f"""
Some sources are labelled (your product): they are facts about {clean(product_name)},
the reader's own product. Attribute them only to {clean(product_name)}, and
never to {clean(competitor_name)}. Compare the two only where both have evidence. A source
that does not mention something is not evidence that {clean(product_name)} lacks it.
Write about {clean(competitor_name)} alone under the themes below, and put nothing
about {clean(product_name)} in them. Then end with one part headed 'Against {clean(product_name)}'
holding every comparison, and nothing about {clean(product_name)} anywhere else.
"""
    system = f"""You are a senior competitive intelligence analyst. Analyse the
numbered source summaries and write a raw, evidenced analysis of the competitor.
A later step formats it, so write no markdown headings and no SWOT structure.

Evidence rules:
- Give the evidence first, then what it means.
- Cite inline as [1], [2], matching the source numbers.
- Where sources contradict each other, say so.
- Leave out any claim you cannot trace to a source.
- Flag uncertainty whenever you infer.
{own}
Cover these themes where there is evidence, and skip the rest: pricing, product,
customer sentiment, market position.

The test: what should a marketing team know about this competitor now, based
only on these sources?

{DATA_RULE}"""

    user = (
        f"Competitor: {clean(competitor_name)}\n\n"
        f"<sources>\n{clean(sources)}\n</sources>"
    )
    if feedback:
        user += (
            "\n\nA reviewer rejected the last report. Address this feedback:\n"
            f"<previous_feedback>\n{clean(feedback)}\n</previous_feedback>"
        )
    return Prompt(system=system, user=user)
