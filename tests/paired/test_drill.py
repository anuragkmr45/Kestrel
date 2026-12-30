"""PG17 owner, separate sender roles, and two isolated mutual TLS listeners."""

from datetime import UTC, datetime, timedelta
from unittest import IsolatedAsyncioTestCase
from uuid import UUID, uuid4

from checks.drill import Drill, send
from checks.interruption import Replacement
from checks.ordered import TrialGrant
from checks.paired_application import application
from checks.paired_retirement import withdrawal
from src.kestrel.adapters.inference.analysis import BASELINE, Runtime
from src.kestrel.adapters.inference.private import Unavailable
from src.kestrel.http.contract import decode, encode
from tests.contract.test_paired_retirement import disposition, envelope, operator, windows_order
from tests.contract.test_termination import ISSUER, evidence
from tests.paired import test_graph_tls


class ApplicationDrill(IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        test_graph_tls.Peer.setUpClass()
        cls.addClassCleanup(test_graph_tls.Peer.doClassCleanups)

    async def listener(self):
        peer = test_graph_tls.Peer()
        await peer.asyncSetUp()
        self.addAsyncCleanup(peer.asyncTearDown)
        return peer

    async def test_recovery_after_deadline_and_held_duplicate(self):
        app = await self.enterAsyncContext(application())
        original = await self.listener()
        original.fault = "drop"
        original.challenges = []
        original.holder = lambda key: app.owner.execute(
            "SELECT status FROM kestrel.inference_attempts WHERE attempt_id=%s", (key,)
        ).fetchone()[0]
        expires = datetime.now(UTC) + timedelta(minutes=3)
        run = Runtime(*BASELINE, expires, uuid4())
        active = True
        grant = TrialGrant(original.endpoint, run, lambda: active)
        drill = await Drill.begin(app, grant)
        command = uuid4()
        bound = None

        def exchange(packet):
            marker = encode(decode(packet) | {"command": str(command)})
            return marker, marker

        def confirm():
            nonlocal bound
            self.assertEqual(len(original.calls), 1)
            bound = drill.gate.once(
                app.owner,
                probe_correlation=UUID(original.calls[0][1]),
                exchange=exchange,
                observed_command=lambda: command,
                confirm=lambda value: value == command,
            )
            original.challenges.append(bound.reservation)
            return True

        timings = await send(grant, lambda: original.current, confirm)
        self.assertIn("graph.plan", timings)
        active = False
        original.server.close()
        await original.server.wait_closed()
        self.assertEqual(original.admitted, 1)
        started = drill.issued(bound)
        self.assertEqual(drill.outstanding(bound)["alerts"].count("reconcile"), 1)
        # Simulate the two cold starts exceeding the original turn budget.
        app.owner.execute(
            """UPDATE kestrel.turns SET lease_until=clock_timestamp()-interval '2 seconds',
                   deadline_at=clock_timestamp()-interval '1 second' WHERE turn_id=%s""",
            (drill.pending.turn,),
        )
        next_peer = await self.listener()
        proposal, _ = evidence(
            challenge=bound.reservation.challenge,
            correlation=drill.pending.correlation,
            original=run.run_id,
            ordinal=2,
        )
        doc = windows_order(proposal | {"command": str(command)})
        next_run = envelope(doc["replacement"], expires) | {"restarted_at": doc["restarted_at"]}
        record = withdrawal(
            bound,
            encode(disposition(doc)),
            encode(next_run),
            expires=expires,
            issued_at=started,
            sender_fenced=not active,
        )
        fresh = TrialGrant(next_peer.endpoint, record.replacement, lambda: True)
        probe = await Replacement(bound, fresh, lambda: next_peer.current).once()
        self.assertEqual(len(next_peer.calls), 1)
        self.assertEqual(next_peer.admitted, 0)
        self.assertIn("reconcile", drill.outstanding(bound)["alerts"])
        status = datetime.now(UTC)
        doc["checked_at"] = status.isoformat()
        witness = operator(doc, datetime.now(UTC))

        async def close():
            return await drill.settle(
                record,
                probe,
                encode(doc),
                encode(witness),
                issuer=ISSUER,
                status_at=status,
                authorized=lambda: True,
            )

        self.assertEqual(await close(), "expired")
        with self.assertRaises(Unavailable):
            await close()
        self.assertEqual((original.admitted, next_peer.admitted), (1, 0))
