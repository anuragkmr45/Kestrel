"""Isolated continuous operator protocol, listener renewal, journal and resident tests."""
import asyncio
from datetime import UTC, datetime
import os
import shutil
import subprocess
from hashlib import sha256
from pathlib import Path
import secrets
import tempfile
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from deploy.windows import (admission, continuous_control as control, continuous_endpoint as endpoint,
                            continuous_service as service, dynamic_probe, fixture, gateway, runtime_worker,
                            loopback_client as client, metrics, private_endpoint, r08_probe)
from tests.windows.test_dynamic_plan import accept, pipe


def request(op, epoch, **args):
    return control.encode(dict(op=op, epoch=epoch, **args))


def csr():
    return b"-----BEGIN %s-----\nfixture\n-----END %s-----\n" % (control.CSR_LABEL, control.CSR_LABEL)


def commit(lease, **changes):
    proof = dict(successes=2, pairs_sha256=lease.pairs.hexdigest(),
                 browser=True, sql=True, follow_up=True, reopened=True)
    return request("commit", lease.epoch, **(proof | changes))


class SetupBudget(TestCase):
    def test_strict_activation_reserve_and_expired_setup(self):
        origin = 1800000000
        for remaining, ready in ((1200, True), (741, True), (740, False),
                                 (739, False), (0, False), (-1, False)):
            with self.subTest(remaining=remaining):
                report = control.setup_budget(control.utc(origin),
                                              wall=lambda: origin + 1200 - remaining)
                self.assertIs(report['ready'], ready)
                self.assertEqual(report['remaining_seconds'], remaining)
                self.assertEqual(control.timestamp(report['activate_before']), origin + 460)
                self.assertEqual(control.timestamp(report['setup_end']), origin + 1200)
                self.assertEqual(report['activation_remaining_seconds'], remaining - 740)

    def test_fractional_boundary_does_not_round_into_authority(self):
        origin = 1800000000
        for elapsed, ready in ((459.999, True), (460.0, False), (460.001, False)):
            with self.subTest(elapsed=elapsed):
                self.assertIs(control.setup_budget(control.utc(origin),
                              wall=lambda: origin + elapsed)['ready'], ready)

    def test_invalid_clock_and_noncanonical_request_hold(self):
        origin = 1800000000
        for now in (True, '1800000000', float('nan'), float('inf'), origin - 1):
            with self.subTest(now=now), self.assertRaises(ValueError):
                control.setup_budget(control.utc(origin), wall=lambda: now)
        with self.assertRaises(ValueError):
            control.setup_budget('2027-01-01T07:00:00Z', wall=lambda: origin)


class Cutoffs(TestCase):
    def setUp(self):
        self.now = 1800000000.75
        self.tick = 500.0
        self.lease = control.Lease(uuid4().hex, int(self.now), wall=lambda: self.now, clock=lambda: self.tick)
        self.lease.open(csr())

    def rotate(self):
        lease = self.lease
        raw = request("issue", lease.epoch + 1, utc=control.utc(self.now), bundle={})
        self.assertIsNone(lease.receive(control.frame(raw), True))
        lease.online(min(lease.end, self.now + 860.0))

    def answer(self):
        self.rotate()
        self.lease.health += 1
        self.lease.dispatches += 1
        self.lease.success(str(uuid4()))

    def test_epoch_order_proof_identity_and_no_repeat(self):
        lease = self.lease
        self.answer()
        with self.assertRaises(ValueError):
            lease.receive(control.frame(commit(lease)), True)
        self.answer()
        for raw in (commit(lease, sql=False), commit(lease, browser=1), commit(lease, follow_up=False),
                    commit(lease, pairs_sha256=""), commit(lease, reopened=False), commit(lease, successes=True),
                    request("ping", 1), request("issue", 3, bundle={}, utc=control.utc(self.now))):
            with self.assertRaises(ValueError):
                lease.receive(control.frame(raw), True)
        with self.assertRaises(ValueError):
            lease.receive(control.frame(commit(lease)), False)
        proof = lease.receive(control.frame(commit(lease)), True)
        self.assertEqual(control.timestamp(proof["end"]) - control.timestamp(proof["start"]), 21600)
        with self.assertRaises(ValueError):
            lease.receive(control.frame(commit(lease)), True)

    def test_six_hours_of_simulated_idle_with_final_short_leaf_and_no_extension(self):
        lease = self.lease
        self.answer()
        self.answer()
        lease.receive(control.frame(commit(lease)), True)
        end = lease.end
        while self.now + 15 < end:
            self.now += 15
            self.tick += 15
            lease.receive(control.frame(request("ping", lease.epoch)), True)
            if lease.until < end and lease.until - self.now <= 210:
                self.rotate()
            self.assertEqual(lease.end, end)
        self.assertGreater(lease.epoch, 24)
        self.assertEqual(lease.until, end)
        self.tick += end - self.now
        with self.assertRaises(ValueError):
            lease.check()
        self.assertEqual(lease.reason, "expired")

    def test_frame_bounds_and_repeated_or_ambiguous_control(self):
        for raw in (b'{"op":"ping","epoch":1,"epoch":1}\n', request("ping", True), request("ping", 2, x=0),
                    b'{"op":"ping","epoch":1.0}\n', request("unknown", 0), b"{}\n{}\n", b"x" * 32768 + b"\n",
                    b'{"op":"ping","epoch":0}', b"\r\n"):
            with self.assertRaises(ValueError):
                control.frame(raw)
        for utc in ("2026-01-01", "2026-01-01T00:00:00Z", control.utc(self.now + 31)):
            with self.assertRaises(ValueError):
                self.lease.receive(control.frame(request("issue", 1, utc=utc, bundle={})), True)
        with self.assertRaises(ValueError):
            self.lease.online(self.now + 901)
        self.tick += 60
        with self.assertRaises(ValueError):
            self.lease.receive(control.frame(request("ping", 0)), True)
        self.assertEqual(self.lease.reason, "heartbeat_lost")

    def test_preparation_timeout_and_early_revoke_latch(self):
        lease = self.lease
        self.now = lease.end
        with self.assertRaises(ValueError):
            lease.check()
        self.assertEqual(lease.reason, "verification_expired")
        other = control.Lease(uuid4().hex, int(self.now), wall=lambda: self.now)
        other.open(csr())
        self.assertEqual(other.receive(control.frame(request("revoke", 0)), False)["op"], "stopping")
        with self.assertRaises(ValueError):
            other.check()

    def test_power_request_released_on_failure(self):
        set_state = Mock(return_value=1)
        fake = SimpleNamespace(kernel32=SimpleNamespace(SetThreadExecutionState=set_state))
        with patch.object(service.ctypes, "windll", fake, create=True), patch.object(service.os, "name", "nt"):
            with self.assertRaises(RuntimeError), service.keep_awake():
                raise RuntimeError
        self.assertEqual([call.args[0] for call in set_state.call_args_list], [0x80000001, 0x80000000])


def invalid(packet, status="invalid_plan_scope"):
    wire = accept(packet)
    del wire["completion"]
    wire["status"] = status
    return wire


class Renewal(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.backend = pipe()
        await self.backend.start()
        self.backend.run_id = uuid4().hex
        self.answer = self.backend.exchange
        self.backend.exchange = self.observed
        self.answer.side_effect = accept
        self.lease = control.Lease(self.backend.run_id, int(control.time()))
        self.lease.open(csr())
        self.events = []
        self.permit = True
        self.broker = service.Broker(self.lease, SimpleNamespace(folder=self.folder, load=self.load, csr=csr()),
                                     self.backend, metrics.ResourcePeaks(), permit=lambda: self.permit,
                                     notify=lambda event, lease: self.events.append(event))
        self.addAsyncCleanup(self.broker.close_epoch)
        self.tls, self.client = await asyncio.to_thread(r08_probe.credentials)
        self.port = None
        await self.rotate()

    async def observed(self, packet):
        reply = await self.answer(packet)
        if packet["op"] == "observed_plan" and "stats" in reply:
            self.backend.receive = AsyncMock(return_value=reply)
            return dict(id=packet["id"], status="first_token",
                        input_tokens=reply["stats"]["input_tokens"], first_ns=reply["stats"]["first_ns"])
        return reply

    def load(self, bundle, cutoff):
        end = datetime.fromtimestamp(min(cutoff, int(control.time()) + 840), UTC)
        return private_endpoint.Settings("127.0.0.1", "127.0.0.1", 0, gateway.ServiceIdentity(self.secret),
                                         end, self.tls)

    async def rotate(self):
        self.secret = secrets.token_hex(32)
        # Capture the ephemeral loopback port without any private bind or enrollment.
        original = endpoint.Listener._listen
        from contextlib import asynccontextmanager

        @asynccontextmanager
        async def loopback(listener, tls, address, port, peer):
            async with original(listener, tls, address, port, peer) as actual:
                self.port = actual
                yield address, port

        with patch.object(endpoint.Listener, "_listen", loopback):
            response = await self.broker.handle(request("issue", self.lease.epoch + 1,
                                                        bundle={}, utc=control.utc(control.time())))
        self.assertEqual(response["op"], "online")

    async def send(self, key, *, analysis=False, secret=None):
        payload = dynamic_probe.request(question="unrecorded test") if analysis else None
        return await client.exchange(self.port, self.client, secret or self.secret, payload, key=key)

    async def turn(self):
        key = str(uuid4())
        for post in (False, True):
            reply = await self.send(key, analysis=post)
            self.assertEqual(reply.status, 200)
            self.assertTrue(reply.echoed)
        return key

    async def proof(self):
        first = await self.turn()
        previous = self.secret
        self.assertEqual((await self.send(str(uuid4()))).status, 429)
        await self.rotate()
        self.assertEqual((await self.send(str(uuid4()), secret=previous)).status, 401)
        self.assertEqual((await self.send(first)).status, 400)
        self.assertEqual((await self.send(first, analysis=True)).status, 400)
        second = await self.turn()
        self.assertEqual((await self.broker.handle(commit(self.lease)))["op"], "active")
        return [first, second]

    async def test_more_than_ten_turns_one_worker_two_identities_no_replay(self):
        keys = await self.proof()
        for _ in range(12):
            keys.append(await self.turn())
        pong = await self.broker.handle(request("ping", 2))
        self.assertEqual(self.events, ["online", "online", "active"])
        self.assertEqual(pong["run_id"], self.lease.run_id)
        self.assertEqual(pong["pairs_sha256"], sha256("".join(k + "\n" for k in keys).encode()).hexdigest())
        self.assertEqual((pong["health"], pong["successes"], pong["dispatches"], pong["idle"]), (14, 14, 14, True))
        self.assertEqual(len(list(self.folder.glob("cengine-*"))), 14)
        self.assertEqual(len(list(self.folder.glob("cfirst-*"))), 14)
        for path in self.folder.glob("cfirst-*"):
            sample = fixture.decode(path.read_bytes())
            self.assertEqual(set(sample), {"phase", "utc", "epoch", "input_tokens", "first_ns"})
            final = fixture.decode(path.with_name(path.name.replace("cfirst-", "cengine-")).read_bytes())
            self.assertTrue(all(sample[k] == final[k] for k in sample if k != "utc"))
        self.assertEqual(len(self.backend.stats), 1)
        for path in self.folder.iterdir():
            raw = path.read_bytes()
            self.assertNotIn(self.secret.encode(), raw)
            self.assertNotIn(b"unrecorded test", raw)

    async def test_rejection_after_proof_requires_exact_accounting_and_preserves_residency(self):
        pairs = await self.proof()
        expected = dict(status="rejected", reason="invalid_plan",
                        usage=dict(prompt_tokens=400, completion_tokens=65, total_tokens=465))
        for category in sorted(runtime_worker.PLAN_ERRORS | {"invalid_output"}):
            key = str(uuid4())
            self.assertEqual((await self.send(key)).status, 200)
            self.answer.side_effect = lambda packet: invalid(packet, category)
            reply = await self.send(key, analysis=True)
            self.assertEqual((reply.echoed, reply.status, fixture.decode(reply.body)), (True, 200, expected))
            pairs.append("rejected:" + key)
            self.assertEqual((await self.send(key, analysis=True)).status, 400)
            self.assertEqual((await self.send(key)).status, 400)
            pong = await self.broker.handle(request("ping", 2))
            self.assertTrue(pong["idle"])
            self.assertEqual(pong["pairs_sha256"], sha256("".join(k + "\n" for k in pairs).encode()).hexdigest())
            self.assertEqual((pong["successes"], pong["dispatches"]), (len(pairs), len(pairs)))
        self.assertEqual(len(list(self.folder.glob("creject-*"))), len(pairs) - 2)
        self.assertFalse(self.broker.listener.rejections)
        self.answer.side_effect = accept
        pairs.append(await self.turn())
        self.assertEqual(self.lease.pairs.hexdigest(), sha256("".join(k + "\n" for k in pairs).encode()).hexdigest())
        self.assertFalse(self.backend.retired)

    async def test_lost_terminal_after_first_token_retires_pipe_and_keeps_evidence(self):
        await self.proof()
        key = str(uuid4())
        self.assertEqual((await self.send(key)).status, 200)

        async def disconnect(packet):
            self.backend.receive = AsyncMock(side_effect=EOFError)
            return dict(id=packet["id"], status="first_token", input_tokens=310, first_ns=75)

        self.backend.exchange = disconnect
        self.assertEqual((await self.send(key, analysis=True)).status, 503)
        self.assertTrue(self.backend.retired)
        self.assertEqual((self.lease.dispatches, self.lease.successes), (3, 2))
        self.assertEqual(len(list(self.folder.glob("cfirst-*"))), 3)
        self.assertEqual(len(list(self.folder.glob("cengine-*"))), 2)
        self.assertFalse(list(self.folder.glob("creject-*")))
        with self.assertRaises(admission.Uncertain):
            await self.broker.close_epoch()

    async def test_proof_never_accepts_invalid_output(self):
        self.answer.side_effect = invalid
        key = str(uuid4())
        self.assertEqual((await self.send(key)).status, 200)
        self.assertEqual((await self.send(key, analysis=True)).status, 503)
        self.assertEqual(self.lease.successes, 0)
        with self.assertRaises(ValueError):
            self.lease.success(key, rejected=True)
        with self.assertRaises(ValueError):
            await self.rotate()
        self.assertFalse(list(self.folder.glob("creject-*")))

    async def test_unsupported_or_unmatched_worker_cannot_complete_via_prior_rejection(self):
        await self.proof()
        self.answer.side_effect = invalid
        await self.turn()
        for code, expected in (("unsupported", 503), ("invalid_input", 422), ("mismatch", 503)):
            def broken(packet):
                if code == "mismatch":
                    return invalid(packet) | {"id": uuid4().hex}
                return dict(id=packet["id"], status=code)

            self.answer.side_effect = broken
            key = str(uuid4())
            self.assertEqual((await self.send(key)).status, 200)
            self.assertEqual((await self.send(key, analysis=True)).status, expected)
        self.assertTrue(self.backend.retired)
        self.assertEqual(self.lease.successes, 3)
        self.assertEqual(len(list(self.folder.glob("creject-*"))), 1)
        with self.assertRaises(admission.Uncertain):
            await self.broker.close_epoch()

    async def test_over_budget_progress_retires_before_any_rejection_or_use_of_the_terminal(self):
        await self.proof()
        self.answer.side_effect = invalid
        key = str(uuid4())
        self.assertEqual((await self.send(key)).status, 200)
        payload = dynamic_probe.request(budget=dict(input=399, output=100, rows=10))
        result = await client.exchange(self.port, self.client, self.secret, payload, key=key)
        self.assertEqual(result.status, 503)
        self.assertEqual(self.lease.successes, 2)
        self.assertFalse(list(self.folder.glob("creject-*")))
        self.assertTrue(self.backend.retired)
        self.assertEqual(len(list(self.folder.glob("cfirst-*"))), 2)
        self.assertEqual(len(list(self.folder.glob("cengine-*"))), 2)
        self.backend.receive.assert_not_called()
        self.assertEqual((await self.send(str(uuid4()))).status, 503)
        with self.assertRaises(admission.Uncertain):
            await self.broker.close_epoch()

    async def test_lost_evidence_cannot_publish_rejection(self):
        await self.proof()
        self.answer.side_effect = invalid
        other = str(uuid4())
        self.assertEqual((await self.send(other)).status, 200)
        original = endpoint.private_record.record

        def failed_record(folder, kind, internal, fields):
            if kind == "creject":
                raise OSError
            original(folder, kind, internal, fields)

        with patch.object(endpoint.private_record, "record", failed_record):
            self.assertEqual((await self.send(other, analysis=True)).status, 503)
        self.assertEqual(self.lease.successes, 2)
        self.assertEqual(self.lease.reason, "evidence_failure")
        self.assertEqual(len(list(self.folder.glob("cfirst-*"))), 3)
        self.assertEqual(len(list(self.folder.glob("cengine-*"))), 3)

    async def test_credential_change_during_negative_reply_withholds_receipt(self):
        await self.proof()
        key = str(uuid4())
        self.assertEqual((await self.send(key)).status, 200)

        def withdraw(packet):
            self.broker.listener.identity.rotate(secrets.token_hex(32))
            return invalid(packet)

        self.answer.side_effect = withdraw
        self.assertEqual((await self.send(key, analysis=True)).status, 401)
        self.assertEqual(self.lease.successes, 2)
        self.assertEqual(len(list(self.folder.glob("cengine-*"))), 3)
        self.assertFalse(list(self.folder.glob("creject-*")))

    async def test_post_drain_loss_cannot_confirm_negative_reply(self):
        await self.proof()
        key = str(uuid4())
        self.assertEqual((await self.send(key)).status, 200)
        self.answer.side_effect = invalid
        listener = self.broker.listener
        send = listener.send

        async def withdraw(*args):
            await send(*args)
            self.lease.stop("revoked")

        listener.send = withdraw
        reply = await self.send(key, analysis=True)
        self.assertEqual(reply.status, 200)
        self.assertEqual(self.lease.successes, 2)
        self.assertEqual(self.broker.journal.errors, 1)
        self.assertFalse(listener.rejections)
        with self.assertRaises(ValueError):
            await self.broker.handle(request("ping", 2))

    async def test_unpaired_invalid_and_withdrawn_admissions(self):
        key = str(uuid4())
        self.assertEqual((await self.send(key, analysis=True)).status, 400)
        self.assertEqual((await self.send(key)).status, 200)
        self.assertFalse(self.broker.idle())
        with self.assertRaises(ValueError):
            await self.rotate()
        self.permit = False
        with self.assertRaises(ValueError):
            self.broker.verify()
        self.assertFalse(self.lease.dispatches)

    async def test_interrupted_channel_closes_epoch_and_retains_evidence(self):
        await self.turn()
        reader, writer = asyncio.StreamReader(), Mock()
        reader.feed_eof()
        from unittest.mock import AsyncMock
        writer.drain = AsyncMock()
        with patch.object(self.lease, "open", return_value={"op": "open"}):
            await self.broker.run(reader, writer)
        self.assertEqual(self.lease.reason, "control_lost")
        self.assertIsNone(self.broker.bound)
        self.assertEqual(len(list(self.folder.glob("cfinish-*"))), 1)

    async def test_identity_fault_prevents_authorized_dispatch(self):
        self.assertEqual((await self.send(str(uuid4()), secret=secrets.token_hex(32))).status, 401)
        self.assertEqual(self.lease.health, 0)
        self.assertTrue(self.broker.idle())
        self.broker.peaks.pressure = True
        self.assertEqual((await self.send(str(uuid4()))).status, 503)
        self.assertFalse(self.lease.dispatches)

    async def test_cancelled_request_does_not_reopen_the_slot_or_replace_the_worker(self):
        await self.proof()
        entered, release = asyncio.Event(), asyncio.Event()

        async def delayed(packet):
            entered.set()
            await release.wait()
            return accept(packet)

        self.answer.side_effect = delayed
        key = str(uuid4())
        self.assertEqual((await self.send(key)).status, 200)
        work = asyncio.create_task(self.send(key, analysis=True))
        try:
            await asyncio.wait_for(entered.wait(), 2)
            work.cancel()
            await asyncio.gather(work, return_exceptions=True)
            async with asyncio.timeout(2):
                while self.broker.listener.connections:
                    await asyncio.sleep(0.01)
            self.assertFalse(self.broker.idle())
            self.assertEqual(self.broker.listener.gate.active, 1)
            self.assertEqual((await self.send(key, analysis=True)).status, 400)
        finally:
            release.set()
            await asyncio.gather(work, return_exceptions=True)
        async with asyncio.timeout(2):
            while not self.broker.idle():
                await asyncio.sleep(0.01)
        self.assertEqual((self.lease.successes, self.lease.dispatches), (2, 3))
        self.assertFalse(self.backend.retired)
        await self.turn()
        self.assertEqual((self.lease.successes, self.lease.dispatches), (3, 4))

    async def test_two_in_flight_then_backpressure_no_third_admission(self):
        await self.proof()
        entered, release = asyncio.Event(), asyncio.Event()

        async def delayed(packet):
            entered.set()
            await release.wait()
            return accept(packet)

        self.answer.side_effect = delayed
        calls = []
        try:
            for index in range(2):
                key = str(uuid4())
                self.assertEqual((await self.send(key)).status, 200)
                calls.append(asyncio.create_task(self.send(key, analysis=True)))
                if index == 0:
                    await asyncio.wait_for(entered.wait(), 2)
            async with asyncio.timeout(2):
                while not self.broker.listener.gate.depth:
                    await asyncio.sleep(0.01)
            self.assertEqual((await self.send(str(uuid4()))).status, 429)
            self.assertFalse(self.broker.idle())
        finally:
            release.set()
            replies = await asyncio.gather(*calls)
        self.assertEqual([r.status for r in replies], [200, 200])
        self.assertEqual(self.broker.listener.gate.peak_running, 1)
        self.assertEqual(self.broker.listener.gate.peak_waiting, 1)


class TemporaryIssuer(TestCase):
    """Use disposable, short-lived OpenSSL test leaves without installing trust."""

    def setUp(self):
        from tests.windows.test_endpoint import private
        from deploy.windows import trace_probe
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.openssl = shutil.which("openssl") or Path(os.environ["ProgramFiles"]) / "Git/usr/bin/openssl.exe"
        trace_probe.tls_pair(self.base)
        self.ca = (self.base / "ca.crt").read_text(encoding="ascii")
        self.folder = self.base / "protected"
        self.folder.mkdir()
        self.config = dict(address=private(2), source=private(1), port=18000, worker=private_endpoint.MODEL_WORKER,
                           enabled=True, protocol="MAC-K21-002")
        self.enterContext(patch.object(endpoint.store, "check_path"))
        self.run_local("req", "-new", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-noenc",
                       "-subj", "/CN=" + endpoint.enrollment.MODEL_SUBJECT.decode(),
                       "-out", str(self.folder / endpoint.enrollment.MODEL_REQUEST),
                       "-keyout", str(self.folder / endpoint.enrollment.MODEL_KEY))
        (self.base / "index").touch()
        (self.base / "seq").write_text("1000\n", encoding="ascii")
        (self.base / "ca.cnf").write_text(
            "[ca]\ndefault_ca=authority\n[authority]\ndatabase=index\nserial=seq\nnew_certs_dir=.\n"
            "certificate=ca.crt\nprivate_key=ca.key\ndefault_md=sha256\nunique_subject=no\n"
            "policy=common\n[common]\ncommonName=supplied\n[server]\n"
            "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
            "extendedKeyUsage=serverAuth\nsubjectAltName=IP:" + self.config["address"] + "\n"
            "subjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid:always\n", encoding="ascii")
        self.credentials = endpoint.Credentials(self.config, self.folder, None, self.openssl, set())

    def run_local(self, *args):
        subprocess.run([str(self.openssl), *args], cwd=self.base, timeout=8, shell=False, check=True,
                       capture_output=True, stdin=subprocess.DEVNULL)

    def issue(self, lifetime):
        end = int(control.time()) + lifetime
        self.run_local("ca", "-config", "ca.cnf", "-batch", "-notext", "-in",
                       str(self.folder / endpoint.enrollment.MODEL_REQUEST),
                       "-enddate", datetime.fromtimestamp(end, UTC).strftime("%Y%m%d%H%M%SZ"),
                       "-extensions", "server", "-out", "leaf")
        return {"root.crt": self.ca, "server.crt": (self.base / "leaf").read_text(encoding="ascii"),
                "identity.json": {"token": secrets.token_hex(32), "expires_at": control.utc(end)}}

    def test_fresh_leaf_same_csr_short_final_epoch_no_bearer_on_disk(self):
        first = self.issue(810)
        stop = int(control.time()) + 900
        ready = self.credentials.load(first, stop)
        self.assertEqual(ready.identity.worker, private_endpoint.MODEL_WORKER)
        with self.assertRaisesRegex(ValueError, "issuer_or_reuse"):
            self.credentials.load(first, stop)
        second = self.issue(90)
        with self.assertRaisesRegex(ValueError, "issuer_or_reuse"):
            self.credentials.load(second | {"identity.json": first["identity.json"]}, stop)
        updated = self.credentials.load(second, stop)
        self.assertNotEqual(ready.identity, updated.identity)
        self.assertLess(updated.expires_at, ready.expires_at)
        self.assertEqual({p.name for p in self.folder.iterdir()},
                         {endpoint.enrollment.MODEL_KEY, endpoint.enrollment.MODEL_REQUEST})

    def test_issuer_reuse_overlong_and_bad_cutoff_denied(self):
        bundle = self.issue(920)
        stop = int(control.time()) + 900
        key = endpoint.issuer_key(self.openssl, self.ca.encode("ascii"))
        self.credentials.previous.add(key)
        with self.assertRaisesRegex(ValueError, "issuer_or_reuse"):
            self.credentials.load(bundle, stop)
        self.credentials.previous.clear()
        with self.assertRaisesRegex(ValueError, "overlong_authority"):
            self.credentials.load(bundle, stop)
        bundle["identity.json"]["expires_at"] = control.utc(stop - 10)
        with self.assertRaisesRegex(ValueError, "model_certificate_lifetime"):
            self.credentials.load(bundle, stop)
        self.assertFalse((self.folder / endpoint.store.MODEL_FILES[3]).exists())
