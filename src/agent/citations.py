"""
Every citation in a report must point to a collected source (AC-PIP-6). Plain
code enforces it: numbers without a source and addresses that were never
collected are removed, whatever the model wrote.
"""

import re

# One or more adjacent groups such as [1], [2, 3] or [4-6], not a link's text
_CITATIONS = re.compile(r"([ \t]*)((?:\[\d+(?:\s*[,–-]\s*\d+)*\](?!\())+)")
_NUMBER_OR_RANGE = re.compile(r"(\d+)(?:\s*[–-]\s*(\d+))?")
_ADDRESS = r"https?://(?:[^()\s<>\[\]]|\([^()\s]*\))+"
_LINK = re.compile(rf"\[([^\]]*)\]\(\s*({_ADDRESS})[^)]*\)")
# An address on its own, not the target of a link
_BARE_ADDRESS = re.compile(rf"([ \t]*)(?<!\]\()<?({_ADDRESS})>?")


def _keep_numbered(text: str, count: int) -> tuple[str, int]:
    removed = 0

    def rewrite(match: re.Match) -> str:
        nonlocal removed
        numbers: list[int] = []
        for first, last in _NUMBER_OR_RANGE.findall(match.group(2)):
            low, high = int(first), int(last or first)
            found = range(max(low, 1), min(high, count) + 1)
            removed += not found or low < 1 or high > count
            numbers.extend(n for n in found if n not in numbers)
        if not numbers:
            return ""
        return match.group(1) + "".join(f"[{n}]" for n in numbers)

    return _CITATIONS.sub(rewrite, text), removed


def _keep_collected_addresses(text: str, urls: set[str]) -> tuple[str, int]:
    removed = 0

    def link(match: re.Match) -> str:
        nonlocal removed
        if match.group(2) in urls:
            return match.group()
        removed += 1
        return match.group(1)

    def bare(match: re.Match) -> str:
        nonlocal removed
        address = match.group(2).rstrip(".,;:!?")
        if address in urls:
            return match.group()
        removed += 1
        return match.group(2)[len(address) :]  # keep the sentence's punctuation

    return _BARE_ADDRESS.sub(bare, _LINK.sub(link, text)), removed


def remove_unsupported_citations(report: str, urls: list[str]) -> tuple[str, int]:
    """
    `urls` are the collected sources in citation order. Returns the cleaned
    report and how many citations were removed.
    """
    text, addresses = _keep_collected_addresses(report, set(urls))
    text, numbers = _keep_numbered(text, len(urls))
    return text, addresses + numbers
