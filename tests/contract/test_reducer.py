import json
import unittest
from dataclasses import replace
from uuid import UUID, uuid4

from src.kestrel.domain.analysis import Base, Evidence, Explicit, ProductEdit, reduce, scripted
from src.kestrel.domain.plan import FIRST, SalesPlan, period
from src.kestrel.http.contract import ROOT
from src.kestrel.worker.state import document, restore


class Reducer(unittest.TestCase):
    def setUp(self):
        example = json.loads((ROOT / "examples/agent.json").read_text())
        self.raw = example["accepted"][0]
        self.result = UUID(example["evidence"]["e3"])
        self.base = Base(
            uuid4(), uuid4(), 3, SalesPlan(population="rank", top_n=5, excluded=("F",)), self.result
        )
        self.ev = Evidence(self.base, FIRST, self.result, ("A", "F"))
        self.request = Explicit(year=2024, population="fixed")

    def test_inheritance_preserves_ranked_membership(self):
        initial = reduce(self.base, self.ev, self.raw, self.request)
        self.assertEqual(initial.cohort, self.result)
        self.assertEqual(initial.excluded, ("F",))
        self.assertEqual(initial, scripted(self.base, self.ev, Explicit(year=2024)))
        self.assertEqual(initial.analysis()["cohort"], dict(mode="fixed", result_id=str(self.result)))
        with self.assertRaises(ValueError):
            scripted(self.base, replace(self.ev, cohort=None), self.request)
        fresh = scripted(self.base, self.ev, Explicit(year=2024, population="rank", top_n=5))
        self.assertIsNone(fresh.cohort)
        self.assertEqual(fresh.excluded, ("F",))
        self.assertEqual(self.base.plan.year, 2025)

    def test_malformed_and_unauthorized_deltas(self):
        remove = dict(field="e2", operation="remove", values=[])
        for mutation in [
            dict(metric="e2"),
            dict(dimensions=["e7"]),
            dict(source="e4"),
            dict(source=None),
            dict(top_n=True),
            dict(top_n=4),
            dict(population="rank", top_n=5, source=None),
            dict(population="all_permitted", source=None),
            dict(changes=[remove]),
            dict(changes=[dict(remove, field="e6")]),
            dict(changes=[dict(remove, operation="exclude", values=["e7"])]),
            dict(changes=[dict(field="e6", operation="set", values=["e7"])] * 2),
            dict(period=period(2025)),
            dict(period=period(2023)),
            dict(dimensions=[]),
            dict(unknown="sql"),
            dict(comparison="prior_year"),
        ]:
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                reduce(self.base, self.ev, dict(self.raw, **mutation), self.request)
        for mutation in [
            dict(branch=uuid4()),
            dict(version=1),
            dict(turn=uuid4()),
            dict(result=uuid4()),
        ]:
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                reduce(replace(self.base, **mutation), self.ev, self.raw, self.request)
        for mutation in [dict(metric="net_revenue@6"), dict(snapshot=uuid4()), dict(cohort=uuid4())]:
            with self.assertRaises(ValueError):
                replace(self.ev, **mutation)

    def test_only_explicit_reversal(self):
        initial = replace(self.base, plan=SalesPlan(excluded=("F",)))
        ev = Evidence(initial, FIRST, product_codes=("F", "A"))
        for op, values in (("set", ("A",)), ("remove", ()), ("exclude", ("A",))):
            edit = ProductEdit(op, values)
            with self.assertRaises(ValueError):
                scripted(initial, ev, Explicit(edit=edit))
            final = scripted(initial, ev, Explicit(edit=replace(edit, reverse_exclusion=True)))
            self.assertNotIn("F", final.excluded)
        final = scripted(initial, ev, Explicit(edit=ProductEdit("exclude", ("F", "A"))))
        self.assertEqual(final.excluded, ("F", "A"))
        self.assertEqual(initial.plan.excluded, ("F",))
        with self.assertRaises(ValueError):
            scripted(self.base, self.ev, Explicit(edit=ProductEdit("remove", (), True)))

    def test_invalid_shapes_and_scope(self):
        for kwargs in [
            dict(year=2024.0),
            dict(year=True),
            dict(year=2023),
            dict(country="Germany"),
            dict(population="fixed"),
            dict(population="rank", top_n=101),
            dict(top_n=1),
            dict(population="rank", top_n=True),
            dict(cohort=uuid4()),
            dict(products=("A", "A")),
            dict(excluded=("X' OR 1=1",)),
            dict(excluded=("F",), products=("F",)),
            dict(population="rank", top_n=2, comparison="prior_year"),
        ]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                SalesPlan(**kwargs)

    def test_legacy_recovery_and_integrity(self):
        original = dict(
            metric="net_revenue",
            revision=5,
            country="India",
            currency="INR",
            year=2025,
            snapshot=str(FIRST),
        )
        self.assertEqual(SalesPlan().model_dump(mode="json"), original)
        current = document(SalesPlan(), self.result)
        self.assertEqual(restore(current, 2, self.result, None), SalesPlan())
        current.pop("plan")
        current["schema_version"] = 1
        self.assertEqual(restore(current, 1, self.result, None), SalesPlan())
        current["analysis"]["metric_revision"] = 6
        with self.assertRaises(ValueError):
            restore(current, 1, self.result, None)
        modern = document(self.base.plan, self.result)
        modern["analysis"]["filters"].pop()
        with self.assertRaises(ValueError):
            restore(modern, 2, self.result, None)
