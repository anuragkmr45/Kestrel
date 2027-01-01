"""Real loopback TLS and a synthetic worker pipe. No deployment identity or live authority."""
import asyncio
import io
import os
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import datetime, timezone, timedelta
from hashlib import sha256
from pathlib import Path
import secrets
import shutil
import tempfile
from time import monotonic
import unittest
from unittest.mock import patch
from uuid import uuid4

from deploy.windows import (context_limit, development_cases, fixture, gateway, identity_store,
                            live_endpoint as live, loopback_client, metrics, private_endpoint as endpoint,
                            proposal, r08_probe, trace_probe)
from tests.windows import test_gateway, test_worker_scope
from tests.windows.test_model_service import Simulated


class LiveControls(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.server, cls.client = r08_probe.credentials()

    async def asyncSetUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.assertFalse(self.folder.is_relative_to(fixture.ROOT))
        self.token = secrets.token_hex(32)
        self.turn = str(uuid4())
        self.control = proposal.request(development_cases.exclusion())
        self.enterContext(patch.object(context_limit, "REQUEST_SHA256",
                                       sha256(fixture.encode(self.control) + b"\n").hexdigest()))
        for item in identity_store.MODEL_FILES:
            (self.folder / item).write_bytes(b"temporary stamp only")
        self.now = datetime.now(timezone.utc)
        self.identity = gateway.ServiceIdentity(self.token)
        settings = endpoint.Settings("127.0.0.1", "127.0.0.1", 0, self.identity,
                                     self.now + timedelta(minutes=5), self.server)
        self.initial = settings, self.folder, endpoint.stamp(self.folder, model=True)
        self.window = live.Window(*self.initial, monotonic() + 30)
        self.engine = Simulated()
        self.backend = self.engine.backend
        self.backend.run_id = uuid4().hex
        await self.backend.start()
        self.peaks = metrics.ResourcePeaks()
        self.service = live.Qualification(self.window, self.backend, self.peaks, self.control)

    async def send(self, addr, payload=None, *, denied=False, key=None):
        bearer = secrets.token_hex(32) if denied else self.token
        turn = key if key is not None or denied else self.turn
        return await loopback_client.exchange(addr, self.client, bearer, payload, key=turn)

    def test_default_disabled_and_service_material_cannot_enable_model(self):
        path = fixture.ROOT / "deploy/windows/model-endpoint.example.json"
        template = fixture.decode(path.read_bytes())
        self.assertIs(template["enabled"], False)
        self.assertTrue(all(template[k] is None for k in ("source", "address", "port")))
        def private(i):
            return ".".join(map(str, (10, 1, 2, i)))

        config = dict(template, enabled=True, address=private(10), source=private(11), port=44300)
        secret = dict(token=self.token, expires_at=self.window.settings.expires_at.isoformat())
        identity, _ = endpoint.parse(config, secret, self.now, model=True)
        self.assertEqual(identity.worker, template["worker"])
        with self.assertRaisesRegex(ValueError, "worker_profile"):
            endpoint.parse(dict(config, worker=endpoint.WORKER), secret, self.now, model=True)
        for seconds in (901, 3600):
            stale = dict(secret, expires_at=(self.now + timedelta(seconds=seconds)).isoformat())
            with self.assertRaisesRegex(ValueError, "expiry_or_worker"):
                endpoint.parse(config, stale, self.now, model=True, valid_until=self.window.settings.expires_at)
        with self.assertRaises(ValueError):
            endpoint.parse(config, secret, self.now)
        with self.assertRaises(ValueError):
            endpoint.parse(dict(config, protocol="MAC-R08-001"), secret, self.now, model=True)
        self.assertTrue(set(identity_store.MODEL_FILES).isdisjoint(identity_store.FILES))
        with self.assertRaises(OSError):
            endpoint.stamp(self.folder)
        with self.assertRaisesRegex(ValueError, "model_worker_required"):
            live.Qualification(self.window, gateway.Synthetic(), self.peaks, self.control)

    async def test_preconditions_before_credentials_worker_and_listener(self):
        with (patch.object(live.pilot_gates, "check", side_effect=ValueError("K19")) as check,
              patch.object(endpoint, "configured") as configured,
              patch.object(live.resident, "resident") as start,
              patch.object(asyncio, "start_server") as listen):
            for seconds in (True, 1.25, 0, 301, 900, 901):
                with self.assertRaisesRegex(ValueError, "bounded_window"):
                    await live.serve(seconds)
            with self.assertRaisesRegex(ValueError, "K19"):
                await live.serve(60)
            check.assert_called_once_with("K21")
            configured.assert_not_called()
            start.assert_not_called()
            listen.assert_not_called()

    async def test_wrong_identity_foreign_body_and_replay_never_dispatch(self):
        with self.assertRaisesRegex(fixture.Rejected, "invalid_fields"):
            self.service.decode(fixture.encode(self.control) + b"\n")
        async with self.service.loopback(self.server) as addr:
            denied = await self.send(addr, self.control, denied=True)
            ready = await self.send(addr)
            different = await self.send(addr, dict(self.control, max_tokens=64))
            self.assertEqual([denied.status, ready.status, different.status], [401, 200, 422])
            self.assertEqual(self.service.gate.dispatched, 0)
            first = await self.send(addr, self.control)
            again = await self.send(addr, self.control)
            self.assertTrue(first.echoed)
            self.assertEqual((first.status, again.status), (200, 503))
        report = self.service.report()
        self.assertEqual([report[k] for k in ("denied", "health", "dispatches", "replies")], [1] * 4)
        self.assertFalse(report["control_sequence"])
        self.assertEqual(report["engine"]["validated"], 1)
        self.assertEqual(self.engine.calls, ["start", "generate"])
        for field in (self.token, "correlation_id", "prompt", "messages", "choice", "worker.test"):
            self.assertNotIn(field, str(report))
        self.service.observations.rows[3].service_ms += 1
        with self.assertRaisesRegex(ValueError, "incomplete_trace"):
            self.service.report()
        self.assertEqual(self.engine.calls.count("generate"), 1)

    async def test_ready_or_late_denial_cannot_substitute_for_ordered_health(self):
        for ready, late in ((True, False), (False, True)):
            engine = Simulated()
            await engine.backend.start()
            service = live.Qualification(self.window, engine.backend, self.peaks, self.control)
            async with service.loopback(self.server) as addr:
                if not late:
                    self.assertEqual((await self.send(addr, denied=True)).status, 401)
                response = await loopback_client.exchange(addr, self.client, self.token, key=self.turn, ready=ready)
                self.assertEqual(response.status, 200)
                if late:
                    self.assertEqual((await self.send(addr, denied=True)).status, 401)
                self.assertEqual((await self.send(addr, self.control)).status, 200)
            counts = service.report()
            self.assertEqual([counts[k] for k in ("denied", "health", "dispatches", "replies")], [1] * 4)
            self.assertTrue(counts["validated"])
            self.assertFalse(counts["control_sequence"])

    async def test_mismatched_turn_does_not_dispatch_or_reopen_the_window(self):
        for extra in (False, True):
            with self.subTest(extra_health=extra):
                engine = Simulated()
                await engine.backend.start()
                service = live.PairedTrial(self.window, engine.backend, self.peaks, self.control)
                second = str(uuid4())
                async with service.loopback(self.server) as addr:
                    self.assertEqual((await self.send(addr, denied=True)).status, 401)
                    self.assertEqual((await self.send(addr)).status, 200)
                    if extra:
                        self.assertEqual((await self.send(addr, key=second)).status, 200)
                    wrong = await self.send(addr, self.control, key=second)
                    self.assertEqual(wrong.status, 503)
                    self.assertFalse(service.gate.ready)
                    self.assertEqual((await self.send(addr, self.control)).status, 503)
                report = service.report()
                self.assertFalse(report["control_sequence"])
                self.assertEqual((report["dispatches"], engine.calls), (0, ["start"]))
                self.assertNotIn(second, str(report))

    async def test_live_trial_requires_the_confirmed_controls_before_dispatch(self):
        for mode in ("none", "no_health", "ready", "no_denial", "reversed", "extra", "undrained"):
            with self.subTest(mode=mode):
                engine = Simulated()
                await engine.backend.start()
                service = live.PairedTrial(self.window, engine.backend, self.peaks, self.control)
                async with service.loopback(self.server) as addr:
                    if mode == "reversed":
                        self.assertEqual((await self.send(addr)).status, 200)
                    if mode not in {"none", "no_denial"}:
                        self.assertEqual((await self.send(addr, denied=True)).status, 401)
                    if mode not in {"none", "no_health", "reversed"}:
                        reply = await loopback_client.exchange(addr, self.client, self.token,
                                                               key=self.turn, ready=mode == "ready")
                        self.assertEqual(reply.status, 200)
                    if mode == "extra":
                        self.assertEqual((await self.send(addr)).status, 200)
                    if mode == "undrained":
                        service._drained -= 1
                    self.assertEqual((await self.send(addr, self.control)).status, 503)
                    self.assertFalse(service.gate.ready)
                self.assertFalse(service.report()["control_sequence"])
                self.assertEqual((service.gate.dispatched, engine.calls), (0, ["start"]))

    async def test_post_dispatch_review_cannot_combine_different_turns(self):
        # Inspect the shared evidence comparison independently of the paired admission guard.
        async with self.service.loopback(self.server) as addr:
            self.assertEqual((await self.send(addr, denied=True)).status, 401)
            self.assertEqual((await self.send(addr)).status, 200)
            self.assertEqual((await self.send(addr, self.control, key=str(uuid4()))).status, 200)
        result = self.service.report()
        self.assertFalse(result["control_sequence"])
        self.assertEqual((result["dispatches"], result["replies"]), (1, 1))
        self.assertEqual(self.engine.calls, ["start", "generate"])

    async def test_extra_arrival_during_paired_generation_suppresses_reply_and_retains_dispatch(self):
        started, finish = asyncio.Event(), asyncio.Event()
        original = self.backend.exchange

        async def delayed(packet):
            started.set()
            await finish.wait()
            return await original(packet)

        self.backend.exchange = delayed
        service = live.PairedTrial(self.window, self.backend, self.peaks, self.control)
        async with service.loopback(self.server) as addr, asyncio.timeout(5):
            self.assertEqual((await self.send(addr, denied=True)).status, 401)
            self.assertEqual((await self.send(addr)).status, 200)
            reply = asyncio.create_task(self.send(addr, self.control))
            try:
                await started.wait()
                self.assertEqual((await self.send(addr)).status, 200)
            finally:
                finish.set()
            self.assertEqual((await reply).status, 503)
            self.assertFalse(service.gate.ready)
        result = service.report()
        self.assertFalse(result["control_sequence"])
        self.assertEqual((result["dispatches"], result["replies"]), (1, 0))
        self.assertEqual(self.engine.calls, ["start", "generate"])

    async def test_evidence_loss_after_dispatch_does_not_erase_or_repeat_the_generation(self):
        async with self.service.loopback(self.server) as addr:
            self.assertEqual((await self.send(addr, denied=True)).status, 401)
            self.assertEqual((await self.send(addr)).status, 200)
            self.assertEqual((await self.send(addr, self.control)).status, 200)
        self.assertTrue(self.service.report()["control_sequence"])
        self.service._health_turn = None
        result = self.service.report()
        self.assertFalse(result["control_sequence"])
        self.assertEqual((result["dispatches"], result["replies"]), (1, 1))
        self.assertEqual(self.engine.calls, ["start", "generate"])
        self.assertNotIn(self.turn, str(result))

    async def test_withdrawal_during_success_write_retains_dispatch_and_holds_trial(self):
        service = live.PairedTrial(self.window, self.backend, self.peaks, self.control)
        original = service.send

        async def retire(writer, status, data, key):
            await original(writer, status, data, key)
            if service.consumed:
                (self.folder / "stop").touch()

        async with service.loopback(self.server) as addr, asyncio.timeout(5):
            with patch.object(service, "send", retire):
                self.assertEqual((await self.send(addr, denied=True)).status, 401)
                self.assertEqual((await self.send(addr)).status, 200)
                self.assertEqual((await self.send(addr, self.control)).status, 200)
        report = service.report()
        self.assertFalse(report["control_sequence"])
        self.assertEqual((report["dispatches"], report["replies"], report["denied"]), (1, 0, 1))
        self.assertEqual(self.engine.calls, ["start", "generate"])
        self.assertEqual(report["service_ms"]["n"], 1)
        self.assertEqual(service.traces.export()[-1]["outcome"], "unavailable")

    async def test_missing_bearer_receives_same_public_denial_but_is_not_the_negative_control(self):
        async with self.service.loopback(self.server) as addr:
            raw = test_gateway.packet(str(uuid4()), "")
            raw = raw.replace(b"Authorization: Bearer \r\n", b"")
            status, _, error = await test_gateway.call(addr, self.client, raw)
            self.assertEqual((status, fixture.decode(error)), (401, {"error": "unauthenticated"}))
            self.assertEqual((await self.send(addr)).status, 200)
            self.assertEqual((await self.send(addr, self.control)).status, 200)
        self.assertFalse(self.service.report()["control_sequence"])

    async def test_denial_from_a_different_leaf_cannot_prove_the_authorized_worker_was_challenged(self):
        folder = self.folder / "isolated"
        folder.mkdir()
        server, _ = await asyncio.to_thread(trace_probe.tls_pair, folder)
        openssl = shutil.which("openssl")
        if os.name == "nt" and not openssl:
            openssl = Path(os.environ["ProgramFiles"]) / "Git/usr/bin/openssl.exe"
        first = await asyncio.to_thread(test_worker_scope.client, folder, openssl)
        second = await asyncio.to_thread(test_worker_scope.client, folder, openssl)
        for challenged, matches in ((first, False), (second, True)):
            engine = Simulated()
            await engine.backend.start()
            scope = endpoint.ClientScope(openssl, endpoint.WORKER)
            settings = replace(self.window.settings, identity=gateway.ServiceIdentity(self.token, endpoint.WORKER),
                               tls=server, client_scope=scope)
            service = live.Qualification(replace(self.window, settings=settings), engine.backend, self.peaks, self.control)
            key = str(uuid4())
            async with service.loopback(server) as addr:
                negative = await loopback_client.exchange(addr, challenged, secrets.token_hex(32))
                self.assertEqual(negative.status, 401)
                self.assertIsNone(scope.leaf)
                health = await loopback_client.exchange(addr, second, self.token, key=key)
                result = await loopback_client.exchange(addr, second, self.token, self.control, key=key)
                self.assertTrue(health.echoed and result.echoed)
                self.assertEqual((health.status, result.status), (200, 200))
            report = service.report()
            self.assertEqual((report["dispatches"], report["denied"], report["health"]), (1, 1, 1))
            self.assertIs(report["control_sequence"], matches)
            for private in (key, sha256(scope.leaf).hexdigest(), self.token):
                self.assertNotIn(private, str(report))

    async def test_interrupted_denial_cannot_be_counted_as_confirmed(self):
        send = gateway.Gateway.send

        async def interrupted(service, writer, status, data, key):
            if status == 401:
                raise ConnectionAbortedError
            await send(service, writer, status, data, key)

        async with self.service.loopback(self.server) as addr:
            with patch.object(gateway.Gateway, "send", interrupted):
                with self.assertRaises((loopback_client.Discard, ConnectionError, asyncio.IncompleteReadError)):
                    await self.send(addr, denied=True)
            self.assertEqual((await self.send(addr)).status, 200)
            self.assertEqual((await self.send(addr, self.control)).status, 200)
        self.assertFalse(self.service.report()["control_sequence"])

    async def test_unsafe_state_never_delivers_a_generation(self):
        async with self.service.loopback(self.server) as addr:
            original = self.backend.exchange

            async def interrupted(packet):
                result = await original(packet)
                (self.folder / "stop").touch()
                return result

            self.backend.exchange = interrupted
            reply = await self.send(addr, self.control)
            self.assertEqual(reply.status, 503)
            self.assertEqual(self.service.responses, 0)
            self.assertFalse(self.service.gate.ready)
            self.assertEqual((await self.send(addr)).status, 503)
        self.assertEqual(self.service.report()["replies"], 0)

    async def test_oversubscription_and_invalid_result_cannot_generate_again(self):
        started, go = asyncio.Event(), asyncio.Event()
        original = self.backend.exchange

        async def slow(packet):
            started.set()
            await go.wait()
            return await original(packet)

        self.backend.exchange = slow
        self.engine.bad_count = True
        async with self.service.loopback(self.server) as addr, asyncio.timeout(5):
            first = asyncio.create_task(self.send(addr, self.control))
            try:
                await started.wait()
                self.assertEqual((await self.send(addr, self.control)).status, 429)
            finally:
                go.set()
            self.assertEqual((await first).status, 503)
            self.assertEqual((await self.send(addr, self.control)).status, 503)
        self.assertFalse(self.service.validated)
        self.assertEqual(self.engine.calls, ["start", "generate"])

    async def test_expiry_pressure_and_replacement_hold_while_idle(self):
        self.window.verify()
        expired = replace(self.window.settings, expires_at=self.now)
        for change in (dict(end=monotonic()), dict(settings=expired)):
            with self.assertRaisesRegex(ValueError, "expired"):
                replace(self.window, **change).verify()
        self.peaks.pressure = True
        with self.assertRaisesRegex(ValueError, "resource_or_engine"):
            await live.monitor(self.service)
        self.peaks.pressure = False
        (self.folder / identity_store.MODEL_FILES[1]).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "withdrawn"):
            await live.monitor(self.service)
        with (patch.object(live, "configuration", return_value=(*self.initial[:2], [])),
              patch.object(asyncio, "start_server") as start):
            with self.assertRaisesRegex(ValueError, "configuration_changed"):
                await live.pair(self.backend, self.peaks, self.control, self.initial, 60)
            start.assert_not_called()

    async def test_service_epoch_is_fixed_even_before_the_first_request(self):
        fresh = secrets.token_hex(32)
        self.identity.rotate(fresh)
        with self.assertRaisesRegex(fixture.Rejected, "unauthenticated"):
            self.window.verify()
        async with self.service.loopback(self.server) as addr:
            self.assertEqual((await self.send(addr)).status, 401)
            reply = await loopback_client.exchange(addr, self.client, fresh, self.control)
            self.assertEqual(reply.status, 503)
        self.assertEqual(self.engine.calls, ["start"])
        self.assertFalse(self.service.gate.ready)

    async def test_same_size_replacement_retires_the_window_before_dispatch(self):
        path = self.folder / identity_store.MODEL_FILES[1]
        async with self.service.loopback(self.server) as addr:
            self.assertEqual((await self.send(addr)).status, 200)
            info = path.stat()
            path.write_bytes(b"x" * info.st_size)
            os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
            self.assertEqual((await self.send(addr, self.control)).status, 503)
        self.assertEqual(self.engine.calls, ["start"])
        self.assertEqual(self.service.report()["dispatches"], 0)

    def test_private_observations_bind_current_run_and_do_not_overwrite(self):
        run = uuid4().hex
        path = live.private_record.runtime(self.window, run)
        before = path.read_bytes()
        rec = fixture.decode(before)
        self.assertEqual(rec["run_id"].replace("-", ""), run)
        self.assertLessEqual(datetime.fromisoformat(rec["expires_at"]), self.window.settings.expires_at)
        with self.assertRaises(FileExistsError):
            live.private_record.runtime(self.window, run)
        self.assertEqual(path.read_bytes(), before)
        for invalid in ("A" * 32, run + "/x", "0" * 32, str(uuid4()), None):
            with self.assertRaises(ValueError):
                live.private_record.runtime(self.window, invalid)
        key = str(uuid4())
        span = dict(correlation_id=key, stage="execute", outcome="ok", duration_ms=1)
        for rows in ([], [span, span], [dict(span, stage="health")], [dict(span, outcome="denied")],
                     [dict(span, correlation_id=str(uuid4()))], [dict(span, duration_ms=True)],
                     [dict(span, payload=None)]):
            with self.assertRaises((ValueError, TypeError)):
                live.private_record.span(self.folder, run, rows, key)
        self.assertFalse(list(self.folder.glob("span-*.json")))

    async def test_withdraw_during_preflight_never_releases_a_worker(self):
        @asynccontextmanager
        async def blocked(watch):
            (self.folder / "stop").touch()
            await asyncio.sleep(.35)
            if watch.held:
                raise ValueError("stopped_before_start")
            yield self.backend

        @asynccontextmanager
        async def samples(**kwargs):
            yield self.peaks

        with (patch.object(live, "configuration", return_value=self.initial),
              patch.object(live.resident, "resident", blocked),
              patch.object(live.qualification_case, "read", return_value=self.control),
              patch.object(live.metrics, "monitor", samples),
              patch.object(live.r08_probe, "credentials", return_value=(self.server, self.client)),
              patch.object(live.model_service, "check_local") as local,
              patch.object(live, "pair") as opened,
              self.assertRaisesRegex(ValueError, "stopped_before_start")):
            await live.serve(60)
        local.assert_not_called()
        opened.assert_not_called()

    def test_supervisor_protocol_separates_progress_and_readiness(self):
        async def start(seconds, *, ready):
            print("untrusted progress")
            ready()
            print("post-start progress")
            return {"retired": True}

        with (patch.object(live, "serve", start),
              patch("sys.stdout", new_callable=io.StringIO) as output):
            self.assertEqual(live.supervised(300), {"retired": True})
            self.assertEqual(output.getvalue().splitlines(), [live.READY])

    def test_interruption_before_readiness_produces_no_stdout(self):
        async def held(seconds, *, ready):
            print(live.READY)
            raise ValueError("withdrawn")

        with (patch.object(live, "serve", held),
              patch("sys.stdout", new_callable=io.StringIO) as output):
            with self.assertRaisesRegex(ValueError, "withdrawn"):
                live.supervised(300)
            self.assertEqual(output.getvalue(), "")

    async def test_failed_local_projection_prevents_pairing_and_retires(self):
        self.engine.bad_count = True

        @asynccontextmanager
        async def simulated(watch):
            try:
                yield self.backend
            finally:
                self.backend.withdraw()

        @asynccontextmanager
        async def observer(**kwargs):
            yield self.peaks

        with (patch.object(live, "configuration", return_value=self.initial),
              patch.object(live.resident, "resident", simulated),
              patch.object(live.qualification_case, "read", return_value=self.control),
              patch.object(live.metrics, "monitor", observer),
              patch.object(live.r08_probe, "credentials", return_value=(self.server, self.client)),
              patch.object(live, "pair") as opened):
            with self.assertRaisesRegex(ValueError, "token_or_schema"):
                await live.serve(60)
            opened.assert_not_called()
        self.assertTrue(self.backend.retired)
        self.assertFalse(list(self.folder.glob("runtime-*.json")))

    async def test_withdrawal_while_recording_runtime_prevents_binding(self):
        original = live.private_record.runtime

        def withdraw(*args):
            value = original(*args)
            (self.folder / "stop").touch()
            return value

        with (patch.object(live, "configuration", return_value=self.initial),
              patch.object(live.private_record, "runtime", withdraw),
              patch.object(asyncio, "start_server", side_effect=AssertionError("late_bind")) as start):
            with self.assertRaisesRegex(ValueError, "withdrawn"):
                await live.pair(self.backend, self.peaks, self.control, self.initial, 60)
            start.assert_not_called()
        self.assertEqual(len(list(self.folder.glob("runtime-*.json"))), 1)
        self.assertEqual(self.engine.calls, ["start", "health"])

    def test_new_stop_during_identity_inspection_blocks_model_authority(self):
        def change(*args, **kwargs):
            (self.folder / "stop").touch()
            return self.initial[2]

        with patch.object(endpoint, "stamp", side_effect=change):
            with self.assertRaisesRegex(ValueError, "withdrawn"):
                self.window.verify()

    async def test_withdrawal_while_recording_reply_preserves_span_but_holds_qualification(self):
        original = live.private_record.span

        def withdraw(*args):
            value = original(*args)
            self.identity.rotate(secrets.token_hex(32))
            return value

        with patch.object(live.private_record, "span", withdraw):
            report = await self.run_trial()
        self.assertFalse(report["control_sequence"])
        self.assertEqual((report["replies"], report["dispatches"]), (1, 1))

    async def test_one_worker_full_local_checks_then_restricted_loopback_then_retire(self):
        self.assertTrue((await self.run_trial())["control_sequence"])

    async def run_trial(self, publish=None, launch=live.serve):
        self.backend.startup_ns = 10000000
        self.peaks.samples = 3
        retired = []

        @asynccontextmanager
        async def simulated(watch):
            try:
                yield self.backend
            finally:
                self.backend.withdraw()
                retired.append(True)

        @asynccontextmanager
        async def observe(**kwargs):
            self.assertIs(kwargs["required"], True)
            yield self.peaks

        original = live.Qualification._listen
        addresses = asyncio.Queue()

        @asynccontextmanager
        async def local_only(service, tls, addr, port, peer):
            self.assertIs(type(service), live.PairedTrial)
            self.assertEqual((addr, port, peer), ("127.0.0.1", 0, "127.0.0.1"))
            self.assertEqual([s["input_tokens"] for s in self.backend.stats], [400, 6144])
            async with original(service, tls, addr, port, peer) as target:
                addresses.put_nowait(target)
                yield target

        with (patch.object(live, "configuration", return_value=self.initial) as config,
              patch.object(live.resident, "resident", simulated),
              patch.object(live.qualification_case, "read", return_value=self.control),
              patch.object(live.metrics, "monitor", observe),
              patch.object(live.r08_probe, "credentials", return_value=(self.server, self.client)),
              patch.object(live.Qualification, "_listen", local_only)):
            async with asyncio.timeout(6):
                signals = []

                def ready():
                    signals.append(addresses.qsize())
                    if publish is not None:
                        publish()

                task = asyncio.create_task(launch(4, ready=ready))
                try:
                    addr = await addresses.get()
                    self.assertEqual(signals, [1])
                    self.assertEqual((await self.send(addr, denied=True)).status, 401)
                    self.assertEqual((await self.send(addr)).status, 200)
                    self.assertEqual((await self.send(addr, self.control)).status, 200)
                    report = await task
                finally:
                    if not task.done():
                        task.cancel()
                        await asyncio.gather(task, return_exceptions=True)
            self.assertEqual(config.call_count, 2)
        self.assertTrue(report["retired"])
        self.assertEqual(report["paired"]["engine"]["observed"], 1)
        self.assertEqual(report["paired"]["engine"]["validated"], 1)
        self.assertEqual(report["local"]["window"]["input_tokens"]["max"], 6144)
        self.assertTrue(self.backend.retired)
        self.assertEqual(retired, [True])
        span, = self.folder.glob("span-*.json")
        runtime, = self.folder.glob("runtime-*.json")
        self.assertEqual(set(fixture.decode(span.read_bytes())),
                         {"correlation_id", "stage", "outcome", "duration_ms"})
        self.assertEqual(set(fixture.decode(runtime.read_bytes())),
                         {"model_revision", "tokenizer_sha256", "template_blob", "engine", "expires_at", "run_id"})
        self.assertNotIn(self.token, str(report))
        self.assertNotIn(self.backend.run_id, str(report))
        self.assertNotIn(fixture.decode(span.read_bytes())["correlation_id"], str(report))
        return report["paired"]
