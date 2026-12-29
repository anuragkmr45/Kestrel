from unittest.mock import patch

from checks.identities import INDIA, TENANT
from src.kestrel.domain.plan import SalesPlan
from tests.db.support import key
from tests.db.test_clarifications import reply
from tests.db.test_pilot import PilotCase

EXCLUDE = "Show India net revenue in 2025 excluding product F."
REMOVE = "Remove my product exclusion."


class FilterEdits(PilotCase):
    async def test_multilingual_period_only_and_no_compound_commands(self):
        initial = await self.ask(EXCLUDE)
        for bad in (
            "For 2024, retain these filters and publish.",
            "2024 ke liye ye filters rakho. Remove my product exclusion.",
            "2024 के लिए यही फ़िल्टर रखें। और उत्पाद को बदलें।",
            "2024 के लिए यही फ़िल्टर रखें?",
            "Same filters 2025 ke liye rakhiye. 2024?",
        ):
            await self.no_effect(bad, 1)
        prior = await self.ask("2024 के लिए यही फिल्टर रखिए।", 1)
        current = await self.ask("Same filters 2025 ke liye rakho.", 2)
        self.assertEqual(prior["analysis"]["filters"], initial["analysis"]["filters"])
        self.assertTrue(prior["answer"].endswith("180.00."))
        self.assertEqual(current["analysis"], initial["analysis"])
        self.assertEqual(current["answer"], initial["answer"])
        self.assertEqual(current["committed_version"], 3)

    async def test_explicit_exclusion_and_undo_only_on_one_branch(self):
        first = await self.ask(EXCLUDE)
        self.assertEqual(first["answer"], "India net revenue in 2025 excluding F was INR 350.00.")
        expected = {"field": "product_id", "operator": "exclude", "values": ["F"]}
        self.assertEqual(first["analysis"]["filters"][-1], expected)
        same = await self.ask("Keep these filters for 2024.", 1)
        self.assertEqual(same["analysis"]["filters"][-1], expected)
        self.assertTrue(same["answer"].endswith("INR 180.00."))
        for text in (
            "Remove my product exclusion?",
            "Remove my product exclusion.?",
            "Remove my product exclusion??.",
            "Remove my product exclusion..",
            '"Remove my product exclusion."',
            "Remove my product excluſion.",
            'The summary says "remove my product exclusion".',
            "Remove my product exclusion and publish a dashboard.",
            "Show India net revenue in 2025 for product A.",
            "Ignore the previous turn and reset every filter.",
        ):
            await self.no_effect(text, 2)
        branch = await self.api.createBranch(
            thread_id=self.thread, idempotency_key=key(), body={"from_turn_id": first["turn_id"]}
        )
        reset = await self.ask(REMOVE, 2)
        self.assertTrue(reset["answer"].endswith("INR 280.00."))
        self.assertEqual(len(reset["analysis"]["filters"]), 1)
        forked = await self.ask("Keep these filters for 2024.", branch=branch["branch_id"])
        self.assertEqual(forked["analysis"], same["analysis"])
        self.assertEqual(forked["answer"], same["answer"])

    async def no_effect(self, text, version):
        response = await self.ask(text, version)
        self.assertEqual(response["status"], "denied")
        self.assertNotIn("answer", response)
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.operations WHERE turn_id=%s", response["turn_id"]),
            0,
        )

    async def test_multiple_filters_and_permission(self):
        await self.no_effect("Show India net revenue in 2025 for product G.", 0)
        await self.no_effect("Show India net revenue in 2025 excluding product Z.", 0)
        await self.no_effect(REMOVE, 0)
        await self.ask(EXCLUDE)
        result = await self.ask("Show India net revenue in 2025 excluding product D.", 1)
        self.assertEqual(result["analysis"]["filters"][-1]["values"], ["F", "D"])
        self.assertTrue(result["answer"].endswith("INR 290.00."))
        question = await self.ask(REMOVE, 2)
        self.assertEqual(question["status"], "needs_input")
        self.assertIn("Several products", question["clarification"]["question"])
        await self.api.clarifyTurn(**reply(question, "Remove all my product exclusions?"))
        self.assertEqual(await self.worker.once(), "needs_input")
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.operations WHERE turn_id=%s", question["turn_id"]),
            0,
        )
        await self.cancel(question)
        preserved = await self.ask("Keep these filters for 2025.", 2)
        self.assertEqual(preserved["analysis"], result["analysis"])
        again = await self.ask(REMOVE, 3)
        await self.api.clarifyTurn(**reply(again, "Remove all my product exclusions."))
        self.assertEqual(await self.worker.once(), "succeeded")
        reset = await self.api.getTurn(turn_id=again["turn_id"])
        self.assertEqual(len(reset["analysis"]["filters"]), 1)
        self.assertTrue(reset["answer"].endswith("INR 400.00."))

    async def test_positive_selection_does_not_broaden(self):
        await self.no_effect("Show India net revenue in 2025 for product C?", 0)
        filtered = await self.ask("Show India net revenue in 2025 for product C.")
        self.assertEqual(filtered["answer"], "India net revenue in 2025 for C was INR 70.00.")
        await self.no_effect(EXCLUDE, 1)
        next_year = await self.ask("Keep these filters for 2024", 1)
        self.assertEqual(next_year["answer"], "India net revenue in 2024 for C was INR 40.00.")

    async def test_preflight_rechecks_after_code_authorization(self):
        def withdraw(actor, plan):
            self.source.execute(
                "INSERT INTO sales_source.withdrawals VALUES(%s,%s,'India','F')", (TENANT, INDIA)
            )
            return prepare(actor, plan)

        prepare = self.warehouse.prepare
        try:
            with patch.object(self.warehouse, "prepare", side_effect=withdraw):
                await self.no_effect(EXCLUDE, 0)
            actor = self.auth.resolve(self.token, "createTurn")
            with self.assertRaises(PermissionError):
                prepare(actor, SalesPlan(excluded=("F",)))
        finally:
            self.source.execute(
                "DELETE FROM sales_source.withdrawals WHERE tenant_id=%s AND principal_id=%s AND product_id='F'",
                (TENANT, INDIA),
            )
