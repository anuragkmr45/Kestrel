"""K33. Read the current queue under the actor's actual policies, with real leases."""

from apps.monitor import workload
from checks.identities import INDIA, REGIONAL, TENANT
from src.kestrel.observations import Observations
from tests.db.test_clarifications import SALES, reply
from tests.db.test_pilot import T1, PilotCase


class ActiveObserver(PilotCase):
    async def test_scoped_wait_leases_and_release(self):
        self.worker.jobs.tracer = trace = Observations()
        ticket = await self.api.createTurn(**self.command(T1))
        ident = ticket["turn_id"]
        self.admin.execute(
            """UPDATE kestrel.turn_events SET created_at=clock_timestamp()-interval '9 seconds'
            WHERE turn_id=%s""",
            (ident,),
        )
        owners = ((TENANT, INDIA),)
        other = ((TENANT, REGIONAL),)
        for pool in (self.pool, self.workers):
            summary = workload(pool, owners)
            self.assertEqual(summary["counts"], {"queued": 1})
            self.assertGreaterEqual(summary["oldest_ms"]["queued"], 9000)
            self.assertEqual(summary["alerts"], ["queue_pressure"])
            self.assertEqual(workload(pool, other)["counts"], {})
            self.assertNotIn(ident, str(summary))
            self.assertNotIn(T1, str(summary))
        lease = self.worker.jobs.claim()
        self.assertGreaterEqual(trace.report(lease.correlation)["timings"]["queue"]["p95_ms"], 9000)
        self.assertEqual(workload(self.pool, owners)["counts"], {"running": 1})
        self.assertEqual(self.worker.process(lease), "succeeded")
        self.assertEqual(workload(self.pool, owners)["counts"], {})
        report = trace.report(lease.correlation)
        self.assertIn("warehouse.execute", report["timings"])
        self.assertIn("graph.complete", report["timings"])
        self.assertIn("checkpoint.plan", report["timings"])
        self.assertNotIn(str(lease.correlation), str(report))

    async def test_human_wait_is_not_counted_as_worker_delay(self):
        waiting = await self.ask(SALES)
        owners = ((TENANT, INDIA),)
        self.admin.execute(
            """UPDATE kestrel.turns SET created_at=clock_timestamp()-interval '4 minutes'
            WHERE turn_id=%s""",
            (waiting["turn_id"],),
        )
        self.assertEqual(workload(self.pool, owners)["counts"], {"needs_input": 1})
        self.worker.jobs.tracer = trace = Observations()
        await self.api.clarifyTurn(**reply(waiting))
        status = workload(self.workers, owners)
        self.assertEqual(status["alerts"], [])
        self.assertLess(status["oldest_ms"]["queued"], 5000)
        self.assertEqual(await self.worker.once(), "succeeded")
        self.assertLess(trace.report()["timings"]["queue"]["max_ms"], 5000)
