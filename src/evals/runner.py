"""
An evaluation run (R-OPS-3, AC-OPS-3): the current prompts and models write a
report from each snapshot, a judge scores it, and each score's average is held
against its threshold. LangSmith keeps each run as an experiment, labelled with
the prompt and model versions, so runs on one dataset can be compared.
"""

import hashlib
import uuid
from dataclasses import dataclass
from pathlib import Path
from statistics import fmean

from langgraph.graph import END, START, StateGraph
from langsmith import aevaluate
from langsmith.schemas import Example

from src.agent.clients import ResearchClients, ResearchLLM
from src.agent.graph import route_after_evaluation
from src.agent.nodes import ResearchNodes
from src.agent.state import ResearchState, Source, new_state
from src.config import settings
from src.evals.dataset import Snapshot, dataset_name, example_id, sync_dataset
from src.evals.evaluators import JudgeModel, build_evaluators
from src.research.enums import TriggerSource

PROMPTS = Path(__file__).resolve().parents[1] / "agent" / "prompts"
CONCURRENCY = 2  # reports written at once


def thresholds() -> dict[str, float]:
    return {
        "faithfulness": settings.EVAL_FAITHFULNESS_THRESHOLD,
        "relevance": settings.EVAL_RELEVANCE_THRESHOLD,
    }


@dataclass(frozen=True)
class MetricResult:
    name: str
    threshold: float
    scores: dict[str, float]  # by snapshot
    unscored: list[str]

    @property
    def mean(self) -> float | None:
        return fmean(self.scores.values()) if self.scores else None

    @property
    def passed(self) -> bool:
        """An example without a score is never taken as passing."""
        return not self.unscored and (self.mean or 0) >= self.threshold


@dataclass(frozen=True)
class EvalReport:
    dataset: str
    experiment: str
    metrics: list[MetricResult]

    @property
    def passed(self) -> bool:
        return all(metric.passed for metric in self.metrics)


def experiment_metadata() -> dict:
    """What produced the reports. A prompt's version changes with its file."""
    versions = {
        path.stem: hashlib.sha256(path.read_bytes()).hexdigest()[:8]
        for path in sorted(PROMPTS.glob("*.py"))
        if path.stem != "__init__"
    }
    return {
        "prompt_versions": versions,
        "summary_model": settings.QUERY_GENERATOR_MODEL,
        "synthesis_model": settings.SYNTHESIS_MODEL,
        "checker_model": settings.CHECKER_MODEL,
        "grader_model": settings.EVALUATOR_MODEL,
        "judge_model": settings.EVALUATOR_MODEL,
    }


async def write_report(inputs: dict, llm: ResearchLLM) -> dict:
    """
    The research steps after collection, on saved sources. The report is taken
    before warnings are added, which are not claims about the competitor.
    """
    # These steps use the model only.
    nodes = ResearchNodes(
        ResearchClients(llm=llm, search=None, extractor=None, deduplicator=None)  # type: ignore[arg-type]
    )
    graph = StateGraph(ResearchState)
    graph.add_sequence(
        [
            nodes.summarise_sources,
            nodes.synthesise,
            nodes.format_report,
            nodes.check_factuality,
            nodes.evaluate_report,
        ]
    )
    graph.add_edge(START, "summarise_sources")
    graph.add_conditional_edges(
        "evaluate_report",
        route_after_evaluation,
        {"synthesise": "synthesise", "finalise_report": END},
    )

    state = new_state(
        competitor_id=uuid.uuid4(),
        competitor_name=inputs["competitor_name"],
        competitor_url=inputs["competitor_url"],
        user_id=uuid.uuid4(),
        job_id=uuid.uuid4(),
        trigger_source=TriggerSource.api,
    )
    state["validated_sources"] = [
        Source(summary="", **source) for source in inputs["sources"]
    ]
    result = await graph.compile().ainvoke(state, {"recursion_limit": 100})
    return {
        "report": result["report_content"],
        "factuality_verdict": result["factuality_verdict"],
        "quality_score": result["quality_score"],
        "retries": result["eval_retry_count"],
    }


async def evaluate_snapshots(
    snapshots: list[Snapshot],
    llm: ResearchLLM,
    judge: JudgeModel,
    *,
    client=None,
    upload: bool = True,
    label: str = "report",
) -> EvalReport:
    """`upload=False` keeps everything on this machine, for tests."""
    if not snapshots:
        raise ValueError("No snapshots to evaluate")
    if upload:
        data = name = sync_dataset(client, snapshots)
    else:
        name = dataset_name(snapshots)
        data = [
            Example(id=example_id(name, item.slug), inputs=item.inputs())
            for item in snapshots
        ]

    async def target(inputs: dict) -> dict:
        return await write_report(inputs, llm)

    results = await aevaluate(
        target,
        data=data,
        evaluators=build_evaluators(judge),
        experiment_prefix=label,
        metadata=experiment_metadata(),
        max_concurrency=CONCURRENCY,
        client=client,
        upload_results=upload,
    )
    scores: dict[str, dict[str, float]] = {metric: {} for metric in thresholds()}
    async for row in results:
        slug = row["example"].inputs["slug"]
        for result in row["evaluation_results"]["results"]:
            if result.key in scores and result.score is not None:
                scores[result.key][slug] = float(result.score)
    return EvalReport(
        dataset=name,
        experiment=results.experiment_name,
        metrics=[
            MetricResult(
                name=metric,
                threshold=threshold,
                scores=scores[metric],
                unscored=sorted(
                    item.slug for item in snapshots if item.slug not in scores[metric]
                ),
            )
            for metric, threshold in thresholds().items()
        ],
    )
