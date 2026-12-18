"""The scores of an evaluation run, from openevals' prompts (D15)."""

import re
from collections.abc import Awaitable, Callable
from typing import Protocol

from openevals.llm import create_async_llm_as_judge
from openevals.prompts import ANSWER_RELEVANCE_PROMPT, RAG_GROUNDEDNESS_PROMPT

from src.config import settings
from src.providers.llm_client import JudgeAdapter

# A source cannot close the tags that hold it in the judge's prompt.
_JUDGE_TAGS = re.compile(
    r"<\s*/?\s*(?:context|outputs?|inputs?|example)\b[^>]*>", re.IGNORECASE
)


class JudgeModel(Protocol):
    async def call_judge(self, message: str, response_format: dict) -> str: ...


Evaluator = Callable[[dict, dict], Awaitable[dict]]


def _objective(inputs: dict) -> str:
    return (
        f"Write a competitive intelligence report about {inputs['competitor_name']} "
        f"({inputs['competitor_url']}): its strengths, weaknesses, opportunities "
        "and threats, recent changes, and what to do next."
    )


def _context(inputs: dict) -> str:
    return "\n\n".join(
        f"[{number}] {source['url']}\n{_JUDGE_TAGS.sub('', source['content'])}"
        for number, source in enumerate(inputs["sources"], start=1)
    )


def _evaluator(
    key: str, prompt: str, judge: JudgeModel, fields: Callable[[dict], dict]
) -> Evaluator:
    """Raises when there is no score from 0 to 1, so none is ever made up."""

    async def create(*, messages: list[dict], model: str, response_format: dict):
        text = await judge.call_judge(messages[-1]["content"], response_format)
        return JudgeAdapter.reply(text)

    grade = create_async_llm_as_judge(
        prompt=prompt,
        judge=JudgeAdapter(create),
        model=settings.EVALUATOR_MODEL,
        continuous=True,
        feedback_key=key,
    )

    async def evaluate(inputs: dict, outputs: dict) -> dict:
        result = await grade(outputs=outputs["report"], **fields(inputs))
        score = float(result["score"])
        if not 0 <= score <= 1:
            raise ValueError(f"The judge scored {key} outside 0 to 1: {score}")
        return {"key": key, "score": score, "comment": result.get("comment")}

    evaluate.__name__ = key
    return evaluate


def build_evaluators(judge: JudgeModel) -> list[Evaluator]:
    return [
        # Faithfulness: is the report supported by the collected pages?
        _evaluator(
            "faithfulness",
            RAG_GROUNDEDNESS_PROMPT,
            judge,
            lambda inputs: {"context": _context(inputs)},
        ),
        # Relevance: is the report about what was asked?
        _evaluator(
            "relevance",
            ANSWER_RELEVANCE_PROMPT,
            judge,
            lambda inputs: {"inputs": _objective(inputs)},
        ),
    ]
