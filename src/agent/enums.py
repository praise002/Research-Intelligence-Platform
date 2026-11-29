from enum import StrEnum


class ResearchStep(StrEnum):
    """The parts of the research graph that each run in one queued job step."""

    gather = "gather"  # one round: queries, sources, validation
    summarise = "summarise"
    write = "write"  # analysis and report
    check = "check"  # claims against sources
    evaluate = "evaluate"  # grade, then finish or ask for a rewrite
    scan = "scan"  # the whole of an alert scan: sources, then changes
