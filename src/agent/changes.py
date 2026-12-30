"""
The deterministic parts of an alert scan: which sources are new, and which of
the model's changes become alerts.
"""

import hashlib
import re

from src.agent.schemas import ChangesOutput
from src.agent.state import Change
from src.utils.text import remove_control_characters

MAX_SUMMARY_CHARS = 500
# Mail programs turn addresses into links; the only link sent is the source's.
LINK = re.compile(r"(?:\b[a-z][a-z0-9+.-]*://|\bwww\.)\S+", re.IGNORECASE)
# A name ending like a domain, alone or in an email address. It may be a company's
# own name, so it is kept but written so that nothing links it.
DOMAIN = re.compile(r"(?:[\w-]+\.)+[^\W\d_]{2,}")


def fingerprint(content: str) -> str:
    """The same for two readings that differ only in spacing."""
    return hashlib.sha256(" ".join(content.split()).encode()).hexdigest()


def _tidy(summary: str) -> str:
    # Controls go first: one inside an address would hide it from the patterns.
    text = LINK.sub("", remove_control_characters(summary))
    text = DOMAIN.sub(lambda found: found.group().replace(".", "[.]"), text)
    return " ".join(text.split())[:MAX_SUMMARY_CHARS].rstrip()


def _comparable(summary: str) -> str:
    return " ".join(summary.split()).casefold()


def accepted_changes(
    output: ChangesOutput, urls: list[str], known: list[str], limit: int
) -> list[Change]:
    """
    `urls` are the sources as numbered in the prompt, from 1. A change that names
    no such source, says nothing, or repeats an alert is dropped.
    """
    seen = {_comparable(summary) for summary in known}
    changes: list[Change] = []
    for found in output.changes:
        summary = _tidy(found.summary)
        if not summary or not 1 <= found.source <= len(urls):
            continue
        if _comparable(summary) in seen:
            continue
        seen.add(_comparable(summary))
        changes.append(
            Change(
                signal_type=found.type.value,
                summary=summary,
                source_url=urls[found.source - 1],
            )
        )
    return changes[:limit]
