"""The scheduler may see only its private stage marker."""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from unittest.mock import patch

from src.kestrel.worker import graph


class Route:
    def __init__(self, stages):
        self.remaining = iter(stages)
        self.visited = []

    def visit(self, stage):
        self.visited.append(stage)
        return next(self.remaining)


class Scheduler(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        graph.prepare()

    def test_isolated_context_and_concurrent_signals(self):
        self.assertFalse(graph._compile().checkpointer)
        self.assertEqual(set(graph.Signal.__annotations__), {"target"})
        baggage = ContextVar("baggage", default=None)

        class Isolated(Route):
            def visit(self, stage):
                if baggage.get():
                    raise AssertionError("inherited parent context")
                return super().visit(stage)

        def run(i):
            baggage.set(i + 1)
            if i % 2:
                route = Isolated(["clarify", "needs_input"])
                outcome = graph.run("resolve", route)
                self.assertEqual((outcome, route.visited), ("needs_input", ["resolve", "clarify"]))
            else:
                route = Isolated(["verify", "compose", "complete", "succeeded"])
                outcome = graph.run("reconcile", route)
                self.assertEqual(
                    (outcome, route.visited),
                    ("succeeded", ["reconcile", "verify", "compose", "complete"]),
                )

        with ThreadPoolExecutor(4) as pool:
            list(pool.map(run, range(16)))

    def test_cannot_skip_validation_or_reissue_from_recovery(self):
        for start in graph.STARTS:
            for invalid in ("execute", "succeeded", "complete"):
                with self.assertRaisesRegex(RuntimeError, "invalid_graph_transition"):
                    graph.run(start, Route([invalid]))
        with self.assertRaisesRegex(ValueError, "invalid_graph_start"):
            graph.run("execute", Route(["verify"]))

    def test_no_tracing_or_external_client(self):
        for key in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2", "LANGGRAPH_TRACING"):
            with patch.dict(os.environ, {key: "true"}):
                with self.assertRaisesRegex(RuntimeError, "external_tracing_disabled"):
                    graph.run("resolve", Route(["retrieve"]))
        with patch("langsmith.client.Client.__init__", side_effect=AssertionError("external observer")):
            self.assertEqual(graph.run("reconcile", Route(["deferred"])), "reconcile")
