import asyncio
from datetime import UTC, datetime, timedelta
from threading import Event
from time import monotonic
from unittest.mock import patch
from uuid import uuid4

import httpx
import psycopg

from src.kestrel.domain.plan import SalesPlan
from src.kestrel.http.contract import InvalidWire, encode
from tests.db.test_pilot import PilotCase
from warehouse.compiler import Budget
from warehouse.execution import time_limit


class Execution(PilotCase):
    async def test_monthly_estimates_counts_and_keyset_pages(self):
        result = await self.ask()
        monthly = await self.ask("By month, versus 2024.", version=1)
        self.assertEqual(monthly["status"], "succeeded", monthly.get("problem"))
        ref = monthly["result_id"]
        first = await self.api.getResult(result_id=ref, limit=1)
        self.assertEqual(first["rows"], [["2025-01-01", "0.00", "280.00", "-1"]])
        cursor = first["next_cursor"]
        await self.rejected(
            self.api.getResult(result_id=result["result_id"], cursor=cursor, limit=1), 400
        )
        await self.rejected(self.api.getResult(result_id=ref, cursor=cursor + "x", limit=1), 400)
        for limit in (0, 101):
            with self.assertRaises(InvalidWire):
                await self.api.getResult(result_id=ref, limit=limit)
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=self.app), base_url="http://localhost"
            ) as raw:
                denied = await raw.get(
                    f"/v1/results/{ref}",
                    params={"limit": limit},
                    headers={"Authorization": "Bearer " + self.token},
                )
            self.assertEqual(denied.status_code, 422)
            self.assertEqual(denied.json()["code"], "invalid_fields")
        gathered = first["rows"].copy()
        page = first
        for _ in range(11):
            page = await self.api.getResult(result_id=ref, cursor=page["next_cursor"], limit=1)
            self.assertEqual(len(page["rows"]), 1)
            gathered.extend(page["rows"])
        self.assertNotIn("next_cursor", page)
        self.assertEqual(gathered, (await self.api.getResult(result_id=ref, limit=100))["rows"])
        self.assertEqual(gathered[1], ["2025-02-01", None, None, None])
        self.assertEqual(gathered[2], ["2025-03-01", "400.00", None, None])
        events = self.warehouse.stats.snapshot()
        self.assertEqual([m.stage for m in events], ["preflight", "materialize", "query"] * 2)
        self.assertTrue(all(m.cost > 0 for m in events))
        self.assertEqual(events[-1].size, len(encode(gathered)))
        self.assertEqual(events[-1].rows, 12)
        print(
            f"K16 monthly plan {events[-1].cost} bytes {events[-1].size} rows {events[-1].rows} queries 1"
        )

    async def test_cost_rejection_has_no_primary(self):
        self.warehouse.budget = Budget(max_cost=0.01)
        failed = await self.ask()
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["problem"]["code"], "budget_exhausted")
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.operations WHERE turn_id=%s", failed["turn_id"]), 0
        )
        self.assertEqual(self.warehouse.stats.snapshot()[-1].outcome, "rejected")

    async def test_filter_and_duplicate_primary(self):
        await self.api.createTurn(**self.command())
        lease = self.worker.jobs.claim()
        p = lease.actor
        source = self.warehouse.prepare(p, SalesPlan(excluded=("F",)))
        self.warehouse.preflight(p, source, lease.deadline)
        key = self.worker.effects.dispatch(lease, source)
        result = self.warehouse.receipt(p, key, source, action="submit", deadline=lease.deadline)
        self.assertEqual(result.rows, [["350.00"]])
        self.worker.effects.settle(lease, key, source, result)
        with self.assertRaises(psycopg.errors.UniqueViolation):
            with self.worker.jobs.locked(lease) as (c, row):
                c.execute(
                    """INSERT INTO operations(tenant_id,thread_id,turn_id,operation_id,
                       step_key,kind,status,input_digest) VALUES(%s,%s,%s,%s,'second','query','reserved','v')""",
                    (p.tenant_id, row["thread_id"], lease.turn_id, uuid4()),
                )
        self.worker.effects.complete(lease, source, result, "Synthetic filtered revenue")
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.operations WHERE turn_id=%s", lease.turn_id), 1
        )

    async def test_timeout_rolls_back_slow_database_statement(self):
        await self.api.createTurn(**self.command())
        lease = self.worker.jobs.claim()
        source = self.warehouse.prepare(lease.actor, SalesPlan())
        deadline = datetime.now(UTC) + timedelta(milliseconds=150)

        def slow(c, source, deadline):
            time_limit(c, deadline, 15000)
            c.execute("SELECT pg_sleep(6)")

        start = monotonic()
        op = uuid4()
        with (
            patch.object(self.warehouse, "compute", side_effect=slow),
            self.assertRaises(psycopg.errors.QueryCanceled),
        ):
            self.warehouse.receipt(lease.actor, op, source, action="submit", deadline=deadline)
        self.assertLess(monotonic() - start, 3)
        self.assertEqual(self.warehouse.receipt(lease.actor, op, source).status, "unknown")
        self.assertEqual(
            self.warehouse.receipt(lease.actor, op, source, action="stop_if_absent").status, "stopped"
        )
        self.worker.jobs.stop(lease)
        self.assertEqual((await self.ask())["status"], "succeeded")

    async def test_inflight_api_cancel_waits_for_rollback_and_stops_key(self):
        ticket = await self.api.createTurn(**self.command())
        entered = Event()

        def slow(c, source, deadline):
            time_limit(c, deadline, 15000)
            entered.set()
            c.execute("SELECT pg_sleep(8)")
            raise AssertionError("missing cancellation")

        with patch.object(self.warehouse, "compute", side_effect=slow):
            worker = asyncio.create_task(self.worker.once())
            self.assertTrue(await asyncio.to_thread(entered.wait, 3))
            start = monotonic()
            await self.cancel(ticket)
            await asyncio.wait_for(worker, 3)
            self.assertLess(monotonic() - start, 3)
        turn = await self.api.getTurn(turn_id=ticket["turn_id"])
        self.assertEqual(turn["status"], "cancelled")
        op = self.scalar("SELECT operation_id FROM kestrel.operations WHERE turn_id=%s", turn["turn_id"])
        self.assertEqual(
            self.source.execute(
                "SELECT status FROM kestrel_jobs.receipts WHERE operation_id=%s", (op,)
            ).fetchone(),
            ("stopped",),
        )
        self.assertEqual((await self.ask())["status"], "succeeded")
