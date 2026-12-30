"""E13/E15 development projections. Frozen semantic references are never supplied to the worker."""
from collections import Counter
from copy import deepcopy
from unittest import TestCase

from deploy.windows import dynamic_plan, fixture
from tests.windows import enterprise_cases as original, enterprise_eval as ev, transfer_cases as transfer


class Transfer(TestCase):
    def test_new_domains_and_references_are_separate_from_request_context(self):
        rows = transfer.corpus()
        self.assertEqual(original.fingerprint(rows), "8f835073bbc7d999734abe389a0d543a4af8f91b9acaaae2f2907fa1a8989ed9")
        self.assertEqual(len(rows), 360)
        self.assertFalse({s.name for s in original.SOURCES} & {s.name for s in transfer.ADDITIONAL})
        self.assertEqual(len({fixture.encode(r.request) for r in rows + original.corpus()}), 600)
        self.assertEqual(len({dynamic_plan.parse(r.request)["question"] for r in rows + original.corpus()}), 555)
        evidence = {}
        for i in range(0, len(rows), 30):
            batch = rows[i:i+30]
            ev.freeze(batch, original.fingerprint(batch))
            for r in batch:
                ctx = dynamic_plan.parse(r.request)
                self.assertEqual(ctx["locale"], r.language)
                self.assertEqual((ctx["summary"], ctx["recent"]), ("", []))
                self.assertNotIn("reference", ctx)
                self.assertNotIn("family", ctx)
                self.assertEqual(evidence.setdefault(r.family, r.reference), r.reference)
                self.assertTrue(all(ev.score(r, r.reference).values()))
        self.assertEqual(len(evidence), 30)

    def test_locked_panel_and_replacement_cannot_be_scored_as_an_addition(self):
        panel = transfer.panel()
        ev.freeze(panel, ev.TRANSFER)
        self.assertEqual(len({c.family for c in panel}), 30)
        self.assertEqual(len({c.domain for c in panel}), 4)
        self.assertEqual(Counter(c.language for c in panel), {"en": 21, "hi-Latn": 6, "hi": 3})
        self.assertEqual(sum(c.reference["follow_up"] for c in panel), 6)
        changed = deepcopy(panel)
        row, = (r for r in changed if r.family == "switch_value")
        self.assertFalse(ev.score(row, row.reference | dict(edit="add"))["correct"])
        row.reference["edit"] = "add"
        with self.assertRaisesRegex(ValueError, "changed_set"):
            ev.freeze(changed, ev.TRANSFER)

    def test_all_reference_queries_have_executable_grammar_alternatives(self):
        for row in transfer.corpus():
            if row.reference["intent"] != "query":
                continue
            context = dynamic_plan.parse(row.request)
            shapes = list(dynamic_plan.query_shapes(dynamic_plan.Scope(context)))
            self.assertTrue(shapes, (row.family, row.language))
            # The image also runs the full JSON Schema check. Keep the orchestration host dependency-free.
            for field in dynamic_plan.ORDER:
                def permits(branch):
                    spec = branch.get(field, {})
                    return ("const" not in spec or spec["const"] == row.reference[field]) and (
                        "enum" not in spec or row.reference[field] in spec["enum"])
                self.assertTrue(any(permits(s) for s in shapes), (row.family, row.language, field))

    def test_json_schema_allows_semantically_equivalent_inheritance(self):
        try:
            from jsonschema import Draft202012Validator
        except ImportError:
            self.skipTest("Run in the approved checks image")
        for row in transfer.corpus():
            ctx = dynamic_plan.parse(row.request)
            grammar = dynamic_plan.grammar(ctx)
            self.assertTrue(Draft202012Validator(grammar).is_valid(row.reference), (row.family, row.language))
