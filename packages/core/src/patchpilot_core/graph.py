from __future__ import annotations

from typing import TypedDict

from langgraph.graph import END, StateGraph


class RunGraphState(TypedDict, total=False):
    run_id: str
    approved: bool
    error: str


def build_run_graph(processor) -> object:
    """Build the durable run graph used by the worker."""

    graph = StateGraph(RunGraphState)
    graph.add_node("planning", processor.plan)
    graph.add_node("implementing", processor.implement)
    graph.add_node("testing", processor.test)
    graph.add_node("reviewing", processor.review)
    graph.add_node("opening_pr", processor.open_pr)
    graph.add_node("blocked", processor.blocked)

    graph.set_entry_point("planning")
    graph.add_edge("planning", "implementing")
    graph.add_edge("implementing", "testing")
    graph.add_edge("testing", "reviewing")
    graph.add_conditional_edges(
        "reviewing",
        processor.review_gate,
        {
            "approved": "opening_pr",
            "blocked": "blocked",
        },
    )
    graph.add_edge("opening_pr", END)
    graph.add_edge("blocked", END)
    return graph.compile()
