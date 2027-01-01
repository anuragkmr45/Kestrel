"""Projection shape, graph and counter fidelity. Actual template counts require the offline CPU check."""
from unittest import TestCase

from deploy.windows import dynamic_budget as check, dynamic_plan, fixture, proposal


class DynamicBudgets(TestCase):
    def test_only_the_selected_columns_and_path_are_present(self):
        for n in check.SIZES:
            context = dynamic_plan.parse(proposal.request(check.projection(n)))
            self.assertEqual((len(context["tables"]), len(context["columns"]), len(context["links"])), (3, 12, 2))
            self.assertEqual(context["columns"][0]["name"], f"attribute_{n * 50}")
            self.assertEqual(dynamic_plan.Scope(context).graph("t1", ["j2", "j1"]), {"t1", "t2", "t3"})
            for original in (context | dict(metrics=[]), context | dict(links=context["links"][:1])):
                with self.assertRaises(fixture.Rejected):
                    dynamic_plan.parse(proposal.request(original))

    def test_a_report_never_claims_retrieval_or_serving(self):
        data = dict(samples=4, tables=3, columns=12, links=2, min_input=1400, max_input=1600,
                    max_metadata=710, max_state=720, max_recent=30, over_metadata=1, over_history=1,
                    below_budget=1, state_revoked=1)
        checked = check.report(fixture.encode(data))
        self.assertFalse(checked["live_model"] or checked["retrieval_tested"])
        for changed in (dict(samples=5), dict(max_metadata=2049), dict(max_recent=811), dict(max_input=6145),
                        dict(max_state=1451), dict(max_input=1300), dict(state_revoked=False),
                        dict(over_metadata=0), dict(values=[]), dict(below_budget=2)):
            with self.assertRaises(ValueError):
                check.report(fixture.encode(data | changed))
