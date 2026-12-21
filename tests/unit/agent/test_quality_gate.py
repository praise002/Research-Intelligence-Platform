"""R-PIP-9 and R-PIP-11: weak reports are retried or flagged."""

import re

import pytest

from src.agent.fakes import FAKE_REPORT, FakeLLM, FakeSearch
from src.agent.graph import run_research
from src.agent.schemas import EvaluationOutput, FactualityOutput
from src.config import settings
from src.exceptions import AgentError
from tests.unit.agent.test_graph import clients, state

LOW = {"coverage": 2, "accuracy": 3, "actionability": 2, "structure": 3}
GOOD = {"coverage": 5, "accuracy": 5, "actionability": 4, "structure": 5}


class Graded(FakeLLM):
    """Grades each attempt with the next scores; the last ones repeat."""

    def __init__(self, *scores: dict) -> None:
        super().__init__()
        self.scores = list(scores)

    async def call_evaluator(self, system_prompt, report):
        await super().call_evaluator(system_prompt, report)
        scores = self.scores.pop(0) if len(self.scores) > 1 else self.scores[0]
        return EvaluationOutput(**scores, feedback=f"Add actions {len(self.roles)}.")


class Writing(FakeLLM):
    """Returns the given reports in turn; the last one repeats."""

    def __init__(self, *reports: str) -> None:
        super().__init__()
        self.reports = list(reports)

    async def call_formatter(self, system_prompt, analysis):
        await super().call_formatter(system_prompt, analysis)
        return self.reports.pop(0) if len(self.reports) > 1 else self.reports[0]


class Checked(FakeLLM):
    def __init__(self, *verdicts: str) -> None:
        super().__init__()
        self.verdicts = list(verdicts)

    async def call_factuality_check(self, system_prompt, report):
        await super().call_factuality_check(system_prompt, report)
        verdict = self.verdicts.pop(0) if len(self.verdicts) > 1 else self.verdicts[0]
        hint = None if verdict == "clean" else "Remove the SECRET-HINT claim."
        return FactualityOutput(verdict=verdict, correction_hint=hint)


def prompts_of(llm: FakeLLM, role: str) -> list[str]:
    return [p for r, p in zip(llm.roles, llm.prompts, strict=True) if r == role]


def warning_lines(report: str) -> list[str]:
    return [line for line in report.splitlines() if line.startswith("> **Warning:**")]


async def test_run_research_good_report_has_no_retry_or_warning():
    llm = Graded(GOOD)

    result = await run_research(state(), clients(llm=llm))

    assert llm.roles.count("synthesis") == 1
    assert result["eval_retry_count"] == 0
    assert warning_lines(result["report_content"]) == []
    assert result["report_content"].startswith("## Executive Summary")


async def test_run_research_low_score_retries_with_feedback_to_both_writers():
    llm = Graded(LOW, GOOD)

    result = await run_research(state(), clients(llm=llm))

    assert result["eval_retry_count"] == 1
    first, second = prompts_of(llm, "synthesis")
    feedback = re.search(r"Add actions \d+\.", second)
    assert feedback and "<previous_feedback>" not in first
    assert feedback.group() in prompts_of(llm, "formatter")[1]
    assert warning_lines(result["report_content"]) == []


async def test_run_research_low_score_stops_at_the_limit_and_warns():
    """AC-PIP-5."""
    llm = Graded(LOW)

    result = await run_research(state(), clients(llm=llm))

    attempts = settings.MAX_EVAL_RETRIES + 1
    assert llm.roles.count("synthesis") == attempts
    assert llm.roles.count("evaluator") == attempts
    assert result["eval_retry_count"] == settings.MAX_EVAL_RETRIES
    [warning] = warning_lines(result["report_content"])
    assert "quality" in warning
    # The score is internal and never shown.
    assert str(result["quality_score"]) not in result["report_content"]
    assert "## Executive Summary" in result["report_content"]


@pytest.mark.parametrize(
    ("report", "problem"),
    [
        ("## Executive Summary\nShort [1].\n## SWOT\nx\n## Trends\ny", "too short"),
        (FAKE_REPORT.replace("[1]", ""), "no source citations"),
        (FAKE_REPORT.replace("## Trends", "## Outlook"), "trends"),
    ],
    ids=["short", "uncited", "section-missing"],
)
async def test_run_research_failed_output_check_retries_despite_a_good_score(
    report, problem
):
    llm = Writing(report, FAKE_REPORT)

    result = await run_research(state(), clients(llm=llm))

    assert result["eval_retry_count"] == 1
    assert problem in prompts_of(llm, "synthesis")[1]
    assert warning_lines(result["report_content"]) == []


async def test_run_research_output_check_still_failing_is_warned():
    llm = Writing(FAKE_REPORT.replace("## Trends", "## Outlook"))

    result = await run_research(state(), clients(llm=llm))

    assert result["eval_retry_count"] == settings.MAX_EVAL_RETRIES
    [warning] = warning_lines(result["report_content"])
    assert "trends" in warning


@pytest.mark.parametrize(
    ("written", "kept"),
    [
        ("Claim [99].", "Claim."),
        ("Claim [1, 42, 2].", "Claim [1][2]."),
        ("Claim [2-4].", "Claim [2][3][4]."),
        ("Claim [0][1].", "Claim [1]."),
        ("See [the page](https://invented.example/x).", "See the page."),
        ("At https://invented.example/y today.", "At today."),
    ],
)
async def test_run_research_removes_citations_without_a_source(written, kept):
    """AC-PIP-6."""
    report = FAKE_REPORT.replace("## Trends", f"## Trends\n{written}\n")

    result = await run_research(state(), clients(llm=Writing(report)))

    body = result["report_content"].split("## Sources")[0]
    assert f"\n{kept}\n" in body
    assert "invented.example" not in result["report_content"]
    count = len(result["validated_sources"])
    cited = {
        int(n)
        for n in re.findall(
            r"\[(\d+)\]", result["report_content"].split("### Your product")[0]
        )
    }
    assert cited <= set(range(1, count + 1))


async def test_run_research_keeps_a_link_to_a_collected_source():
    link = "[pricing](https://example.com/sample-pricing/1)"
    report = FAKE_REPORT.replace("## Trends", f"## Trends\nSee {link}.\n")

    result = await run_research(state(), clients(llm=Writing(report)))

    assert link in result["report_content"]


async def test_run_research_corrects_an_unsupported_claim_once():
    llm = Checked("fabricated", "clean")

    result = await run_research(state(), clients(llm=llm))

    first, corrected = prompts_of(llm, "formatter")
    assert "SECRET-HINT" in corrected and "SECRET-HINT" not in first
    assert llm.roles.count("factuality") == 2
    assert result["factuality_verdict"] == "clean"
    assert warning_lines(result["report_content"]) == []


async def test_run_research_claim_still_unsupported_is_warned_and_hint_dropped():
    """R-PIP-11: the hint is used once and never stored."""
    llm = Checked("contradicts_source")

    result = await run_research(state(), clients(llm=llm))

    assert llm.roles.count("formatter") == 2
    [warning] = warning_lines(result["report_content"])
    assert "sources" in warning
    assert "SECRET-HINT" not in str(result)


async def test_run_research_ungradable_report_is_returned_with_warning():
    class NoJudge(FakeLLM):
        async def call_evaluator(self, system_prompt, report):
            raise AgentError()

        async def call_factuality_check(self, system_prompt, report):
            raise AgentError()

    result = await run_research(state(), clients(llm=NoJudge()))

    assert result["eval_retry_count"] == 0
    warnings = warning_lines(result["report_content"])
    assert len(warnings) == 2
    assert "## Executive Summary" in result["report_content"]


async def test_run_research_collection_warnings_are_shown_in_the_report():
    class OneFails(FakeSearch):
        async def search(self, query, max_results=5, date_range="month", scope=None):
            from src.exceptions import ServiceError

            if "news" in query:
                raise ServiceError("Search is unavailable")
            return await super().search(query, max_results, date_range, scope)

    result = await run_research(state(), clients(search=OneFails()))

    [warning] = warning_lines(result["report_content"])
    assert "1 of 7 searches failed" in warning


async def test_run_research_few_sources_are_warned(monkeypatch):
    monkeypatch.setattr(settings, "TARGET_SOURCE_COUNT", 3)

    result = await run_research(state(), clients())

    assert any("3 sources" in line for line in warning_lines(result["report_content"]))


async def test_run_research_source_that_cannot_be_summarised_is_dropped():
    class OneRefused(FakeLLM):
        async def call_summariser(self, system_prompt, source_content):
            if "sample-news/1" in source_content:
                raise AgentError()
            return await super().call_summariser(system_prompt, source_content)

    result = await run_research(state(), clients(llm=OneRefused()))

    urls = [s["url"] for s in result["validated_sources"]]
    assert len(urls) == 13
    assert "sample-news/1" not in result["report_content"]
    [warning] = warning_lines(result["report_content"])
    assert "1 of 14 sources could not be summarised" in warning


async def test_run_research_no_source_summarised_fails():
    class AllRefused(FakeLLM):
        async def call_summariser(self, system_prompt, source_content):
            raise AgentError()

    llm = AllRefused()

    with pytest.raises(AgentError):
        await run_research(state(), clients(llm=llm))

    assert "synthesis" not in llm.roles
