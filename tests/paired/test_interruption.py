"""Actual PG17 owner and graph with two isolated mutual TLS listeners."""

from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID, uuid4

from apps.monitor import workload
from checks.identities import TENANT
from checks.install import CONTROL, connect
from checks.interruption import Original, Replacement
from checks.ordered import TrialGrant
from checks.paired_command import Prebind
from checks.paired_retirement import withdrawal
from src.kestrel.adapters.inference.private import Unavailable
from src.kestrel.control.termination import retire
from src.kestrel.http.contract import decode, encode
from tests.contract.test_paired_retirement import disposition, envelope, operator, windows_order
from tests.contract.test_termination import ISSUER, evidence
from tests.paired.test_graph_tls import GraphPeerCase


class Interrupted(GraphPeerCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.op = self.enterContext(connect(CONTROL))
        self.op.execute("SET ROLE k_control_owner")
        self.grant = TrialGrant(self.peer.endpoint, self.runtime, lambda: self.allowed)
        self.gate = Prebind(self.turn, self.grant)
        self.command_id = uuid4()
        self.bound = None
        self.correlation = self.scalar(
            "SELECT correlation_id FROM kestrel.turns WHERE turn_id=%s", self.turn
        )
        self.original = Original(
            self.grant, lambda: self.peer.current, self.correlation, confirm=self.signal
        )
        self.worker.model = self.original.route

    def signal(self):
        self.assertIsNone(self.bound)
        (probe,) = self.peer.calls
        self.assertEqual(probe[0], "GET /health HTTP/1.1")

        def exchange(raw):
            self.marker = encode(decode(raw, 512) | {"command": str(self.command_id)})
            return self.marker, self.marker

        self.bound = self.gate.once(
            self.op,
            probe_correlation=UUID(probe[1]),
            exchange=exchange,
            observed_command=lambda: self.command_id,
            confirm=lambda witnessed: witnessed == self.command_id,
        )
        self.peer.challenges.append(self.bound.reservation)
        return True

    async def test_lost_generation_and_authenticated_replacement_probe(self):
        self.peer.fault = "drop"
        self.assertEqual(await self.worker.once(), "reconcile")
        r = self.original.pending()
        self.assertTrue(self.bound.reservation == r)
        self.assertEqual(self.attempts(), [("health", "probe"), ("analysis", "unknown")])
        before = workload(self.workers, self.worker.jobs.owners)
        self.assertEqual(before["counts"].get("model_unknown"), 1)
        self.assertEqual(before["alerts"].count("reconcile"), 1)
        self.no_effect()
        with self.assertRaises(Unavailable):
            Replacement(self.bound, self.grant, lambda: self.peer.current)
        self.allowed = False
        self.peer.server.close()
        await self.peer.server.wait_closed()
        replacement = self.peer_type()
        await replacement.asyncSetUp()
        self.addAsyncCleanup(replacement.asyncTearDown)
        new = replace(self.runtime, run_id=uuid4())
        doc, _ = evidence(
            challenge=r.challenge, correlation=r.correlation, original=r.run_id, ordinal=r.transport
        )
        doc = windows_order(doc | {"command": str(self.command_id), "replacement": str(new.run_id)})
        restart = envelope(doc["replacement"], new.expires_at) | {"restarted_at": doc["restarted_at"]}
        issued_at = self.scalar(
            "SELECT started_at FROM kestrel.inference_attempts WHERE attempt_id=%s", r.challenge
        )
        recorded = withdrawal(
            self.bound,
            encode(disposition(doc)),
            encode(restart),
            expires=new.expires_at,
            issued_at=issued_at,
            sender_fenced=not self.allowed,
        )
        self.assertTrue(recorded.replacement == new and recorded.marker == self.marker)
        grant = TrialGrant(replacement.endpoint, recorded.replacement, lambda: True)
        client = Replacement(self.bound, grant, lambda: replacement.current)
        probe = await client.once()
        with self.assertRaises(Unavailable):
            await client.once()
        self.assertEqual(self.attempts()[-1], ("analysis", "unknown"))
        self.assertIn("reconcile", workload(self.pool, self.worker.jobs.owners)["alerts"])
        self.no_effect()
        status = datetime.now(UTC)
        doc["checked_at"] = status.isoformat()
        raw = encode(doc)
        trusted = recorded.witness(
            probe, raw, encode(operator(doc, datetime.now(UTC))), issuer=ISSUER, status_at=status
        )

        def settle(seen):
            retire(
                self.op,
                TENANT,
                self.turn,
                raw,
                issuer=ISSUER,
                observe=lambda _: probe.witness(self.marker, seen),
            )

        with self.assertRaises(Unavailable):
            settle(replace(trusted, runtime=self.runtime))
        with self.assertRaises(Unavailable):
            settle(replace(trusted, probe_at=self.runtime.expires_at))
        self.assertEqual(self.attempts()[-1], ("analysis", "unknown"))
        settle(trusted)
        with self.assertRaises(PermissionError):
            settle(trusted)
        self.expire()
        self.assertEqual(await self.worker.once(), "stopped")
        self.assertEqual(self.attempts()[-1], ("analysis", "terminated"))
        for pool in (self.pool, self.workers):
            self.assertNotIn("reconcile", workload(pool, self.worker.jobs.owners)["alerts"])
        self.assertEqual((len(self.peer.calls), self.peer.admitted), (2, 1))
        self.assertEqual((len(replacement.calls), replacement.admitted), (1, 0))
        self.assertNotEqual(str(self.correlation), replacement.calls[0][1])
        self.no_effect()

    async def test_complete_reply_fails_the_drill_without_an_effect(self):
        self.assertEqual(await self.worker.once(), "reconcile")
        with self.assertRaises(Unavailable):
            self.original.pending()
        self.assertEqual(self.attempts()[-1], ("analysis", "unknown"))
        self.assertEqual((len(self.peer.calls), self.peer.admitted), (2, 1))
        self.no_effect()
        # Simulate separately confirmed retirement for cleanup only.
        await self.recover("failed", prebound=(self.bound, self.marker))

    async def test_withdrawn_probe_is_not_repeated(self):
        self.peer.fault = "withdraw_health"
        self.assertEqual(await self.worker.once(), "failed")
        self.assertEqual(self.attempts(), [("health", "probe")])
        with self.assertRaises(Unavailable):
            self.original.pending()
        self.assertIsNone(self.bound)
        self.assertEqual((len(self.peer.calls), self.peer.admitted), (1, 0))
        self.no_effect()
