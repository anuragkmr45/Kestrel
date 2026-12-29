"""Local-only scheduler. The signal holds one stage name, never application data."""

import os
from contextvars import Context
from functools import cache
from typing import Protocol, TypedDict

from .leases import LIMITS


class Signal(TypedDict):
    target: str


class Invocation(Protocol):
    def visit(self, stage: str) -> str: ...


EDGES = {
    "resolve": ("retrieve", "clarify", "render"),
    "render": ("render", "verify"),
    "retrieve": ("plan",),
    "clarify": (),
    "plan": ("validate",),
    "validate": ("preflight",),
    "preflight": ("execute",),
    "execute": ("verify",),
    "reconcile": ("verify",),
    "verify": ("compose",),
    "compose": ("complete",),
    "complete": (),
}
EXITS = frozenset({"denied", "failed", "stopped", "deferred", "queued", "succeeded", "needs_input"})
SPECIAL = {
    "clarify": ("needs_input",),
    "plan": ("deferred",),
    "execute": ("deferred",),
    "render": ("deferred",),
    "resolve": ("deferred",),
    "verify": ("deferred",),
    "compose": ("deferred",),
    "reconcile": ("deferred", "queued"),
    "complete": ("succeeded", "deferred"),
}
STARTS = ("resolve", "reconcile")


def _local_only():
    for key, value in os.environ.items():
        if key.startswith(
            ("LANGSMITH_", "LANGCHAIN_TRACING", "LANGGRAPH_TRACING")
        ) and value.strip().lower() not in {"", "false", "0", "off"}:
            raise RuntimeError("external_tracing_disabled")


def _next(signal: Signal) -> str:
    return signal["target"]


@cache
def _compile():
    from langgraph.graph import END, START, StateGraph
    from langgraph.runtime import Runtime

    graph = StateGraph(Signal, context_schema=Invocation)

    def step(signal: Signal, runtime: Runtime[Invocation]) -> Signal:
        name = signal["target"]
        target = runtime.context.visit(name)
        if (
            target not in EDGES[name]
            and target not in SPECIAL.get(name, ())
            and target not in {"denied", "failed", "stopped"}
        ):
            raise RuntimeError("invalid_graph_transition")
        return {"target": target}

    graph.add_conditional_edges(START, _next, {name: name for name in STARTS})
    for name, following in EDGES.items():
        graph.add_node(name, step)
        graph.add_conditional_edges(name, _next, {n: n for n in following} | dict.fromkeys(EXITS, END))
    # A second workflow journal would not share the ledger transaction.
    return graph.compile(checkpointer=False, debug=False)


def _run(entry: str, invocation: Invocation | None) -> str:
    _local_only()
    from langsmith import tracing_context

    with tracing_context(enabled=False, parent=False, inherit_parent_tags_and_metadata=False):
        if invocation is None:
            _compile()
            return "ready"
        if entry not in STARTS:
            raise ValueError("invalid_graph_start")
        signal = _compile().invoke(
            {"target": entry},
            config={"recursion_limit": LIMITS["graph_node_visits"], "callbacks": []},
            context=invocation,
        )
        outcome = signal["target"]
        if outcome not in EXITS:
            raise RuntimeError("invalid_graph_exit")
        return "reconcile" if outcome == "deferred" else outcome


def prepare():
    # Load before claiming a lease or accepting a user request.
    Context().run(_run, "", None)


def run(entry: str, invocation: Invocation) -> str:
    # Do not inherit callbacks, baggage, or tracing from an embedding process.
    return Context().run(_run, entry, invocation)
