"""
The research graph (R-PIP-1), with two loops that never share a counter: too
few sources sends it back for new queries (R-PIP-7), and a weak report sends it
back to synthesis (R-PIP-9).
"""

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from src.agent.clients import ResearchClients
from src.agent.nodes import ResearchNodes
from src.agent.state import ResearchState
from src.config import settings


def route_after_validation(state: ResearchState) -> str:
    """Search again, or go on with what was found."""
    if state["is_sufficient"] or state["loop_count"] >= settings.MAX_RESEARCH_LOOPS:
        return "summarise_sources"
    return "generate_queries"


def route_after_evaluation(state: ResearchState) -> str:
    return "synthesise" if state["needs_retry"] else "finalise_report"


def build_research_graph(clients: ResearchClients) -> CompiledStateGraph:
    nodes = ResearchNodes(clients)
    graph = StateGraph(ResearchState)
    for step in (
        nodes.generate_queries,
        nodes.collect_sources,
        nodes.validate_sources,
        nodes.finalise_report,
    ):
        graph.add_node(step)
    graph.add_sequence(
        [
            nodes.summarise_sources,
            nodes.synthesise,
            nodes.format_report,
            nodes.check_factuality,
            nodes.evaluate_report,
        ]
    )
    graph.add_edge(START, "generate_queries")
    graph.add_edge("generate_queries", "collect_sources")
    graph.add_edge("collect_sources", "validate_sources")
    graph.add_conditional_edges(
        "validate_sources",
        route_after_validation,
        ["generate_queries", "summarise_sources"],
    )
    graph.add_conditional_edges(
        "evaluate_report",
        route_after_evaluation,
        ["synthesise", "finalise_report"],
    )
    graph.add_edge("finalise_report", END)
    return graph.compile()


async def run_research(state: ResearchState, clients: ResearchClients) -> ResearchState:
    config = {
        "recursion_limit": 100,  # enough steps for every round of both loops
        # One ID finds the job in logs and its trace.
        "run_id": state["job_id"],
        "run_name": "research",
        "metadata": {
            "correlation_id": state["correlation_id"],
            "competitor_id": str(state["competitor_id"]),
        },
    }
    return await build_research_graph(clients).ainvoke(state, config)
