"""Operator-only K24 comparison with real PostgreSQL and a synthetic TLS peer."""

from dataclasses import replace
from hashlib import sha256
from uuid import UUID, uuid4

from psycopg.pq import TransactionStatus

from checks.catalogue import refresh
from checks.identities import TENANT
from checks.install import CONTROL, connect
from checks.ordered import TrialGrant
from checks.paired_command import Prebind
from src.kestrel.adapters.inference.private import Unavailable
from src.kestrel.control.termination import retire
from src.kestrel.http.contract import encode
from tests.contract.test_termination import ISSUER, evidence
from tests.paired.test_graph_tls import GraphPeerCase


class Binding(GraphPeerCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.operator = self.enterContext(connect(CONTROL))
        self.operator.execute("SET ROLE k_control_owner")
        self.gate = Prebind(
            self.turn, TrialGrant(self.peer.endpoint, self.runtime, lambda: self.allowed)
        )
        self.command_id = uuid4()
        self.exchanges = 0
        self.confirmations = 0
        self.bound = None
        self.worker.model = replace(self.route, reserve=self.reserve)

    def exchange(self, raw):
        self.assertEqual(self.operator.info.transaction_status, TransactionStatus.IDLE)
        self.exchanges += 1
        (r,) = self.peer.challenges
        fields = {
            "attempt": str(r.challenge),
            "correlation": str(r.correlation),
            "ordinal": 2,
            "worker": str(r.run_id),
            "revision": r.model_revision,
        }
        self.assertTrue(raw == encode(fields))
        self.record = encode(fields | {"command": str(self.command_id)})
        return self.record, self.record

    def witnessed_probe(self):
        (probe,) = self.peer.calls
        self.assertEqual(probe[0], "GET /health HTTP/1.1")
        return UUID(probe[1])

    def confirm(self, command):
        self.assertEqual(self.operator.info.transaction_status, TransactionStatus.IDLE)
        self.confirmations += 1
        return command == self.command_id

    def register(self, gate):
        return gate.once(
            self.operator,
            probe_correlation=self.witnessed_probe(),
            exchange=self.exchange,
            observed_command=lambda: self.command_id,
            confirm=self.confirm,
        )

    def reserve(self, r):
        self.route.reserve(r)
        self.bound = self.register(self.gate)
        self.assertTrue(self.bound.reservation == r)
        return True

    async def refused(self, expected=1, confirmed=0):
        self.assertEqual(await self.worker.once(), "failed")
        self.assertEqual(self.exchanges, expected)
        self.assertEqual(self.confirmations, confirmed)
        self.assertIsNone(self.bound)
        self.assertEqual(self.attempts(), [("health", "probe"), ("analysis", "not_sent")])
        self.assertEqual((len(self.peer.calls), self.peer.admitted), (1, 0))
        self.no_effect()
        with self.assertRaises(Unavailable):
            self.register(self.gate)
        self.assertEqual(self.exchanges, expected)

    async def test_different_reserved_record_holds_before_generation(self):
        exchange = self.exchange

        def altered(raw):
            first, second = exchange(raw)
            return first, b'{"ordinal":2,' + second[1:]

        self.exchange = altered
        await self.refused()

    async def test_matching_files_do_not_choose_the_command(self):
        exchange = self.exchange

        def changed(raw):
            records = exchange(raw)
            self.command_id = uuid4()
            return records

        self.exchange = changed
        await self.refused()

    async def test_withdrawal_inside_exchange(self):
        exchange = self.exchange

        def withdraw(raw):
            records = exchange(raw)
            self.allowed = False
            return records

        self.exchange = withdraw
        await self.refused()

    async def test_owner_change_while_awaiting_records(self):
        exchange = self.exchange

        def changed(raw):
            records = exchange(raw)
            self.operator.execute("RESET ROLE")
            return records

        self.exchange = changed
        await self.refused()

    async def test_catalogue_replaced_before_confirmation(self):
        exchange = self.exchange

        def switched(raw):
            records = exchange(raw)
            refresh(self.admin)
            return records

        self.exchange = switched
        await self.refused()

    async def test_no_second_exchange_after_lost_acknowledgement(self):
        exchange = self.exchange

        def lost(raw):
            exchange(raw)
            raise TimeoutError

        self.exchange = lost
        await self.refused()

    async def test_no_dispatch_after_lost_or_expired_confirmation(self):
        def lost(command):
            self.confirmations += 1
            raise TimeoutError

        self.confirm = lost
        await self.refused(confirmed=1)

    async def test_no_dispatch_after_grant_changes_during_confirmation(self):
        confirm = self.confirm

        def late(command):
            self.allowed = False
            return confirm(command)

        self.confirm = late
        await self.refused(confirmed=1)

    async def test_wrong_turn_does_not_leave_the_operator(self):
        self.gate = replace(self.gate, turn=uuid4())
        await self.refused(0)

    async def test_different_observed_probe_does_not_export_a_reservation(self):
        self.witnessed_probe = uuid4
        await self.refused(0)

    async def test_different_original_worker_does_not_export_a_reservation(self):
        grant = replace(self.gate.grant, runtime=replace(self.runtime, run_id=uuid4()))
        self.gate = replace(self.gate, grant=grant)
        await self.refused(0)

    async def test_non_owner_cannot_export_an_attempt(self):
        self.operator.execute("RESET ROLE")
        await self.refused(0)

    async def test_interruption_requires_independent_observation_of_same_command(self):
        self.peer.fault = "drop"
        self.assertEqual(await self.worker.once(), "reconcile")
        self.assertEqual(self.attempts()[-1], ("analysis", "unknown"))
        self.no_effect()
        (r,) = self.peer.challenges
        # The same callback cannot repeat and a fresh reader rejects the now
        # uncertain row before any exchange. A dispatch marker settles nothing.
        for gate in (self.gate, replace(self.gate)):
            with self.assertRaises(Unavailable):
                gate.once(
                    self.operator,
                    probe_correlation=r.correlation,
                    exchange=self.exchange,
                    observed_command=lambda: self.command_id,
                    confirm=self.confirm,
                )
        self.assertEqual(self.exchanges, 1)
        self.assertEqual(self.confirmations, 1)
        doc, view = evidence(
            challenge=r.challenge, correlation=r.correlation, original=r.run_id, ordinal=2
        )

        def settle(raw, marker, observation):
            retire(
                self.operator,
                TENANT,
                self.turn,
                raw,
                issuer=ISSUER,
                observe=lambda _: self.bound.witness(marker, observation),
            )

        with self.assertRaises(Unavailable):
            settle(encode(doc), self.record, view)
        raw = encode(doc | {"command": str(self.command_id)})
        trusted = replace(view, command=self.command_id, receipt_sha256=sha256(raw).digest())
        with self.assertRaises(Unavailable):
            settle(raw, self.record + b" ", trusted)
        with self.assertRaises(PermissionError):
            settle(raw, self.record, replace(trusted, clocks_agree=False))
        self.assertEqual(self.attempts()[-1], ("analysis", "unknown"))
        settle(raw, self.record, trusted)
        with self.assertRaises(PermissionError):
            settle(raw, self.record, trusted)
        self.expire()
        self.assertEqual(await self.worker.once(), "stopped")
        self.assertEqual(self.attempts()[-1], ("analysis", "terminated"))
        self.assertEqual((self.exchanges, len(self.peer.calls), self.peer.admitted), (1, 2, 1))
        self.no_effect()
