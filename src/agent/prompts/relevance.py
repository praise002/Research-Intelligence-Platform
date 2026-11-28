from src.agent.prompts.base import DATA_RULE, Prompt, clean


def build_relevance_prompt(
    *, competitor_name: str, competitor_url: str, sources: list[tuple[str, str]]
) -> Prompt:
    """
    `sources` are (url, opening text) pairs, numbered from 1.
    Output contract: one JSON object and nothing else:
    {"unrelated": [number, ...]}
    """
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

{DATA_RULE}

Reply with only this JSON object, without explanation or code fences, listing
the numbers of the unrelated sources:
{{"unrelated": []}}"""

    listed = "\n\n".join(
        f"[{number}] {clean(url)}\n{clean(text)}"
        for number, (url, text) in enumerate(sources, start=1)
    )
    user = (
        "<competitor>\n"
        f"Name: {clean(competitor_name)}\n"
        f"URL: {clean(competitor_url)}\n"
        "</competitor>\n\n"
        f"<sources>\n{listed}\n</sources>"
    )
    return Prompt(system=system, user=user)
