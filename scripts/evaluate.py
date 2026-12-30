"""
Evaluate report quality on the golden dataset, in LangSmith. Spends API credits,
so it asks first and is run by hand only.

    docker compose exec api python -m scripts.evaluate [--label my-change] [--yes]

Exits 0 only when every snapshot was scored and both averages meet their
thresholds.
"""

import argparse
import asyncio
import sys

from langchain_core.tracers.langchain import wait_for_all_tracers
from langsmith import Client

from src.config import settings
from src.custom_logging import setup_logging
from src.evals.dataset import SNAPSHOTS, load_snapshots
from src.evals.pipes import confirmed
from src.evals.runner import EvalReport, evaluate_snapshots
from src.providers.llm_client import LLMClient
from src.providers.usage import measure_usage
from src.tracing import configure_tracing


def show(report: EvalReport) -> None:
    print(f"\ndataset: {report.dataset}\nexperiment: {report.experiment}\n")
    for metric in report.metrics:
        mean = "none" if metric.mean is None else f"{metric.mean:.3f}"
        verdict = "PASS" if metric.passed else "FAIL"
        print(f"{verdict}  {metric.name}: {mean} (threshold {metric.threshold:.2f})")
        for slug, score in sorted(metric.scores.items()):
            print(f"        {slug}: {score:.3f}")
        for slug in metric.unscored:
            print(f"        {slug}: not scored")


async def main(label: str, assume_yes: bool) -> int:
    if not configure_tracing():
        print("Set LANGCHAIN_TRACING_V2=true and LANGCHAIN_API_KEY first.")
        return 1
    snapshots = load_snapshots()
    if not snapshots:
        print(f"No snapshots in {SNAPSHOTS}. See scripts/capture_golden.py.")
        return 1
    sources = sum(len(item.sources) for item in snapshots)
    print(
        f"{len(snapshots)} competitor(s), {sources} saved sources. Writes a report "
        f"for each with {settings.SYNTHESIS_MODEL} and "
        f"{settings.QUERY_GENERATOR_MODEL}, then judges it twice with "
        f"{settings.EVALUATOR_MODEL}."
    )
    if not confirmed("This spends API credits.", assume_yes):
        print("Nothing was run.")
        return 1

    setup_logging()
    llm = LLMClient()
    try:
        with measure_usage() as usage:
            report = await evaluate_snapshots(
                snapshots,
                llm,
                llm,
                client=Client(api_key=settings.LANGCHAIN_API_KEY),
                label=label,
            )
    finally:
        await llm.close()
        wait_for_all_tracers()
    show(report)
    unpriced = (
        f" (+{usage.unpriced_calls} calls without a price)"
        if usage.unpriced_calls
        else ""
    )
    print(f"\nmodel calls: {usage.calls}  cost: ${usage.cost_usd:.4f}{unpriced}")
    return 0 if report.passed else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", default="report", help="names the experiment")
    parser.add_argument("--yes", action="store_true", help="do not ask")
    arguments = parser.parse_args()
    sys.exit(asyncio.run(main(arguments.label, arguments.yes)))
