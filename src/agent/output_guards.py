"""
Rule-based checks on the formatted report (R-PIP-11). No model is involved.

A failed check sends the report back for another attempt; once the attempts run
out it is delivered with the failure shown as a warning. Too few sources is
only ever a warning.
"""

import re

from src.config import settings
from src.custom_logging import get_logger

log = get_logger(__name__)


# Required section headers — checked case-insensitively
REQUIRED_SECTIONS = [
    "executive summary",
    "swot",
    "trends",
    "sources",
]

_SOURCES_HEADING = re.compile(r"^#{1,6}[ \t]*Sources\b", re.IGNORECASE | re.MULTILINE)

# Citation pattern — matches [1], [2], [12] etc. inline in the report

_CITATION_REGEX = re.compile(r"\[\d+\]")


# Individual guard functions — each returns (passed: bool, message: str)


def _body(report: str) -> str:
    """The report without its list of sources."""
    return _SOURCES_HEADING.split(report)[0]


def check_minimum_length(report: str) -> tuple[bool, str]:
    """A very short report means the writing step left things out."""
    word_count = len(_body(report).split())
    if word_count < settings.MIN_REPORT_WORDS:
        msg = (
            f"Report too short: {word_count} words "
            f"(minimum {settings.MIN_REPORT_WORDS})"
        )
        log.warning("guardrail.output.too_short", word_count=word_count)
        return False, msg
    return True, ""


def check_source_citations(report: str) -> tuple[bool, str]:
    """Every competitive claim must trace back to a source."""
    if not _CITATION_REGEX.search(_body(report)):
        msg = "Report contains no source citations"
        log.warning("guardrail.output.no_citations")
        return False, msg
    return True, ""


def check_required_sections(report: str) -> tuple[bool, str]:
    """Each section needs its own heading; "## Swot analysis" counts."""
    headings = " ".join(
        line for line in report.lower().splitlines() if line.startswith("#")
    )
    missing = [section for section in REQUIRED_SECTIONS if section not in headings]
    if missing:
        msg = f"Report missing required sections: {', '.join(missing)}"
        log.warning("guardrail.output.missing_sections", missing=missing)
        return False, msg
    return True, ""


def check_product_sections(
    report: str, product_name: str, own_numbers: set[int]
) -> tuple[bool, str]:
    """
    Only Opportunities and Threats may mention the user's product or cite its
    sources (G-157, G-158). The sources list is left out of the check.
    """
    allowed = ("opportunities", "threats")
    # A whole word: "Flow" is not in "workflow".
    name = re.compile(rf"(?<!\w){re.escape(product_name)}(?!\w)", re.IGNORECASE)
    heading = ""
    for line in _body(report).splitlines():
        if line.startswith("#"):
            heading = line.lstrip("#").strip().lower()
            continue
        if any(heading.startswith(section) for section in allowed):
            continue
        cited = {int(n) for n in re.findall(r"\[(\d+)\]", line)}
        if name.search(line) or cited & own_numbers:
            log.warning("guardrail.output.product_outside_sections")
            return False, (
                "The product is mentioned outside Opportunities and Threats: "
                "describe only the competitor in the other sections"
            )
    return True, ""


def check_source_count(source_count: int) -> tuple[bool, str]:
    """
    Unlike the other three, this is a WARNING not a FAIL.
    The report still gets delivered — but with a visible notice
    so the user knows to treat it with less confidence.
    Under 5 sources means the research had limited data to work with.
    """
    if source_count < settings.MIN_SOURCE_COUNT:
        msg = (
            f"This report was generated from {source_count} sources "
            f"(recommended minimum: {settings.MIN_SOURCE_COUNT}). "
            "Findings may be incomplete — treat with caution."
        )
        log.info("guardrail.output.low_source_count", source_count=source_count)
        return False, msg
    return True, ""


# Orchestrator


def run_all_output_guards(
    report: str,
    source_count: int,
    product_name: str | None = None,
    own_numbers: set[int] | None = None,
) -> tuple[list[str], list[str]]:
    """
    (failures, warnings). A failure is worth another attempt at the report; a
    warning is not.
    """
    checks = (check_minimum_length, check_source_citations, check_required_sections)
    failures = [
        msg for passed, msg in (check(report) for check in checks) if not passed
    ]
    if product_name and own_numbers:
        passed, message = check_product_sections(report, product_name, own_numbers)
        if not passed:
            failures.append(message)
    count_ok, count_message = check_source_count(source_count)
    warnings = [] if count_ok else [count_message]
    log.info("guardrail.output.checked", failures=failures, warning_count=len(warnings))
    return failures, warnings
