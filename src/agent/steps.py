"""
The research graph one step at a time (R-JOB-4). Each step is a small graph over
the same nodes and routes, so the state merges as in a single run; the state is
saved between steps.
"""

from langgraph.graph import END, START, StateGraph
from pydantic import TypeAdapter

from src.agent.clients import ResearchClients
from src.agent.enums import ResearchStep
from src.agent.graph import route_after_evaluation, route_after_validation
from src.agent.nodes import ResearchNodes
from src.agent.state import ResearchState

FIRST_STEP = ResearchStep.gather

STEP_NODES: dict[ResearchStep, tuple[str, ...]] = {
    ResearchStep.gather: ("generate_queries", "collect_sources", "validate_sources"),
    ResearchStep.summarise: ("summarise_sources",),
    ResearchStep.write: ("synthesise", "format_report"),
    ResearchStep.check: ("check_factuality",),
    ResearchStep.evaluate: ("evaluate_report",),
    ResearchStep.scan: ("plan_scan", "collect_sources", "detect_changes"),
}
FOLLOWING = {
    ResearchStep.summarise: ResearchStep.write,
    ResearchStep.write: ResearchStep.check,
    ResearchStep.check: ResearchStep.evaluate,
}

_state = TypeAdapter(ResearchState)


def _storable(value):
    """
    Postgres refuses NUL and unpaired surrogates in JSON, and text from the web
    or a model may contain either.
    """
    if isinstance(value, str):
        return value.replace("\x00", "").encode("utf-8", "ignore").decode("utf-8")
    if isinstance(value, dict):
        return {key: _storable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_storable(item) for item in value]
    return value


def state_to_json(state: ResearchState) -> dict:
    return _storable(_state.dump_python(state, mode="json"))


def state_from_json(saved: dict) -> ResearchState:
    return _state.validate_python(saved)


async def run_step(
    step: ResearchStep, state: ResearchState, clients: ResearchClients
) -> tuple[ResearchState, ResearchStep | None]:
    """The new state and the step that comes next; None when the report is done."""
    nodes = ResearchNodes(clients)
    graph = StateGraph(ResearchState)
    names = STEP_NODES[step]
    for name in names:
        graph.add_node(name, getattr(nodes, name))
    previous = START
    for name in names:
        graph.add_edge(previous, name)
        previous = name
    if step == ResearchStep.evaluate:
        # A report that needs no rewrite is finished in the same step.
        graph.add_node("finalise_report", nodes.finalise_report)
        graph.add_conditional_edges(
            previous,
            route_after_evaluation,
            {"synthesise": END, "finalise_report": "finalise_report"},
        )
        previous = "finalise_report"
    graph.add_edge(previous, END)

    result = await graph.compile().ainvoke(
        state,
        {
            "run_name": f"research.{step}",
            "metadata": {
                "correlation_id": state["correlation_id"],
                "competitor_id": str(state["competitor_id"]),
            },
        },
    )
    return result, _next_step(step, result)


def _next_step(step: ResearchStep, state: ResearchState) -> ResearchStep | None:
    if step == ResearchStep.gather:
        again = route_after_validation(state) == "generate_queries"
        return ResearchStep.gather if again else ResearchStep.summarise
    if step == ResearchStep.evaluate:
        return ResearchStep.write if state["needs_retry"] else None
    return FOLLOWING.get(step)  # none follows a scan
