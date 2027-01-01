"""K24 generation capacity, caller isolation, stale callback and operator proof."""

import asyncio
from dataclasses import replace
from datetime import timedelta
from unittest.mock import patch
from uuid import UUID, uuid4

import psycopg

from checks.catalogue import refresh
from checks.identities import OTHER, TENANT
from src.kestrel.adapters.inference.private import Unavailable
from src.kestrel.http.routes import Problem
from src.kestrel.store import scoped, service_pool
from src.kestrel.worker.attempts import Attempts, recover_model
from src.kestrel.worker.leases import Fenced, Leases, Stopped
from tests.db.support import DatabaseCase, key

PROOF = "SELECT kestrel.confirm_termination(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"


class Admission(DatabaseCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.workers = self.enterContext(service_pool("k_worker"))
        self.runtime = uuid4()
        self.release = refresh(self.admin)
        self.first = await self.admit()

    async def admit(self, other=False):
        actor = self.actor
        client = self.api
        if other:
            client = await self.client("synthetic-other")
            actor = self.auth.resolve(self.issuer.issue("synthetic-other"), "createTurn")
        topic = await client.createThread(idempotency_key=key(), body={"title": "Test"})
        command = self.command(branch=topic["root_branch_id"])
        command["thread_id"] = topic["thread_id"]
        ticket = await client.createTurn(**command)
        jobs = Leases(self.workers, ((actor.tenant_id, actor.principal_id),))
        lease = jobs.claim()
        self.assertEqual(lease.turn_id, UUID(ticket["turn_id"]))
        catalogue = refresh(self.admin, tenant=OTHER) if other else self.release
        with jobs.locked(lease) as (c, _):
            c.execute("UPDATE turns SET catalogue_id=%s WHERE turn_id=%s", (catalogue, lease.turn_id))
        jobs.checkpoint(lease, "plan")
        return Attempts(jobs, lease, self.runtime)

    def expire(self, turn):
        self.admin.execute(
            "UPDATE kestrel.turns SET lease_until=clock_timestamp()-interval '1s' WHERE turn_id=%s",
            (turn,),
        )

    def proof(self, attempt, call):
        lease = attempt.lease
        return [
            lease.actor.tenant_id,
            lease.turn_id,
            call,
            attempt.runtime_id,
            lease.correlation,
            1,
            uuid4(),
            uuid4(),
            self.scalar("SELECT clock_timestamp()"),
            uuid4(),
        ]

    def close(self, entry):
        entry.jobs.stop(entry.lease)

    async def test_capacity_is_global_and_holder_is_private(self):
        other = await self.admit(True)
        results = await asyncio.gather(
            *(asyncio.to_thread(a.begin, True) for a in (self.first, other)), return_exceptions=True
        )
        self.assertEqual(sum(isinstance(i, UUID) for i in results), 1, results)
        index = next(i for i, x in enumerate(results) if isinstance(x, UUID))
        self.assertIsInstance(results[1 - index], Unavailable)
        self.assertEqual(str(results[1 - index]), "capacity")
        owner, loser = (self.first, other) if index == 0 else (other, self.first)
        with loser.jobs.locked(loser.lease) as (c, row):
            self.assertEqual(c.execute("SELECT count(*) FROM inference_attempts").fetchone(), (0,))
            self.assertNotIn("attempts", row["checkpoint"])
        with (
            scoped(self.pool, self.actor, "getTurn") as c,
            self.assertRaises(psycopg.errors.InsufficientPrivilege),
        ):
            c.execute("SELECT * FROM inference_attempts")
        owner.finish(results[index], "answered")
        owner.require_answer(results[index])
        key = loser.begin(True)
        loser.finish(key, "rejected")
        with self.assertRaises(Stopped):
            loser.require_answer(key)
        self.close(owner)
        self.close(loser)

    async def test_inflight_prevents_warehouse_and_resume_until_operator_proof(self):
        a = self.first
        key = a.begin(True)
        lease = a.lease
        with self.assertRaises(Stopped), a.jobs.locked(lease) as (c, row):
            c.execute(
                """INSERT INTO operations(tenant_id,thread_id,turn_id,operation_id,step_key,
                kind,status,input_digest) VALUES(%s,%s,%s,%s,'anything','query','reserved','synthetic')""",
                (TENANT, row["thread_id"], lease.turn_id, uuid4()),
            )
        self.assertFalse(self.scalar(PROOF, *self.proof(a, key)))
        self.expire(lease.turn_id)
        with self.assertRaises(Fenced):
            a.finish(key, "answered")
        recovery = a.jobs.claim()
        self.assertEqual(recovery.phase, "reconciling")
        with self.assertRaises(Stopped):
            a.jobs.recover_empty(recovery)
        with self.assertRaises(Stopped):
            a.jobs.stop(recovery)
        proof = self.proof(a, key)
        with (
            self.assertRaises(psycopg.errors.InsufficientPrivilege),
            a.jobs.locked(recovery, cleanup=True) as (c, _),
        ):
            c.execute(PROOF, proof)
        for ix in (0, 1, 2, 3, 4):
            wrong = proof.copy()
            wrong[ix] = uuid4()
            self.assertFalse(self.scalar(PROOF, *wrong))
        for delta in (timedelta(seconds=30), timedelta(minutes=-6)):
            wrong = proof.copy()
            wrong[-2] += delta
            self.assertFalse(self.scalar(PROOF, *wrong))
        self.admin.execute(
            "UPDATE kestrel.inference_attempts SET started_at=now()-interval '3 minutes' WHERE attempt_id=%s",
            (key,),
        )
        self.assertEqual(recover_model(a.jobs, recovery), "deferred")
        self.expire(lease.turn_id)
        self.assertEqual(recover_model(a.jobs, a.jobs.claim()), "deferred")
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM kestrel.audit WHERE turn_id=%s AND decision='review_required'",
                lease.turn_id,
            ),
            1,
        )
        other = await self.admit(True)
        with self.assertRaisesRegex(Unavailable, "capacity"):
            other.begin(True)
        self.assertTrue(self.scalar(PROOF, *proof))
        self.assertFalse(self.scalar(PROOF, *proof))
        self.expire(lease.turn_id)
        self.assertEqual(recover_model(a.jobs, a.jobs.claim()), "stopped")
        self.assertEqual(
            self.scalar("SELECT status FROM kestrel.turns WHERE turn_id=%s", lease.turn_id), "failed"
        )
        with self.assertRaises(Stopped):
            other.begin(True)
        other = replace(other, runtime_id=proof[-3])
        other.finish(other.begin(True), "answered")
        self.close(other)

    async def test_attempts_charged_before_wire_and_one_repair(self):
        a = self.first
        for _ in range(2):
            self.assertIsNone(a.begin(False))
        with self.assertRaisesRegex(Unavailable, "attempts_exhausted"):
            a.begin(False)
        issue = a.begin(True)
        a.finish(issue, "not_sent")
        second = a.begin(True)
        with self.assertRaisesRegex(Stopped, "stale_attempt"):
            a.finish(issue, "answered")
        a.finish(second, "invalid")
        repair = replace(a, repair=True)
        repair.finish(repair.begin(True), "not_sent")
        last = repair.begin(True)
        repair.finish(last, "answered")
        repair.require_answer(last)
        with self.assertRaises(Stopped):
            repair.require_answer(second)
        with self.assertRaises(Stopped):
            a.require_answer(last)
        for attempt in (a, repair):
            with self.assertRaisesRegex(Unavailable, "attempts_exhausted"):
                attempt.begin(True)
        with a.jobs.locked(a.lease) as (c, row):
            cp = row["checkpoint"]
            self.assertEqual(cp["attempts"], dict(transport=6, plan_repair=1))
            self.assertEqual(cp["proposal_ref"], str(last))
            self.assertEqual(
                c.execute(
                    "SELECT count(*) FROM inference_attempts WHERE turn_id=%s", (a.lease.turn_id,)
                ).fetchone(),
                (6,),
            )
        self.close(a)

    async def test_rollback_before_dispatch_and_illegal_repair(self):
        a = self.first
        with (
            patch("src.kestrel.worker.attempts.append", side_effect=ConnectionError),
            self.assertRaises(ConnectionError),
        ):
            a.begin(True)
        with self.assertRaises(Stopped):
            replace(a, repair=True).begin(True)
        a.finish(a.begin(True), "answered")
        with self.assertRaises(Stopped):
            a.begin(True)
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM kestrel.inference_attempts WHERE turn_id=%s", a.lease.turn_id
            ),
            1,
        )
        self.close(a)

    async def test_withdrawal_does_not_free_slot(self):
        a = self.first
        key = a.begin(True)
        self.admin.execute(
            "UPDATE kestrel.principals SET disabled_at=now() WHERE principal_id=%s", (self.principal,)
        )
        with self.assertRaises(Problem):
            a.finish(key, "answered")
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM kestrel.audit WHERE turn_id=%s AND decision='review_required' AND action='reconcile_model'",
                a.lease.turn_id,
            ),
            1,
        )
        other = await self.admit(True)
        with self.assertRaisesRegex(Unavailable, "capacity"):
            other.begin(True)
        self.assertTrue(self.scalar(PROOF, *self.proof(a, key)))
        self.close(other)

    async def test_cancelled_response_quarantined_without_output(self):
        a = self.first
        key = a.begin(True)
        turn = a.lease.turn_id
        await self.api.cancelTurn(turn_id=str(turn), idempotency_key=str(uuid4()))
        with self.assertRaisesRegex(Unavailable, "reconciliation_required"):
            a.finish(key, "answered")
        self.assertEqual(
            self.scalar("SELECT status FROM kestrel.inference_attempts WHERE attempt_id=%s", key),
            "unknown",
        )
        self.assertTrue(self.scalar(PROOF, *self.proof(a, key)))
        self.expire(turn)
        self.assertEqual(recover_model(a.jobs, a.jobs.claim()), "stopped")
        self.assertEqual((await self.api.getTurn(turn_id=str(turn)))["status"], "cancelled")

    async def test_operator_authenticates_before_consuming_private_receipt_once(self):
        from checks.install import CONTROL, connect
        from src.kestrel.control.termination import retire
        from src.kestrel.http.contract import encode
        from tests.contract.test_termination import ISSUER, evidence

        a = self.first
        call = a.begin(True)
        with self.assertRaises(Unavailable):
            a.finish(call, "unknown")
        doc, view = evidence(challenge=call, correlation=a.lease.correlation, original=a.runtime_id)
        raw = encode(doc)
        with connect(CONTROL) as operator:
            with self.assertRaisesRegex(PermissionError, "operator_required"):
                retire(operator, TENANT, a.lease.turn_id, raw, issuer=ISSUER, observe=lambda _: view)
            operator.execute("SET ROLE k_control_owner")
            for invalid in (
                replace(view, empty=False),
                replace(view, issuer="different"),
                replace(view, original=uuid4()),
            ):
                with self.assertRaises(PermissionError):
                    retire(
                        operator, TENANT, a.lease.turn_id, raw, issuer=ISSUER, observe=lambda _: invalid
                    )
            self.assertEqual(
                self.scalar("SELECT status FROM kestrel.inference_attempts WHERE attempt_id=%s", call),
                "unknown",
            )
            retire(operator, TENANT, a.lease.turn_id, raw, issuer=ISSUER, observe=lambda _: view)
            with self.assertRaisesRegex(PermissionError, "unmatched_termination"):
                retire(operator, TENANT, a.lease.turn_id, raw, issuer=ISSUER, observe=lambda _: view)
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM kestrel.audit WHERE action='reconcile_model' AND turn_id=%s",
                a.lease.turn_id,
            ),
            1,
        )
        self.expire(a.lease.turn_id)
        self.assertEqual(recover_model(a.jobs, a.jobs.claim()), "stopped")
