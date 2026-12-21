from src.agent.prompts.base import DATA_RULE, Prompt, clean


def build_factuality_prompt(
    *, report: str, sources: str, has_product: bool = False
) -> Prompt:
    """
    Output contract: one JSON object and nothing else:
    {"verdict": "clean"|"contradicts_source"|"fabricated",
     "correction_hint": str|null}
    """
    own = ""
    if has_product:
        own = (
            "\nSources labelled (your product) support claims about the reader's "
            "own product only. A claim about the competitor does not rest on them. "
            "The product sources are only the start of its pages, so a statement "
            'that "your pages do not mention" something is acceptable and is not '
            "a claim to check: flag it only if a (your product) source does mention "
            "it. A flat statement that the product lacks something is not "
            "supported.\n"
        )
    system = f"""You check a report against the source summaries it was written from.
Judge only whether the sources support it, not its style.

Verdicts:
- "clean": every claim is supported by the sources
- "contradicts_source": a claim conflicts with a source
- "fabricated": a claim has no support in any source

When the verdict is not "clean", give one short correction hint.
{own}
{DATA_RULE}

Reply with only this JSON object, without explanation or code fences:
{{"verdict": "clean", "correction_hint": null}}"""

    user = (
        f"<report>\n{clean(report)}\n</report>\n\n"
        f"<sources>\n{clean(sources)}\n</sources>"
    )
    return Prompt(system=system, user=user)
