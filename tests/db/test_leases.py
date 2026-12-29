import asyncio
import json
from dataclasses import replace
from uuid import UUID, uuid4

import psycopg
from psycopg.types.json import Jsonb

from checks.identities import INDIA, TENANT
from src.kestrel.http.routes import Call, Problem
from src.kestrel.http.transport import APIError
from src.kestrel.store import scoped, service_pool
from src.kestrel.worker.leases import Fenced, Leases, Stopped
from tests.db.support import DatabaseCase, key


class Workers(DatabaseCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.workers = self.enterContext(service_pool("k_worker", size=2))
        self.jobs = Leases(self.workers, ((TENANT, self.principal),), tracer=self.tracer)
        self.ticket = await self.api.createTurn(**self.command())
        self.turn = self.ticket["turn_id"]
        self.streams = self.service.streams

    def expire(self):
        self.admin.execute(
            "UPDATE kestrel.turns SET lease_until=clock_timestamp()-interval '1 second' "
            "WHERE turn_id=%s",
            (self.turn,),
        )

    async def replay(self, after):
        results = []
        async with self.api.getTurnEvents(turn_id=self.turn, last_event_id=after) as res:
            async for line in res.aiter_lines():
                if line.startswith("data: "):
                    event = json.loads(line[6:])
                    self.assertEqual(
                        set(event), {"turn_id", "event_id", "status", "stage", "occurred_at"}
                    )
                    results.append(event)
            return res.status_code, results

    async def test_concurrent_claim_and_stale_callbacks(self):
        first, second = await asyncio.gather(*(asyncio.to_thread(self.jobs.claim) for _ in range(2)))
        self.assertNotEqual(first is None, second is None)
        lease = first or second
        self.assertEqual(lease.turn_id, UUID(self.turn))
        self.assertEqual(self.jobs.checkpoint(lease, "retrieve", plan_ref=key()), 3)
        self.assertGreater(self.jobs.renew(lease), self.scalar("SELECT clock_timestamp()"))
        self.expire()
        new = self.jobs.claim()
        self.assertEqual(new.phase, "reconciling")
        self.assertEqual(new.deadline, lease.deadline)
        for action in (
            lambda: self.jobs.renew(lease),
            lambda: self.jobs.checkpoint(lease, "execute"),
            lambda: self.jobs.stop(lease),
        ):
            with self.assertRaises(Fenced):
                action()
        with (
            self.assertRaises(psycopg.Error) as lost,
            scoped(self.workers, lease.actor, "createTurn", lease=lease.token) as c,
        ):
            c.execute("UPDATE turns SET stage='render' WHERE turn_id=%s", (self.turn,))
        self.assertEqual(lost.exception.sqlstate, "K0002")
        self.assertEqual(self.jobs.recover_empty(new), "queued")
        resumed = self.jobs.claim()
        self.assertEqual((resumed.attempt, resumed.deadline), (3, lease.deadline))
        self.jobs.stop(resumed)
        self.assertIsNone(self.jobs.claim())
        final = await self.api.getTurn(turn_id=self.turn)
        self.assertEqual((final["last_event_id"], final["status"]), (7, "failed"))
        self.assertEqual(final["problem"]["code"], "analysis_failed")
        self.assertEqual(
            (await self.api.listTurns(thread_id=self.thread, branch_id=self.branch))["items"][0][
                "turn_id"
            ],
            self.turn,
        )
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.analysis_states WHERE turn_id=%s", self.turn), 0
        )

    async def test_guard_and_bounded_checkpoint(self):
        lease = self.jobs.claim()
        for changes in (
            dict(text="private"),
            dict(verified_result_id=key()),
            dict(attempts="invalid"),
            dict(evidence_revision=True),
            dict(plan_ref="न" * 22000),
            dict(plan_ref="x" * 257),
            dict(attempts={"transport": 7}),
            dict(remaining_ms=900000),
        ):
            with self.assertRaises(ValueError):
                self.jobs.checkpoint(lease, "validate", **changes)
        with self.assertRaises(psycopg.errors.CheckViolation), self.jobs.locked(lease) as (c, _):
            c.execute(
                "UPDATE turns SET checkpoint=%s WHERE turn_id=%s",
                (Jsonb({"schema_version": 1, "plan_ref": "x" * 65536}), lease.turn_id),
            )
        self.assertEqual(self.jobs.checkpoint(lease, "validate", attempts={"transport": 2}), 3)
        with self.assertRaises(ValueError):
            self.jobs.checkpoint(lease, "plan", attempts={"transport": 1})
        with (
            self.assertRaises(Problem),
            self.jobs.locked(replace(lease, actor=replace(lease.actor, principal_id=INDIA))),
        ):
            self.fail("actor drift")
        self.admin.execute(
            "UPDATE kestrel.turns SET deadline_at=clock_timestamp()-interval '1s' WHERE turn_id=%s",
            (self.turn,),
        )
        with self.assertRaises(Stopped):
            self.jobs.checkpoint(lease, "execute")
        self.jobs.stop(lease)
        self.assertEqual((await self.api.getTurn(turn_id=self.turn))["status"], "expired")

    async def test_live_replay_gap_and_terminal_tail(self):
        task = asyncio.create_task(self.replay(0))
        for _ in range(100):
            if self.streams.listener and self.scalar(
                "SELECT count(*) FROM pg_stat_activity "
                "WHERE application_name='kestrel-notify' AND state='idle' "
                "AND query='LISTEN kestrel_progress'"
            ):
                break
            await asyncio.sleep(0.02)
        else:
            self.fail("Listener did not finish subscribing before event production")
        self.assertIsNotNone(self.streams.listener)
        lease = self.jobs.claim()
        self.jobs.checkpoint(lease, "resolve")
        self.jobs.checkpoint(lease, "plan")
        self.jobs.stop(lease, outcome="denied", code="action_denied")
        status, events = await asyncio.wait_for(task, timeout=3)
        self.assertGreater(self.streams.wakes, 0)
        self.assertEqual(status, 200)
        self.assertEqual([e["event_id"] for e in events], [1, 2, 3, 4, 5])
        self.assertEqual((await self.replay(2))[1], events[2:])
        self.assertEqual(await self.replay(5), (204, []))
        with self.assertRaises(APIError) as ahead:
            await self.replay(6)
        self.assertEqual(ahead.exception.status, 409)
        self.admin.execute(
            "DELETE FROM kestrel.turn_events WHERE turn_id=%s AND event_id=1", (self.turn,)
        )
        with self.assertRaises(APIError) as missing:
            await self.replay(0)
        self.assertEqual(missing.exception.status, 410)
        self.assertEqual((await self.api.getTurn(turn_id=self.turn))["last_event_id"], 5)
        self.assertFalse(self.streams.watching)

    async def test_slow_consumer_revoked_between_two_ready_events(self):
        # Admission and claim have both committed before the first event is requested.
        lease = self.jobs.claim()
        self.assertEqual(lease.turn_id, UUID(self.turn))
        call = Call("getTurnEvents", {"turn_id": self.turn}, self.actor, uuid4())
        stream = await self.streams.open(call)
        try:
            self.assertEqual((await anext(stream))["event_id"], 1)
            self.admin.execute(
                "UPDATE kestrel.principals SET disabled_at=now() WHERE principal_id=%s",
                (self.principal,),
            )
            with self.assertRaises(StopAsyncIteration):
                await asyncio.wait_for(anext(stream), 2)
        finally:
            await stream.aclose()
        self.assertFalse(self.streams.watching)

    async def test_interrupted_reconnect_and_access_loss(self):
        lease = self.jobs.claim()
        call = Call("getTurnEvents", {"turn_id": self.turn}, self.actor, uuid4())
        stream = await self.streams.open(call)
        self.assertEqual((await anext(stream))["event_id"], 1)
        await stream.aclose()
        self.assertFalse(self.streams.watching)
        self.streams.heartbeat = 0.08
        reopened = await self.streams.open(
            replace(call, args={"turn_id": self.turn, "last_event_id": 1})
        )
        self.assertEqual((await anext(reopened))["event_id"], 2)
        self.assertIsNone(await asyncio.wait_for(anext(reopened), 2))
        self.admin.execute(
            "UPDATE kestrel.principals SET disabled_at=now() WHERE principal_id=%s", (self.principal,)
        )
        with self.assertRaises(StopAsyncIteration):
            await asyncio.wait_for(anext(reopened), 1)
        with self.assertRaises(Problem):
            self.jobs.renew(lease)
        await self.rejected(self.api.getTurn(turn_id=self.turn), 403)
        with self.assertRaises(APIError) as denied:
            await self.replay(1)
        self.assertEqual(denied.exception.status, 403)
        self.assertFalse(self.streams.watching)

    async def test_cancel_wins_and_heartbeat_stops(self):
        from unittest.mock import patch

        from src.kestrel.worker.leases import LIMITS

        lease = self.jobs.claim()
        await self.cancel(self.ticket)
        doc = await self.api.getTurn(turn_id=self.turn)
        self.assertIn("cancel_requested_at", doc)
        self.assertEqual(doc["status"], "running")
        finished = asyncio.Event()

        async def work():
            try:
                await asyncio.Event().wait()
            finally:
                finished.set()

        with patch.dict(LIMITS, renew_seconds=0.02), self.assertRaises(Stopped):
            await asyncio.wait_for(self.jobs.supervise(lease, work), 1)
        self.assertTrue(finished.is_set())
        self.jobs.stop(lease)
        self.assertEqual((await self.api.getTurn(turn_id=self.turn))["status"], "cancelled")
        self.assertEqual(
            self.scalar("SELECT version FROM kestrel.branches WHERE branch_id=%s", self.branch), 0
        )

    async def test_pending_operation_prevents_requeue(self):
        lease = self.jobs.claim()
        with self.jobs.locked(lease) as (c, row):
            c.execute(
                """INSERT INTO operations(tenant_id,thread_id,turn_id,operation_id,step_key,kind,status,
               input_digest) VALUES (%s,%s,%s,gen_random_uuid(),'primary','query','reserved','fixture')""",
                (TENANT, row["thread_id"], lease.turn_id),
            )
        self.expire()
        recovered = self.jobs.claim()
        self.assertEqual(self.jobs.recover_empty(recovered), "reconcile")
        with self.assertRaises(Stopped):
            self.jobs.stop(recovered)
        with self.jobs.locked(recovered, cleanup=True) as (c, _):
            c.execute("UPDATE operations SET status='failed' WHERE turn_id=%s", (self.turn,))
        self.jobs.stop(recovered)
