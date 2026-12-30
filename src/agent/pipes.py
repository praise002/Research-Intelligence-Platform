from collections.abc import Mapping, Sequence


def reference_for(saved_pages: Sequence[str], sources: Sequence[Mapping]) -> str:
    """
    The text of the competitor's first-ranked saved page among `sources`, or
    nothing when none of them was read. It shows the relevance check what the
    company is, so a page about another company with the same name can be told apart.
    """
    by_url = {source["url"]: source["content"] for source in sources}
    for url in saved_pages:
        if url in by_url:
            return by_url[url]
    return ""
