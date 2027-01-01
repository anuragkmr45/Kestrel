"""K16 admission regression for selective predicates and missing physical evidence."""

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from checks.install import connect
from tests.db.test_pilot import PilotCase
from warehouse.compiler import Budget, Query
from warehouse.execution import Measurements, daily_scan_bound, inspect_plan


class ScanBudget(PilotCase):
    async def test_filtered_heap(self):
        # Separate rollback-only test namespace. No pilot warehouse or source mutation.
        with connect("postgres") as c, c.transaction(force_rollback=True):
            with self.assertRaisesRegex(ValueError, "missing_scan_bound"):
                daily_scan_bound(c)
            c.execute("CREATE SCHEMA sales_source; CREATE TABLE sales_source.daily(id integer)")
            q = Query("annual", "SELECT id FROM sales_source.daily WHERE id=99999", {}, 1)
            stats = Measurements()
            until = datetime.now(UTC) + timedelta(seconds=10)
            for size in (20, 100001):
                c.execute(
                    "INSERT INTO sales_source.daily SELECT generate_series(%s::integer,%s::integer)",
                    (1 if size == 20 else 21, size),
                )
                c.execute("ANALYZE sales_source.daily")
                plan = c.execute("EXPLAIN (FORMAT JSON) " + q.sql).fetchone()[0][0]["Plan"]
                self.assertEqual((plan["Node Type"], plan["Plan Rows"]), ("Seq Scan", 1))
                self.assertLess(plan["Total Cost"], Budget().max_cost)
                with self.assertRaisesRegex(ValueError, "missing_scan_bound"):
                    Budget().check(plan)
                if size == 20:
                    self.assertGreater(inspect_plan(c, q, until, Budget(), stats, "preflight"), 0)
                else:
                    self.assertGreaterEqual(daily_scan_bound(c), size)
                    for stage in ("preflight", "materialize"):
                        with self.assertRaisesRegex(ValueError, "plan_over_budget"):
                            inspect_plan(c, q, until, Budget(), stats, stage)
            self.assertEqual([e.outcome for e in stats.snapshot()], ["ok", "rejected", "rejected"])

    async def test_reject_before_dispatch(self):
        with patch("warehouse.execution.daily_scan_bound", return_value=100001):
            denied = await self.ask()
        self.assertEqual(denied.get("problem", {}).get("code"), "budget_exhausted")
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.operations WHERE turn_id=%s", denied["turn_id"]), 0
        )
        self.assertEqual(self.warehouse.stats.snapshot()[-1].stage, "preflight")
