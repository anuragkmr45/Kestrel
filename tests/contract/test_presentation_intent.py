"""An empty analytical payload does not authorize recycling a previous answer."""

import unittest
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

from apps.interactive.planning import answer
from tests.contract.test_interactive import plan
from tests.contract.test_obligations import prepare, validate


class InspectionTests(unittest.TestCase):
    def setUp(self):
        _, frag, first = validate("Sum duration by division", measure=("c5", "sum"), groups=["c3"])
        self.saved = {
            "state": frag.checkpoint(first),
            "summary": "Earlier answer",
            "kind": "query",
            "rows": [["Northern", "20"]],
            "types": ["text", "number"],
            "dimensions": 1,
            "plan": {"definitions": []},
            "sql": "SELECT 1",
            "chart": "bar",
        }
        self.before = deepcopy(self.saved)

    def call(self, question, intent="visualize", chart="bar"):
        ctx, frag = prepare(question, prior=self.saved)
        frag = replace(frag, access=SimpleNamespace(inspect=True, scope_version=1))
        p = plan(
            intent=intent,
            chart=chart,
            source="",
            edit="inherit",
            filters=[],
            links=[],
            dimensions=[],
            measures=[],
        )
        return answer(p, ctx, frag, None, None, scope=1, cancel=None)

    def tearDown(self):
        self.assertEqual(self.saved, self.before)

    def test_presentation_only(self):
        for question, intent in (
            ("Plot it", "visualize"),
            ("Show a bar chart", "visualize"),
            ("Show the SQL", "sql"),
            ("Explain the calculation", "explain"),
            ("Save this to my dashboard", "dashboard"),
            ("चार्ट दिखाओ", "visualize"),
            ("ise graph mein dikhao", "visualize"),
        ):
            with self.subTest(question=question):
                reply = self.call(question, intent)
                self.assertEqual(reply.phase, "answered")
                self.assertEqual(reply.result["inspection"], intent)

    def test_no_unverified_reuse(self):
        for intent in ("visualize", "explain", "dashboard", "sql"):
            for question in (
                "Only East",
                "Plot those above 100",
                "Show the SQL for each division",
                "Explain last quarter",
                "Save only the top three to my dashboard",
                "Graph by tier",
                "दक्षिण का चार्ट दिखाओ",
                "Only East by tier",
                "Remove the previous restriction",
            ):
                with self.subTest(question=question, intent=intent):
                    result = self.call(question, intent)
                    self.assertEqual(result.phase, "clarify")
                    self.assertIsNone(result.result)
        self.assertEqual(self.call("Use a line chart").phase, "clarify")

    def test_unresolved_presentation_words_are_not_an_operand(self):
        for word in ("Current", "Original", "Last", "Previous"):
            for prep in ("from", "for", "of"):
                with self.subTest(word=word, prep=prep):
                    self.assertEqual(self.call(f"Graph {prep} {word}").phase, "clarify")
        self.assertEqual(self.call("Plot the previous answer in a bar chart").phase, "answered")
        self.assertEqual(self.call("Show SQL for the original result", "sql").phase, "answered")
        self.assertEqual(self.call("Explain how the result was computed", "explain").phase, "answered")

    def test_member_collision_requires_clarification(self):
        from apps.interactive.inspection import verify_subjects
        from apps.interactive.query import Clarify

        request = SimpleNamespace(values=[SimpleNamespace(label="Original Result")])
        with self.assertRaises(Clarify):
            verify_subjects(request, "plot for original result")
        verify_subjects(request, "plot for the previous answer")

    def test_possessives_require_an_actual_subject(self):
        for label in ("Original", "Current", "Last"):
            for particle in ("का", "की", "ka", "ki"):
                with self.subTest(label=label, particle=particle):
                    self.assertEqual(self.call(f"{label} {particle} chart dikhao").phase, "clarify")
        for text in ("इनका चार्ट बनाओ।", "पिछले परिणाम का चार्ट दिखाओ॥", "Is result ka chart dikhao"):
            self.assertEqual(self.call(text).phase, "answered")
        for text in ("Show SQL for the results", "Show SQL for that answer"):
            self.assertEqual(self.call(text, "sql").phase, "answered")

    def test_no_unqualified_objects_or_colliding_demonstratives(self):
        from apps.interactive.inspection import verify_subjects
        from apps.interactive.query import Clarify

        for label in ("Data", "Result", "View", "Analysis", "Output"):
            self.assertEqual(self.call(f"Plot for {label}").phase, "clarify")
        for text in (
            "Chart for the current data",
            "इन का चार्ट दिखाओ",
            "इन्हें चार्ट में दिखाओ",
            "उनका चार्ट बनाओ",
        ):
            self.assertEqual(self.call(text).phase, "answered")
        request = SimpleNamespace(values=[SimpleNamespace(label="इनका")])
        with self.assertRaises(Clarify):
            verify_subjects(request, "इनका चार्ट दिखाओ")

    def test_determiner_does_not_hide_a_registered_label(self):
        from apps.interactive.inspection import verify_subjects
        from apps.interactive.query import Clarify

        for name, text in (
            ("Original Result", "plot for the original result"),
            ("Previous Output", "chart of my previous output"),
            ("Results", "show sql for our results"),
        ):
            with self.subTest(name=name):
                with self.assertRaises(Clarify):
                    verify_subjects(SimpleNamespace(values=[SimpleNamespace(label=name)]), text)
                verify_subjects(SimpleNamespace(values=[SimpleNamespace(label="Other")]), text)
