"""AC-OPS-3 (R-OPS-3): an evaluation run scores faithfulness and relevance."""

import json
import uuid

import pytest

from src.agent.fakes import FakeLLM
from src.config import settings
from src.providers.usage import measure_usage, record_usage

SOURCE = {
    "url": "https://acme.example/pricing",
    "source_type": "website",
    "content": "Acme team plan costs $12 per user each month. Setup takes minutes.",
    "credibility_score": 1.0,
}


def snapshot(slug: str = "acme", name: str = "Acme", facts: list | None = None):
    return {
        "slug": slug,
        "competitor_name": name,
        "competitor_url": f"https://{slug}.example",
        "captured_at": "2026-11-29T12:00:00Z",
        "sources": [SOURCE],
        "known_facts": facts or [],
    }


def write(folder, data: dict) -> None:
    (folder / f"{data['slug']}.json").write_text(json.dumps(data))


class Judge:
    """Answers like a model asked to grade, with the score set for each metric."""

    def __init__(self, faithfulness=0.95, relevance=0.9) -> None:
        self.scores = {"faithfulness": faithfulness, "relevance": relevance}
        self.messages: list[str] = []
        self.formats: list[dict] = []

    async def call_judge(self, message: str, response_format: dict) -> str:
        self.messages.append(message)
        self.formats.append(response_format)
        metric = "faithfulness" if "<context>" in message else "relevance"
        score = self.scores[metric]
        if isinstance(score, Exception):
            raise score
        record_usage("evaluator", input_tokens=10, output_tokens=2, cost_usd=0.001)
        return json.dumps({"reasoning": f"{metric} checked", "score": score})


def load(folder):
    from src.evals.dataset import load_snapshots

    return load_snapshots(folder)


def silent_langsmith():
    """A LangSmith client that sends nothing; tracing happens even offline."""
    from langsmith import Client

    class Silent(Client):
        def create_run(self, *args, **kwargs) -> None:
            self.runs.append(kwargs.get("name") or (args[0] if args else ""))

        def update_run(self, *args, **kwargs) -> None:
            return None

    client = Silent(api_key="test", auto_batch_tracing=False)
    client.runs = []
    return client


async def run(folder, judge=None, llm=None):
    from src.evals.runner import evaluate_snapshots

    return await evaluate_snapshots(
        load(folder),
        llm or FakeLLM(),
        judge or Judge(),
        client=silent_langsmith(),
        upload=False,
    )


def test_load_snapshots_reads_every_file_in_name_order(tmp_path):
    write(tmp_path, snapshot("zeta", "Zeta"))
    write(tmp_path, snapshot("acme"))

    assert [item.slug for item in load(tmp_path)] == ["acme", "zeta"]


@pytest.mark.parametrize(
    "change",
    [{"sources": []}, {"competitor_name": ""}, {"slug": "../escape"}],
    ids=["no_sources", "no_name", "unsafe_slug"],
)
def test_load_snapshots_refuses_a_bad_file(tmp_path, change: dict):
    (tmp_path / "bad.json").write_text(json.dumps(snapshot() | change))

    with pytest.raises(ValueError, match="bad.json"):
        load(tmp_path)


def test_dataset_name_changes_with_the_sources_only(tmp_path):
    from src.evals.dataset import Snapshot, dataset_name

    base = Snapshot.model_validate(snapshot())
    with_fact = Snapshot.model_validate(
        snapshot(facts=[{"fact": "Costs $12", "source_url": SOURCE["url"]}])
    )
    changed = Snapshot.model_validate(snapshot(name="Acme Two"))

    assert dataset_name([base]) == dataset_name([with_fact])
    assert dataset_name([base]) != dataset_name([changed])
    assert with_fact.known_facts[0].verified is False


class FakeDatasets:
    """The part of the LangSmith client that syncing uses."""

    def __init__(self) -> None:
        self.examples: dict[str, list] = {}
        self.created: list[str] = []

    def has_dataset(self, *, dataset_name: str) -> bool:
        return dataset_name in self.examples

    def create_dataset(self, dataset_name: str, **_) -> None:
        self.created.append(dataset_name)
        self.examples[dataset_name] = []

    def list_examples(self, *, dataset_name: str):
        class Saved:
            def __init__(self, data: dict) -> None:
                self.id = data["id"]

        return [Saved(data) for data in self.examples[dataset_name]]

    def create_examples(self, *, dataset_name: str, examples: list) -> None:
        self.examples[dataset_name].extend(examples)


def test_sync_dataset_creates_each_example_once(tmp_path):
    from src.evals.dataset import Snapshot, sync_dataset

    client = FakeDatasets()
    items = [Snapshot.model_validate(snapshot())]

    first = sync_dataset(client, items)
    second = sync_dataset(client, items)

    assert first == second
    assert client.created == [first]
    [example] = client.examples[first]
    assert example["inputs"]["competitor_name"] == "Acme"
    assert example["inputs"]["sources"][0]["url"] == SOURCE["url"]
    assert isinstance(example["id"], uuid.UUID)


async def test_write_report_uses_only_the_saved_sources():
    from src.evals.dataset import Snapshot
    from src.evals.runner import write_report

    llm = FakeLLM()

    result = await write_report(Snapshot.model_validate(snapshot()).inputs(), llm)

    assert llm.roles == ["summariser", "synthesis", "formatter", "factuality"] + [
        "evaluator"
    ]
    assert SOURCE["url"] in result["report"]
    assert "did not meet" not in result["report"]  # no warnings added by code
    assert "Only 1" not in result["report"]


async def test_evaluate_reports_both_scores_against_their_thresholds(tmp_path):
    write(tmp_path, snapshot("acme"))
    write(tmp_path, snapshot("zeta", "Zeta"))
    judge = Judge(faithfulness=0.95, relevance=0.9)

    with measure_usage() as usage:
        report = await run(tmp_path, judge)

    assert report.passed
    faithfulness, relevance = report.metrics
    assert (faithfulness.name, faithfulness.threshold) == ("faithfulness", 0.90)
    assert (relevance.name, relevance.threshold) == ("relevance", 0.85)
    assert faithfulness.mean == pytest.approx(0.95)
    assert relevance.mean == pytest.approx(0.9)
    assert faithfulness.scores == {"acme": 0.95, "zeta": 0.95}
    graded = [message for message in judge.messages if "<context>" in message]
    assert all(SOURCE["content"] in message for message in graded)
    assert any("Zeta" in message for message in judge.messages)
    assert judge.formats[0]["type"] == "json_schema"
    assert usage.cost_usd == pytest.approx(0.004)  # four judgements


@pytest.mark.parametrize(
    "judge",
    [Judge(faithfulness=0.89), Judge(relevance=0.84)],
    ids=["unfaithful", "irrelevant"],
)
async def test_evaluate_below_a_threshold_fails(tmp_path, judge: Judge):
    write(tmp_path, snapshot())

    report = await run(tmp_path, judge)

    assert not report.passed


@pytest.mark.parametrize("bad", [RuntimeError("judge down"), 7.0], ids=["down", "wild"])
async def test_evaluate_never_passes_an_unscored_example(tmp_path, bad):
    write(tmp_path, snapshot())

    report = await run(tmp_path, Judge(faithfulness=bad))

    faithfulness = report.metrics[0]
    assert faithfulness.unscored == ["acme"]
    assert faithfulness.mean is None
    assert not report.passed


async def test_evaluate_a_report_that_cannot_be_written_is_unscored(tmp_path):
    from src.exceptions import AgentError

    class Down(FakeLLM):
        async def call_synthesis(self, system_prompt: str, sources: str) -> str:
            raise AgentError("model down")

    write(tmp_path, snapshot())
    judge = Judge()

    report = await run(tmp_path, judge, Down())

    assert judge.messages == []
    assert [metric.unscored for metric in report.metrics] == [["acme"], ["acme"]]
    assert not report.passed


async def test_evaluate_without_snapshots_is_refused(tmp_path):
    with pytest.raises(ValueError, match="No snapshots"):
        await run(tmp_path)


def test_experiment_metadata_names_prompt_versions_and_models():
    from src.evals.runner import experiment_metadata

    metadata = experiment_metadata()

    assert metadata["judge_model"] == settings.EVALUATOR_MODEL
    assert metadata["synthesis_model"] == settings.SYNTHESIS_MODEL
    assert metadata["checker_model"] == settings.CHECKER_MODEL
    versions = metadata["prompt_versions"]
    assert {"summaries", "synthesis", "report", "factuality"} <= set(versions)
    assert versions == experiment_metadata()["prompt_versions"]


async def test_call_judge_uses_the_evaluator_model_without_fallback():
    from openai import APIConnectionError

    from src.exceptions import AgentError
    from src.providers.llm_client import LLMClient

    class Down(LLMClient):
        def __init__(self) -> None:
            super().__init__()
            self.roles: list[str] = []

        async def _call(self, role, *args, **kwargs):
            self.roles.append(role)
            raise APIConnectionError(request=None)

    client = Down()

    with pytest.raises(AgentError):
        await client.call_judge("grade this", {"type": "json_schema"})

    assert client.roles == ["evaluator"]
    await client.close()


@pytest.mark.parametrize("answer, agreed", [("yes", True), ("y", False), ("", False)])
def test_confirmed_needs_the_word_yes(monkeypatch, answer: str, agreed: bool):
    from src.evals.pipes import confirmed

    monkeypatch.setattr("builtins.input", lambda _: answer)

    assert confirmed("Spend credits?", assume_yes=False) is agreed
    assert confirmed("Spend credits?", assume_yes=True) is True
