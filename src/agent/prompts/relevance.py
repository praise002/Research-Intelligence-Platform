from src.agent.prompts.base import DATA_RULE, Prompt, clean
from src.config import settings

REFERENCE_CHARS = settings.RELEVANCE_REFERENCE_CHARS

COMPARISON_RULE = """
The reference is the opening text of the company's own page.
A source is also unrelated when it describes a different company or product with
the same name, even if its text is plausible. Compare what it does, who it sells to
and how it names itself with the reference.
Keep a source that names the company's own address or brand as the reference does.
Keep a source you cannot settle, because losing a real source costs more than
keeping a doubtful one.
"""


def build_relevance_prompt(
    *,
    competitor_name: str,
    competitor_url: str,
    sources: list[tuple[str, str]],
    reference: str = "",
) -> Prompt:
    """
    `sources` are (url, opening text) pairs, numbered from 1. `reference` is the
    opening text of the competitor's own page; with it, a source about another
    company that shares the name is unrelated too.
    Output contract: one JSON object and nothing else:
    {"unrelated": [number, ...]}
    """
    comparison = COMPARISON_RULE if reference else ""
    system = f"""You filter sources gathered for research on one company. Judge
every numbered source on its own and decide whether it says something about that
company, the one at the given URL.

A source is unrelated when:
- it is about another company, even if it mentions similar topics such as
  funding, pricing or leadership
- it uses the company's name as an ordinary word, a nickname, a pun or the name
  of something else, such as a person, a political group or a collectible
- it is general advice that never discusses the company

Keep reviews, comparisons, news and discussions that say something about the
company or its product.
{comparison}
{DATA_RULE}

Reply with only this JSON object, without explanation or code fences, listing
the numbers of the unrelated sources:
{{"unrelated": []}}"""

    listed = "\n\n".join(
        f"[{number}] {clean(url)}\n{clean(text)}"
        for number, (url, text) in enumerate(sources, start=1)
    )
    shown = (
        f"<reference>\n{clean(reference)[:REFERENCE_CHARS]}\n</reference>\n\n"
        if reference
        else ""
    )
    user = (
        "<competitor>\n"
        f"Name: {clean(competitor_name)}\n"
        f"URL: {clean(competitor_url)}\n"
        "</competitor>\n\n"
        f"{shown}"
        f"<sources>\n{listed}\n</sources>"
    )
    return Prompt(system=system, user=user)
