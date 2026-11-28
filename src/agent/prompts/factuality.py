from src.agent.prompts.base import DATA_RULE, Prompt, clean


def build_factuality_prompt(*, report: str, sources: str) -> Prompt:
    """
    Output contract: one JSON object and nothing else:
    {"verdict": "clean"|"contradicts_source"|"fabricated",
     "correction_hint": str|null}
    """
    system = f"""You check a report against the source summaries it was written from.
Judge only whether the sources support it, not its style.

Verdicts:
- "clean": every claim is supported by the sources
- "contradicts_source": a claim conflicts with a source
- "fabricated": a claim has no support in any source

When the verdict is not "clean", give one short correction hint.

{DATA_RULE}

Reply with only this JSON object, without explanation or code fences:
{{"verdict": "clean", "correction_hint": null}}"""

    user = (
        f"<report>\n{clean(report)}\n</report>\n\n"
        f"<sources>\n{clean(sources)}\n</sources>"
    )
    return Prompt(system=system, user=user)
