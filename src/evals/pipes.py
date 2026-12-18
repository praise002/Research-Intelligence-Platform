"""Small helpers for the evaluation commands."""

import re


def confirmed(question: str, assume_yes: bool) -> bool:
    """For commands that spend credits: only the whole word counts."""
    if assume_yes:
        return True
    return input(f"{question} Type yes to go on: ").strip().lower() == "yes"


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "competitor"
