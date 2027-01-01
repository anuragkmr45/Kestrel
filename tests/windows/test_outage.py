"""Synthetic failure reporting and actual local child interruption."""
import asyncio
from copy import deepcopy
import unittest
from unittest.mock import patch

from deploy.windows import compose, fixture, metrics, outage


def report():
    stages = []
    for users in outage.LOADS:
        for fault in outage.FAULTS:
            stages.append(dict(users=users, fault=fault, held=users, peak_waiting=users - 1, dispatches=1,
                               overflow_429=1, unavailable_503=users, accounted=users + 1, visible=0,
                               old_exit_confirmed=True, quarantined=fault != "shutdown", replacement_probe=True,
                               retry_count=0, failed_ms=metrics.quantiles(range(users)),
                               queue_alert=True, busy_503=1, failed_wait_ms=metrics.quantiles(range(users)),
                               failed_service_ms=metrics.quantiles([2]),
                               withdrawal_us=1000, recovery_us=10000))
    return dict(kind="cpu_outage", synthetic=True, full_chat=False, generation_limit=1, stages=stages)


class ResultBoundary(unittest.TestCase):
    def test_sanitized_stages_and_missing_records(self):
        doc = report()
        self.assertEqual(compose.outage_report(fixture.encode(doc)), doc)
        for changed in (dict(generation_limit=True), dict(full_chat=0), dict(synthetic=False), dict(untrusted="x"),
                        dict(stages=doc["stages"][:-1]), dict(stages=doc["stages"][::-1])):
            with self.assertRaises(ValueError):
                compose.outage_report(fixture.encode(doc | changed))
        for change in (dict(extra="x"), dict(visible=False), dict(dispatches=2), dict(held=0),
                       dict(queue_alert=1), dict(busy_503=False), dict(failed_wait_ms={"n": 0}),
                       dict(failed_service_ms=metrics.quantiles([1, 2])),
                       dict(retry_count=1), dict(quarantined=True), dict(old_exit_confirmed=1),
                       dict(peak_waiting=1), dict(accounted=1), dict(replacement_probe=False),
                       dict(withdrawal_us=10001), dict(recovery_us=-100), dict(failed_ms={"n": 1}),
                       dict(failed_ms=dict(n=1, min=1, max=2, p95=1))):
            damaged = deepcopy(doc)
            damaged["stages"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                compose.outage_report(fixture.encode(damaged))

    def test_ids_and_statuses_must_match_once(self):
        keys = ["a", "b", "c"]
        rows = [dict(correlation_id=k, stage="execute", outcome="unavailable") for k in keys]
        rows.append(dict(correlation_id="d", stage="execute", outcome="capacity"))
        outage.reconcile(rows, keys, "d")
        for candidate in (rows[1:], rows + rows[:1], rows[:3] + rows[:1],
                          [dict(rows[0], outcome="ok"), *rows[1:]],
                          [dict(rows[0], stage="health"), *rows[1:]]):
            with self.assertRaises(ValueError):
                outage.reconcile(candidate, keys, "d")
        with self.assertRaises(ValueError):
            outage.reconcile(rows, ["a", "a", "b"], "d")


class Interruption(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.contexts = outage.r08_probe.credentials()

    async def test_one_dispatch_and_complete_accounting_for_each_fault(self):
        for fault in outage.FAULTS:
            row = await outage.stage(5, fault, self.contexts)
            self.assertEqual(row["peak_waiting"], 4)
            self.assertEqual(row["dispatches"], 1)
            self.assertEqual(row["unavailable_503"], 5)
            self.assertEqual(row["accounted"], 6)
            self.assertIs(row["queue_alert"], True)
            self.assertEqual(row["busy_503"], 1)
            self.assertEqual(row["failed_wait_ms"]["n"], 5)
            self.assertEqual(row["failed_service_ms"]["n"], 1)
            self.assertTrue(row["replacement_probe"])
            self.assertEqual(row["quarantined"], fault != "shutdown")
            self.assertEqual(row["visible"], 0)
            self.assertNotIn("correlation", str(row))
            self.assertNotIn("p95", row["failed_ms"])

    async def test_reconciliation_error_cannot_be_hidden_by_uncertain_shutdown(self):
        with (patch.object(outage, "reconcile", side_effect=ValueError("missing")),
              patch.object(outage, "replace") as replacement):
            with self.assertRaises(ValueError):
                await outage.stage(1, "worker_exit", self.contexts)
            replacement.assert_not_called()

    async def test_unknown_action_cannot_start_a_process(self):
        with patch.object(asyncio, "create_subprocess_exec") as launch:
            for n, fault in ((True, "shutdown"), (21, "shutdown"), (10, "other")):
                with self.assertRaisesRegex(ValueError, "unknown_stage"):
                    await outage.stage(n, fault, self.contexts)
            launch.assert_not_called()
