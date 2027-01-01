"""Disposable worker + PG17 + real mutual TLS. Only a synthetic response peer."""

import asyncio
import secrets
import signal
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from unittest.mock import patch
from uuid import UUID, uuid4

from apps.monitor import workload
from checks.catalogue import refresh
from checks.identities import INDIA, TENANT
from checks.install import CONTROL, connect
from checks.ordered import TrialGrant
from checks.paired_command import Prebind
from src.kestrel.adapters.inference.analysis import BASELINE, AnalysisClient, Runtime
from src.kestrel.adapters.inference.projection import LIVE_HEALTH
from src.kestrel.control.termination import retire
from src.kestrel.domain.plan import SalesPlan, period
from src.kestrel.domain.proposal import BYTE_FIXTURE
from src.kestrel.http.contract import ROOT, decode, encode
from src.kestrel.worker import review
from src.kestrel.worker.leases import Leases
from src.kestrel.worker.model import ModelRoute
from src.kestrel.worker.pilot import PilotWorker
from tests.contract.test_projection import completion, unpack
from tests.contract.test_termination import ISSUER, evidence
from tests.db.test_edits import EXCLUDE
from tests.db.test_pilot import PilotCase
from tests.integration.test_private_inference import Loopback


class Peer(Loopback):
    async def reply(self, reader, writer):
        head = (await reader.readuntil(b"\r\n\r\n")).decode("ascii").split("\r\n")
        headers = {k.lower(): v for k, v in (s.split(": ", 1) for s in head[1:] if s)}
        raw = await reader.readexactly(int(headers.get("content-length", "0")))
        self.assertEqual(writer.get_extra_info("peercert")["subjectAltName"], (("DNS", "worker.test"),))
        self.assertTrue(secrets.compare_digest(self.active.authorization(), headers["authorization"]))
        cid = headers["x-correlation-id"]
        self.calls.append((head[0], cid))
        if head[0] == "GET /health HTTP/1.1":
            body = encode(LIVE_HEALTH)
        else:
            self.assertEqual(head[0], "POST /v1/chat/completions HTTP/1.1")
            challenge = self.challenges[-1]
            self.assertEqual(str(challenge.correlation), cid)
            self.assertEqual(challenge.transport, len(self.calls))
            self.assertEqual(self.holder(challenge.challenge), "issued")
            if not self.admitted:
                self.assertEqual(raw + b"\n", (ROOT / "eval/memory/v1/adapter.json").read_bytes())
            else:
                self.assertEqual(unpack(raw)["summary"], "")
            self.admitted += 1
            doc = completion()
            if self.fault == "invalid" or self.fault == "repair" and self.admitted == 1:
                message = doc["choices"][0]["message"]
                message["content"] = encode(
                    decode(message["content"].encode()) | {"action": "edit_draft"}
                ).decode()
            if self.fault in ("wrong_year", "silent_removal"):
                message = doc["choices"][0]["message"]
                delta = (
                    {"period": period(2025)}
                    if self.fault == "wrong_year"
                    else {"changes": [{"field": "e2", "operation": "remove", "values": []}]}
                )
                message["content"] = encode(decode(message["content"].encode()) | delta).decode()
            body = encode(doc)
            self.entered.set()
            if self.fault == "drop":
                return
            if self.fault == "stall":
                await self.release.wait()
        if self.fault == ("withdraw_health" if head[0].startswith("GET ") else "withdraw"):
            body = b'{"error":"unavailable"}'
            writer.write(
                b"HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\n"
                b"Content-Type: application/json\r\n"
                + f"Content-Length: {len(body)}\r\nX-Correlation-ID: {cid}\r\n\r\n".encode()
                + body
            )
            await writer.drain()
            return
        writer.write(
            f"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nConnection: close\r\nX-Correlation-ID: {cid}\r\nContent-Length: {len(body)}\r\n\r\n".encode()
            + body
        )
        await writer.drain()


class GraphPeerCase(PilotCase):
    peer_type = Peer

    @classmethod
    def setUpClass(cls):
        cls.peer_type.setUpClass()
        cls.addClassCleanup(cls.peer_type.doClassCleanups)

    async def asyncSetUp(self):
        await super().asyncSetUp()
        refresh(self.admin)
        self.peer = self.peer_type()
        await self.peer.asyncSetUp()
        self.addAsyncCleanup(self.peer.asyncTearDown)
        self.peer.challenges = []
        self.peer.holder = lambda key: self.scalar(
            "SELECT status FROM kestrel.inference_attempts WHERE attempt_id=%s", key
        )
        self.runtime = Runtime(*BASELINE, datetime.now(UTC) + timedelta(minutes=2), run_id=uuid4())
        self.allowed = True

        def reserve(challenge):
            self.peer.challenges.append(challenge)
            return self.allowed

        self.route = ModelRoute(
            lambda: AnalysisClient(self.peer.make_client(), lambda: self.runtime, BYTE_FIXTURE), reserve
        )
        self.worker = PilotWorker(self.worker.jobs, self.warehouse, model=self.route)
        first = await self.ask(EXCLUDE)
        self.seed_turn = first["turn_id"]
        self.seed_result = first["result_id"]
        self.assertIn("350.00", first["answer"])
        self.assertEqual(self.peer.calls, [])
        self.args = self.command("Keep these filters for 2024.", 1)
        self.ticket = await self.api.createTurn(**self.args)
        self.turn = UUID(self.ticket["turn_id"])

    async def status(self):
        return await self.api.getTurn(turn_id=str(self.turn))

    def attempts(self):
        return self.admin.execute(
            "SELECT call_kind,status FROM kestrel.inference_attempts WHERE turn_id=%s ORDER BY transport",
            (self.turn,),
        ).fetchall()

    def no_effect(self):
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.operations WHERE turn_id=%s", self.turn), 0
        )
        self.assertEqual(
            self.scalar("SELECT version FROM kestrel.branches WHERE branch_id=%s", self.branch), 1
        )

    def expire(self):
        self.admin.execute(
            "UPDATE kestrel.turns SET lease_until=clock_timestamp()-interval '1 second' WHERE turn_id=%s",
            (self.turn,),
        )

    async def recover(self, status, *, prebound=None):
        self.expire()
        worker = PilotWorker(
            Leases(self.workers, self.worker.jobs.owners), self.warehouse, model=self.route
        )
        self.assertEqual(await worker.once(), "reconcile")
        self.assertEqual((await self.status())["status"], "reconciling")
        self.assertEqual(self.peer.admitted, 1)
        self.no_effect()
        old = self.peer.challenges[0]
        doc, view = evidence(
            challenge=old.challenge,
            correlation=old.correlation,
            original=old.run_id,
            ordinal=old.transport,
        )
        if prebound is not None:
            bound, marker = prebound
            self.assertTrue(bound.reservation == old)
            doc["command"] = str(bound.command)
            view = bound.witness(
                marker,
                replace(view, command=bound.command, receipt_sha256=sha256(encode(doc)).digest()),
            )
        with connect(CONTROL) as op:
            op.execute("SET ROLE k_control_owner")
            retire(op, TENANT, self.turn, encode(doc), issuer=ISSUER, observe=lambda _: view)
        self.expire()
        self.assertEqual(await worker.once(), "stopped")
        self.assertEqual((await self.status())["status"], status)
        self.assertEqual(self.attempts()[-1], ("analysis", "terminated"))
        self.assertEqual(len(self.peer.calls), 2)
        self.no_effect()


class Integrated(GraphPeerCase):
    async def delayed_fork(self, *, change_scope):
        # Hold a complete, valid response at the TLS peer. Both the application
        # admission and the generation reservation already exist at this point.
        self.peer.fault = "stall"
        work = asyncio.create_task(self.worker.once())
        try:
            await asyncio.wait_for(self.peer.entered.wait(), 3)
            self.assertEqual(self.attempts(), [("health", "probe"), ("analysis", "issued")])
            fork = await self.api.createBranch(
                thread_id=self.thread,
                idempotency_key=str(uuid4()),
                body={"from_turn_id": self.seed_turn},
            )
            if change_scope:
                self.source.execute(
                    "INSERT INTO sales_source.withdrawals VALUES(%s,%s,'India','F')",
                    (TENANT, INDIA),
                )
                try:
                    await self.rejected(self.api.getResult(result_id=self.seed_result), 404)
                finally:
                    self.source.execute(
                        """DELETE FROM sales_source.withdrawals
                           WHERE tenant_id=%s AND principal_id=%s AND product_id='F'""",
                        (TENANT, INDIA),
                    )
        finally:
            self.peer.release.set()
            disposition = await asyncio.wait_for(work, 5)
        self.assertEqual(self.attempts(), [("health", "probe"), ("analysis", "answered")])
        self.assertEqual((len(self.peer.calls), self.peer.admitted), (2, 1))
        self.assertEqual(
            self.admin.execute(
                """SELECT b.version, s.turn_id, s.state->'analysis'
                   FROM kestrel.branches b JOIN kestrel.analysis_states s
                     ON (b.tenant_id,b.head_state_id)=(s.tenant_id,s.state_id)
                   WHERE b.branch_id=%s""",
                (fork["branch_id"],),
            ).fetchall(),
            [(0, UUID(self.seed_turn), SalesPlan(year=2025, excluded=("F",)).analysis())],
        )
        return disposition, fork["branch_id"]

    async def test_delayed_reply_advances_only_the_original_branch(self):
        disposition, _ = await self.delayed_fork(change_scope=False)
        self.assertEqual(disposition, "succeeded")
        result = await self.status()
        self.assertEqual(result["analysis"], SalesPlan(year=2024, excluded=("F",)).analysis())
        self.assertEqual(result["committed_version"], 2)

    async def test_delayed_reply_after_fork_and_regrant_cannot_restore_alias(self):
        disposition, fork = await self.delayed_fork(change_scope=True)
        self.assertEqual(disposition, "denied")
        self.no_effect()
        self.assertIsNone(await self.worker.once())
        self.assertEqual(self.peer.admitted, 1)
        await self.rejected(self.api.getResult(result_id=self.seed_result), 404)
        # Reload the fork in a replacement worker. The old receipt cannot
        # authorize the saved product alias even after access is restored.
        ticket = await self.api.createTurn(**self.command("Keep these filters for 2024.", branch=fork))
        replacement = PilotWorker(
            Leases(self.workers, self.worker.jobs.owners), self.warehouse, model=self.route
        )
        self.assertEqual(await replacement.once(), "denied")
        result = await self.api.getTurn(turn_id=ticket["turn_id"])
        self.assertNotIn("analysis", result)
        self.assertNotIn("answer", result)
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.operations WHERE turn_id=%s", ticket["turn_id"]),
            0,
        )
        self.assertEqual(
            self.scalar(
                "SELECT count(*) FROM kestrel.inference_attempts WHERE turn_id=%s", ticket["turn_id"]
            ),
            0,
        )
        self.assertEqual((len(self.peer.calls), self.peer.admitted), (2, 1))

    async def test_exact_projection_and_approved_scope(self):
        self.assertEqual(await self.worker.once(), "succeeded")
        self.assertEqual(await self.api.createTurn(**self.args), self.ticket)
        self.assertIsNone(await self.worker.once())
        self.assertEqual(self.attempts(), [("health", "probe"), ("analysis", "answered")])
        result = await self.status()
        self.assertEqual(result["answer"], "India net revenue in 2024 excluding F was INR 180.00.")
        self.assertEqual(self.peer.admitted, 1)
        self.assertEqual(
            self.scalar("SELECT count(*) FROM kestrel.operations WHERE turn_id=%s", self.turn), 1
        )
        self.assertEqual(len({cid for _, cid in self.peer.calls}), 1)

    async def test_repair_does_not_echo_invalid_output(self):
        self.peer.fault = "repair"
        self.assertEqual(await self.worker.once(), "succeeded")
        self.assertEqual(
            self.attempts(),
            [("health", "probe"), ("analysis", "invalid"), ("health", "probe"), ("repair", "answered")],
        )
        self.assertEqual(len({c.challenge for c in self.peer.challenges}), 2)
        self.assertEqual(
            self.scalar("SELECT checkpoint->'attempts' FROM kestrel.turns WHERE turn_id=%s", self.turn),
            {"plan_repair": 1, "transport": 4},
        )
        self.assertIn("180.00", (await self.status())["answer"])

    async def test_malformed_repair_never_dispatches(self):
        self.peer.fault = "invalid"
        self.assertEqual(await self.worker.once(), "failed")
        self.assertEqual(self.peer.admitted, 2)
        self.assertEqual(self.attempts()[-1], ("repair", "invalid"))
        self.no_effect()

    async def rejected_decision(self, fault):
        self.peer.fault = fault
        before = self.source.execute("SELECT count(*) FROM kestrel_jobs.receipts").fetchone()
        with patch.object(self.warehouse, "preflight", wraps=self.warehouse.preflight) as explain:
            self.assertEqual(await self.worker.once(), "failed")
        explain.assert_not_called()
        self.assertEqual(
            self.attempts(),
            [("health", "probe"), ("analysis", "invalid"), ("health", "probe"), ("repair", "invalid")],
        )
        self.assertEqual((len(self.peer.calls), self.peer.admitted), (4, 2))
        self.assertEqual(len({cid for _, cid in self.peer.calls}), 1)
        self.assertEqual(await self.api.createTurn(**self.args), self.ticket)
        self.assertIsNone(await self.worker.once())
        self.assertEqual(len(self.peer.calls), 4)
        self.assertEqual(
            self.source.execute("SELECT count(*) FROM kestrel_jobs.receipts").fetchone(), before
        )
        self.no_effect()

    async def test_semantically_wrong_year_cannot_authorize_a_query(self):
        await self.rejected_decision("wrong_year")

    async def test_silent_removal_cannot_authorize_a_query(self):
        await self.rejected_decision("silent_removal")

    async def test_valid_model_cannot_override_required_review_outage(self):
        with (
            patch.object(review, "query", side_effect=TimeoutError),
            patch.object(self.warehouse, "receipt", wraps=self.warehouse.receipt) as effects,
        ):
            self.assertEqual(await self.worker.once(), "failed")
        self.assertEqual(self.attempts(), [("health", "probe"), ("analysis", "answered")])
        self.assertEqual((await self.status())["problem"]["code"], "dependency_offline")
        self.assertEqual(self.peer.admitted, 1)
        effects.assert_not_called()
        self.no_effect()

    async def test_catalogue_withdrawn_after_model_acceptance(self):
        original = self.warehouse.preflight

        def drift(*args, **kwargs):
            result = original(*args, **kwargs)
            refresh(self.admin)
            return result

        with patch.object(self.warehouse, "preflight", side_effect=drift):
            self.assertEqual(await self.worker.once(), "denied")
        self.assertEqual(self.attempts()[-1], ("analysis", "answered"))
        self.no_effect()

    async def test_unregistered_generation_has_zero_post_requests(self):
        self.allowed = False
        self.assertEqual(await self.worker.once(), "failed")
        self.assertEqual((len(self.peer.calls), self.peer.admitted), (1, 0))
        self.assertEqual(self.attempts()[-1], ("analysis", "not_sent"))
        self.no_effect()

    async def test_catalogue_changes_during_reservation_do_not_send_model_input(self):
        def replace_after_registration(challenge):
            self.peer.challenges.append(challenge)
            refresh(self.admin)
            return True

        self.worker.model = replace(self.route, reserve=replace_after_registration)
        self.assertEqual(await self.worker.once(), "denied")
        self.assertEqual(self.attempts(), [("health", "probe"), ("analysis", "not_sent")])
        self.assertEqual(
            (len(self.peer.challenges), len(self.peer.calls), self.peer.admitted), (1, 1, 0)
        )
        self.no_effect()

    async def test_missing_or_unqualified_observation_never_probes(self):
        self.runtime = replace(self.runtime, run_id=None)
        self.assertEqual(await self.worker.once(), "failed")
        self.assertEqual(self.peer.calls, [])
        self.assertEqual(self.attempts(), [])
        self.no_effect()

    async def test_transport_loss_keeps_admission_across_replacement(self):
        self.peer.fault = "drop"
        self.assertEqual(await self.worker.once(), "reconcile")
        self.assertEqual(self.attempts()[-1], ("analysis", "unknown"))
        await self.recover("failed")

    async def test_cancel_stalled_generation_ignores_late_response(self):
        self.peer.fault = "stall"
        work = asyncio.create_task(self.worker.once())
        try:
            await asyncio.wait_for(self.peer.entered.wait(), 2)
            await self.cancel(self.ticket)
            self.assertEqual(await asyncio.wait_for(work, 1.5), "reconcile")
        finally:
            self.peer.release.set()
        await self.recover("cancelled")

    async def child(self, mode):
        child = await asyncio.create_subprocess_exec(
            sys.executable,
            "-B",
            "-m",
            "tests.paired.crash_worker",
            cwd=ROOT,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
        )

        async def cleanup():
            if child.returncode is None:
                child.kill()
                await child.wait()

        self.addAsyncCleanup(cleanup)
        config = {"mode": mode, "turn": str(self.turn)}
        if mode == "issue":
            config.update(
                root=str(self.peer.path),
                port=self.peer.endpoint.port,
                token=self.peer.active.token,
                run=str(self.runtime.run_id),
            )
        child.stdin.write(encode(config) + b"\n")
        await child.stdin.drain()
        return child

    async def test_process_kill_after_generation_admission(self):
        self.source.close()
        self.peer.fault = "stall"
        issuing = await self.child("issue")
        try:
            self.assertEqual(await asyncio.wait_for(issuing.stdout.readline(), 15), b"reserved\n")
            (probe,) = self.peer.calls
            self.assertEqual(probe[0], "GET /health HTTP/1.1")
            command = uuid4()
            records = []

            def exchange(raw):
                self.assertFalse(records)
                record = encode(decode(raw, 512) | {"command": str(command)})
                records.append(record)
                return record, record

            gate = Prebind(self.turn, TrialGrant(self.peer.endpoint, self.runtime, lambda: self.allowed))
            with connect(CONTROL) as op:
                op.execute("SET ROLE k_control_owner")
                bound = gate.once(
                    op,
                    probe_correlation=UUID(probe[1]),
                    exchange=exchange,
                    observed_command=lambda: command,
                    confirm=lambda witnessed: witnessed == command,
                )
            self.peer.challenges.append(bound.reservation)
            issuing.stdin.write(b"ok\n")
            await issuing.stdin.drain()
            await asyncio.wait_for(self.peer.entered.wait(), 2)
            issuing.kill()
            self.assertEqual(await asyncio.wait_for(issuing.wait(), 2), -signal.SIGKILL)
        finally:
            self.peer.release.set()
        self.assertEqual(self.attempts(), [("health", "probe"), ("analysis", "issued")])
        before = workload(self.workers, self.worker.jobs.owners)
        self.assertEqual(before["counts"].get("model_issued"), 1)
        self.assertNotIn("reconcile", before["alerts"])
        self.expire()
        fresh = await self.child("recover")
        self.assertEqual(await asyncio.wait_for(fresh.stdout.readline(), 15), b"reconcile\n")
        self.assertEqual(await asyncio.wait_for(fresh.wait(), 5), 0)
        self.assertEqual(self.peer.admitted, 1)
        self.no_effect()
        for pool in (self.workers, self.pool):
            pending = workload(pool, self.worker.jobs.owners)
            self.assertEqual(pending["counts"].get("reconciling"), 1)
            self.assertIn("reconcile", pending["alerts"])
            self.assertNotIn(str(self.turn), str(pending))
            self.assertEqual(pending["counts"].get("model_issued"), 1 if pool is self.workers else None)
        (marker,) = records
        await self.recover("failed", prebound=(bound, marker))
        self.assertNotIn("reconcile", workload(self.workers, self.worker.jobs.owners)["alerts"])
