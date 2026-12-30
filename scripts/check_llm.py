"""
One real, short call to the configured model of each role, with its tokens and
cost. Spends API credits, so it is run by hand only.

    venv/bin/python -m scripts.check_llm              # every role
    venv/bin/python -m scripts.check_llm evaluator    # only the named roles
"""

import asyncio
import sys

from openai import APIError

from src.custom_logging import setup_logging
from src.providers.llm_client import LLMClient, QueryGeneratorOutput

TEXT_PROMPT = "Reply in one short sentence."
JSON_PROMPT = (
    'Reply with only this JSON shape: {"web": ["q", "q"], "news": ["q"], '
    '"social": ["q", "q"]}'
)

# role, system prompt, token limit setting
CHECKS = (
    ("query_generator", JSON_PROMPT, "MAX_TOKENS_QUERIES"),
    ("synthesis", TEXT_PROMPT, "MAX_TOKENS"),
    ("evaluator", TEXT_PROMPT, "MAX_TOKENS_EVALUATION"),
    ("fallback", TEXT_PROMPT, "MAX_TOKENS_SUMMARY"),
)


async def main(roles: list[str]) -> int:
    from src.config import settings

    setup_logging()
    client = LLMClient()
    failures = 0
    # Calls each role directly, so a fallback cannot hide a broken primary model.
    for role, system_prompt, limit in CHECKS:
        if roles and role not in roles:
            continue
        try:
            text = await client._call(
                role, system_prompt, "Competitor: Example Ltd", getattr(settings, limit)
            )
            if role == "query_generator":
                QueryGeneratorOutput.model_validate_json(text)
            elif not text.strip():
                raise ValueError("empty reply")
            print(f"OK   {role}")
        except (APIError, ValueError) as exc:
            failures += 1
            status = getattr(exc, "status_code", None)
            # An authentication message can echo part of the key.
            detail = "authentication failed" if status in (401, 403) else str(exc)
            print(f"FAIL {role}: {type(exc).__name__} {status or ''} {detail[:400]}")
    await client.close()
    return 1 if failures else 0


if __name__ == "__main__":
    known = [role for role, _, _ in CHECKS]
    if unknown := set(sys.argv[1:]) - set(known):
        sys.exit(f"Unknown role: {', '.join(unknown)}. Roles: {', '.join(known)}")
    sys.exit(asyncio.run(main(sys.argv[1:])))
