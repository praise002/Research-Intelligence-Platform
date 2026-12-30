"""The graph split into steps does the same work as one run of it."""

import json

import pytest

from src.agent.fakes import FakeLLM
from src.agent.graph import run_research
from src.agent.schemas import EvaluationOutput
from src.agent.steps import run_step, state_from_json, state_to_json
from src.config import settings
from tests.unit.agent.test_graph import clients, state


class HarshJudge(FakeLLM):
    async def call_evaluator(self, system_prompt: str, report: str):
        self._record("evaluator", system_prompt, report)
        return EvaluationOutput(
            coverage=2, accuracy=2, actionability=2, structure=2, feedback="Weak."
        )


async def run_in_steps(initial, step_clients):
    """Saved and restored between steps, as a job does it."""
    saved, step, taken = state_to_json(initial), "gather", []
    while step:
        taken.append(str(step))
        restored = state_from_json(json.loads(json.dumps(saved)))
        result, step = await run_step(step, restored, step_clients)
        saved = state_to_json(result)
    return state_from_json(saved), taken


@pytest.mark.parametrize("llm_class", [FakeLLM, HarshJudge])
async def test_run_step_by_step_matches_one_graph_run(llm_class):
    initial = state()
    whole_llm, split_llm = llm_class(), llm_class()

    whole = await run_research(initial, clients(llm=whole_llm))
    split, _ = await run_in_steps(initial, clients(llm=split_llm))

    assert split == whole
    assert sorted(split_llm.roles) == sorted(whole_llm.roles)


async def test_run_step_retries_make_the_most_steps_a_job_can_take():
    _, taken = await run_in_steps(state(), clients(llm=HarshJudge()))

    retries = settings.MAX_EVAL_RETRIES
    assert taken == ["gather", "summarise"] + ["write", "check", "evaluate"] * (
        retries + 1
    )


def test_state_to_json_drops_characters_the_database_refuses():
    initial = state()
    initial["warnings"] = ["a\x00b", "half \ud800 emoji \U0001f600"]
    initial["seen_urls"] = ["https://x.example/\x00"]

    saved = state_to_json(initial)

    assert saved["warnings"] == ["ab", "half  emoji \U0001f600"]
    assert saved["seen_urls"] == ["https://x.example/"]
    restored = state_from_json(saved)
    assert restored["job_id"] == initial["job_id"]
    assert restored["trigger_source"] is initial["trigger_source"]
