from src.agent.output_guards import run_all_output_guards
from src.config import settings


def test_output_guards_use_configured_source_minimum(monkeypatch):
    monkeypatch.setattr(settings, "MIN_SOURCE_COUNT", 2)

    _, warnings = run_all_output_guards("short", source_count=2)

    assert warnings == []


LONG = "Giga sells to large teams and says so on its pages. " * 120


def report_with(summary="", trends="") -> str:
    return (
        f"## Executive Summary\n{LONG} {summary} [1]\n\n## SWOT Analysis\n"
        "### Strengths\nStrong [1].\n### Weaknesses\nWeak [1].\n"
        "### Opportunities\nSupportIQ can use this [3].\n"
        "### Threats\nSupportIQ may lose deals [3].\n\n"
        f"## Trends\nMore of the same [1]. {trends}\n\n"
        "## Sources\n[1] https://giga.ai\n\n### Your product\n[3] https://s.example"
    )


def run(report: str):
    return run_all_output_guards(
        report, source_count=9, product_name="SupportIQ", own_numbers={2, 3}
    )


def test_the_product_in_opportunities_and_threats_only_passes():
    failures, _ = run(report_with())

    assert failures == []


def test_a_citation_of_the_product_outside_its_sections_fails():
    """G-158: the first leak cited the product's page in Trends."""
    failures, _ = run(report_with(trends="Keep it simple [2], [3]."))

    assert any("Opportunities and Threats" in failure for failure in failures)


def test_the_products_name_outside_its_sections_fails():
    failures, _ = run(report_with(summary="SupportIQ can win here."))

    assert any("Opportunities and Threats" in failure for failure in failures)


def test_no_product_means_no_such_check():
    failures, _ = run_all_output_guards(
        report_with(summary="SupportIQ can win here."), source_count=9
    )

    assert failures == []


def test_a_short_product_name_inside_another_word_is_not_a_mention():
    """verify finding 1: "Flow" must not fail on "workflow"."""
    report = report_with(summary="It sells a workflow tool and is paid monthly.")

    failures, _ = run_all_output_guards(
        report.replace("SupportIQ", "Flow"),
        source_count=9,
        product_name="Flow",
        own_numbers={2, 3},
    )

    assert failures == []


def test_the_product_name_as_a_whole_word_still_fails_in_any_case():
    report = report_with(summary="Then FLOW wins.").replace("SupportIQ", "Flow")

    failures, _ = run_all_output_guards(
        report, source_count=9, product_name="Flow", own_numbers={2, 3}
    )

    assert any("Opportunities and Threats" in failure for failure in failures)
