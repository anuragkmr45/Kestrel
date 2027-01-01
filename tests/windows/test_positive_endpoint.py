"""K25 and K32 ordered authenticated controls. No model, peer access or durable settlement."""
import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import os
from pathlib import Path
import secrets
import shutil
import tempfile
from time import monotonic, monotonic_ns
import unittest
from unittest.mock import patch
from uuid import UUID, uuid4

from deploy.windows import (comparison_record as record, development_cases, fixture, gateway,
                            identity_store, live_endpoint,
                            loopback_client, metrics, period_cases, positive_cases as cases, positive_endpoint as trial,
                            private_endpoint, proposal, r08_probe)
from tests.windows import test_positive_cases as placeholders
from tests.windows.test_model_service import Simulated


class Channel:
    def __init__(self):
        self.outgoing = asyncio.Queue()
        self.incoming = asyncio.Queue()
        self.address = None

    def emit(self, raw):
        self.outgoing.put_nowait(fixture.decode(raw))

    async def receipts(self, end):
        async with asyncio.timeout_at(end):
            return await self.incoming.get()

    settlement = receipts


class FrozenService(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.server, cls.client = r08_probe.credentials()

    async def asyncSetUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        for name in identity_store.MODEL_FILES:
            (self.folder / name).write_bytes(b"disposable")
        self.token = secrets.token_hex(32)
        self.run = uuid4()
        openssl = shutil.which("openssl")
        if os.name == "nt" and not openssl:
            openssl = Path(os.environ["ProgramFiles"]) / "Git/usr/bin/openssl.exe"
        identity = gateway.ServiceIdentity(self.token)
        scope = private_endpoint.ClientScope(openssl, identity.worker)
        config = private_endpoint.Settings("127.0.0.1", "127.0.0.1", 0, identity,
                                          datetime.now(UTC) + timedelta(minutes=7), self.server, scope)
        self.window = live_endpoint.Window(config, self.folder, private_endpoint.stamp(self.folder, model=True),
                                           monotonic() + 15)
        self.raw = placeholders.expected(placeholders.data())
        self.enterContext(patch.object(cases, "REQUESTS", sha256(self.raw).hexdigest()))
        self.packets = cases.packets(self.raw)
        self.worker = Simulated()
        self.wrong_year = self.wrong_count = False

        async def exchange(packet):
            if packet["op"] != "generate":
                return await self.worker.exchange(packet)
            pos = self.worker.calls.count("generate")
            context = proposal.servable(packet["payload"])
            year = cases.year(context["request"])
            self.worker.changes.update(period=period_cases.calendar(4049 - year if self.wrong_year else year))
            answer = await self.worker.exchange(packet)
            answer["stats"]["input_tokens"] = cases.RENDERED[pos] + int(self.wrong_count)
            return answer

        backend = self.worker.backend
        backend.exchange = exchange
        await backend.start()
        backend.run_id = self.run.hex
        self.service = trial.Comparison(self.window, backend, metrics.ResourcePeaks(), self.raw)
        self.rows = []

    def receipt(self, key, *, status=None):
        self.rows.append(dict(position=1 + len(self.rows) // 2, transport=1 if not status else 2,
                              call_kind="analysis" if status else "health", status=status or "probe",
                              key=key, runtime_id=str(self.run)))

    def frame(self, state="compared_pending"):
        return fixture.encode(dict(result=state, receipts=self.rows)) + b"\n"

    async def call(self, address, key, position=None):
        packet = self.packets[position] if position is not None else None
        reply = await loopback_client.exchange(address, self.client, self.token, packet, key=key)
        self.assertTrue(reply.echoed)
        return reply.status

    @asynccontextmanager
    async def supervised(self, channel, settings):
        listen = gateway.Gateway._listen
        initial = settings, self.folder, self.window.expected

        @asynccontextmanager
        async def opened(service, *args):
            self.service = service
            async with listen(service, *args) as address:
                channel.address = address
                yield address

        @asynccontextmanager
        async def monitor(**kwargs):
            peaks = metrics.ResourcePeaks()
            peaks.samples = 2
            yield peaks

        @asynccontextmanager
        async def worker(watch, **options):
            self.assertEqual(options, {"dynamic": True} if self.service.dynamic else {})
            backend = self.worker.backend
            backend.startup_ns = 150000
            watch.worker = backend
            try:
                yield backend
            finally:
                backend.withdraw()

        with (patch.object(gateway.Gateway, "_listen", opened),
              patch.object(trial, "settings", return_value=initial),
              patch.object(cases, "read", return_value=self.raw),
              patch.object(metrics, "monitor", monitor),
              patch.object(trial.resident, "resident", worker)):
            yield

    async def test_short_remaining_credential_never_starts_a_listener(self):
        channel = Channel()
        settings = replace(self.window.settings, expires_at=datetime.now(UTC) + timedelta(seconds=365))
        async with self.supervised(channel, settings):
            with self.assertRaisesRegex(ValueError, "insufficient_listener_time"):
                await trial.run(channel)
        self.assertIsNone(channel.address)
        self.assertTrue(channel.outgoing.empty())
        self.assertTrue(self.worker.backend.retired)
        self.assertNotIn("generate", self.worker.calls)

    async def test_operator_compares_all_twenty_and_confirms_withdrawal(self):
        channel = Channel()
        async with self.supervised(channel, self.window.settings):
            async with asyncio.timeout(9):
                self.assertIsNone(self.service.client_scope.leaf)
                trial.authority(self.service)
                task = asyncio.create_task(trial.run(channel))
                ready = await channel.outgoing.get()
                self.assertEqual(ready["run_id"], str(self.run))
                for index in range(cases.COUNT):
                    key = str(uuid4())
                    self.assertEqual(await self.call(channel.address, key), 200)
                    self.receipt(key)
                    self.assertEqual(await self.call(channel.address, key, index), 200)
                    self.receipt(key, status="answered")
                channel.incoming.put_nowait(self.frame())
                close = await channel.outgoing.get()
                self.assertEqual(tuple(close), ("run_id", "receipts_sha256") + record.CLOSE + ("empty",))
                self.assertEqual(close["receipts_sha256"], sha256(fixture.encode(self.rows)).hexdigest())
                self.assertEqual(tuple(close[k] for k in record.CLOSE), (True, 10, 20, 10, 0, 0, 0, True, True))
                self.assertTrue(close["empty"])
                channel.incoming.put_nowait(True)
                report = await task
        self.assertTrue(report["closed"] and report["retired"] and self.worker.backend.retired)
        self.assertIsNotNone(self.service.client_scope.leaf)
        self.assertEqual((report["matches"], report["dispatches"], report["validated"]), (10, 10, 10))
        self.assertEqual([v[0] for v in report["tokens"]], list(cases.RENDERED))
        self.assertEqual(len(report["intervals"]), 10)
        self.assertEqual(report["engine_us"], [[10, 20]] * 10)
        self.assertTrue(all(len(pair) == 3 and all(type(n) is int and n >= 0 for n in pair)
                            for pair in report["intervals"]))
        self.assertNotIn(str(self.run), str(report))
        self.assertFalse(self.service.gate.ready)
        self.assertEqual(self.worker.calls.count("generate"), 10)

    async def test_lost_comparison_retains_a_measured_prefix_and_stops(self):
        channel = Channel()
        listen = self.service._listen

        @asynccontextmanager
        async def opened(*args):
            async with listen(*args) as address:
                channel.address = address
                yield address

        with patch.object(self.service, "_listen", opened):
            async with asyncio.timeout(5):
                task = asyncio.create_task(trial.paired(self.service, channel))
                await channel.outgoing.get()
                key = str(uuid4())
                self.assertEqual(await self.call(channel.address, key), 200)
                self.assertEqual(await self.call(channel.address, key, 0), 200)
                channel.incoming.put_nowait(None)
                self.assertEqual(await channel.outgoing.get(), {"held": True})
                observed = await task
        self.assertTrue(observed["held"])
        self.assertFalse(observed["closed"])
        self.assertIsNone(observed["transport"])
        self.assertEqual((observed["measured"], observed["dispatches"]), (1, 1))
        self.assertEqual(self.worker.calls.count("generate"), 1)
        self.assertFalse(self.service.gate.ready)
        self.assertNotIn(key, str(observed))

    async def test_certificate_withdrawal_after_health_stops_dispatch(self):
        async with self.service.loopback(self.server) as address:
            key = str(uuid4())
            self.assertEqual(await self.call(address, key), 200)
            self.service.client_scope.deadline = 0
            with self.assertRaises(fixture.Rejected):
                trial.authority(self.service)
            reply = await loopback_client.exchange(address, self.client, self.token, self.packets[0], key=key)
            self.assertEqual(reply.status, 401)
        self.assertNotIn("generate", self.worker.calls)

    async def test_unknown_position_has_no_close_and_no_second_call(self):
        async with self.service.loopback(self.server) as address:
            key = str(uuid4())
            self.assertEqual(await self.call(address, key), 200)
            self.receipt(key)
            self.assertEqual(await self.call(address, key, 0), 200)
            self.receipt(key, status="unknown")
            self.assertEqual(await self.call(address, key), 503)
            self.assertEqual(self.worker.calls.count("generate"), 1)
        decision, close = record.compare(self.service, self.run.hex, self.frame("held_reconcile"))
        self.assertIsNone(close)
        self.assertEqual((decision["unresolved"], decision["omitted"]), (1, 9))

    async def test_mismatch_or_reordered_packet_never_reaches_generation(self):
        async with self.service.loopback(self.server) as address:
            key = str(uuid4())
            self.assertEqual(await self.call(address, key), 200)
            self.assertEqual(await self.call(address, key, 1), 422)
            self.assertEqual(await self.call(address, key, 0), 503)
        self.assertNotIn("generate", self.worker.calls)

    async def test_changed_correlation_holds_before_admission(self):
        async with self.service.loopback(self.server) as address:
            self.assertEqual(await self.call(address, str(uuid4())), 200)
            self.assertEqual(await self.call(address, str(uuid4()), 0), 503)
        self.assertNotIn("generate", self.worker.calls)

    async def test_wrong_valid_period_recorded_and_further_generation_denied(self):
        self.wrong_year = True
        async with self.service.loopback(self.server) as address:
            key = str(uuid4())
            self.assertEqual(await self.call(address, key), 200)
            self.assertEqual(await self.call(address, key, 0), 200)
            self.assertEqual(await self.call(address, str(uuid4())), 503)
        self.assertEqual(self.service.validated, [False])
        self.assertEqual(self.worker.calls.count("generate"), 1)

    async def test_wrong_count_is_held_even_with_a_legal_period(self):
        self.wrong_count = True
        async with self.service.loopback(self.server) as address:
            key = str(uuid4())
            self.assertEqual(await self.call(address, key), 200)
            self.assertEqual(await self.call(address, key, 0), 503)
        self.assertEqual(self.service.validated, [])
        self.assertEqual(self.service.token_mismatches, 1)
        self.assertFalse(self.service.gate.uncertain)
        self.assertEqual(self.worker.calls.count("generate"), 1)

    def test_no_partial_or_changed_receipts(self):
        self.receipt(str(uuid4()))
        raw = self.frame()
        for bad in (raw[:-1], raw + b"\n", raw.replace(b'":1,', b'":true,', 1),
                    raw.replace(b'"position"', b'"other"'), raw.replace(b'{"result"', b'{ "result"'),
                    raw.replace(str(self.run).encode(), self.run.hex.encode()), b"x" * 4097 + b"\n"):
            with self.assertRaises((ValueError, fixture.Rejected)):
                record.read(bad)
        self.assertIsInstance(record.read(raw)[1][0].runtime_id, UUID)

    def browser(self):
        packet = proposal.request(development_cases.exclusion())
        self.packets = [packet]
        raw = fixture.encode(packet) + b"\n"
        self.enterContext(patch.dict(trial.qualification_case.HASHES, adapter=sha256(raw).hexdigest()))
        self.enterContext(patch.object(trial.qualification_case, "read", return_value=packet))
        self.worker.backend.exchange = self.worker.exchange
        self.service = trial.Comparison(self.window, self.worker.backend, metrics.ResourcePeaks(), raw, trial="K32")
        return raw

    def sample(self, peaks):
        # Deterministic CPU counters. Absolute sample times come from this test process.
        tick = 1 if peaks.previous is None else peaks.previous[0] + 1
        peaks.add((tick, 2, 20_000 * tick, 10_000 * tick, 32 * 2**30, 16 * 2**30),
                  (20000, 4000, 67), monotonic_ns())

    async def load_run(self, count, state, *, dangling=False, short=False):
        self.browser()
        channel = Channel()
        settings = replace(self.window.settings, expires_at=datetime.now(UTC) + timedelta(seconds=600))
        original = self.worker.backend.exchange

        async def observed(packet):
            if packet["op"] == "generate":
                self.sample(self.service.peaks)
                if not short:
                    self.sample(self.service.peaks)
            return await original(packet)

        self.worker.backend.exchange = observed
        async with self.supervised(channel, settings), asyncio.timeout(20):
            task = asyncio.create_task(trial.run(channel, trial="K36"))
            message = await channel.outgoing.get()
            self.assertTrue(message["ready"])
            self.assertLessEqual(self.service.window.end - monotonic(), 450)
            self.assertGreater(self.service.window.end - monotonic(), 420)
            self.sample(self.service.peaks)
            for i in range(count + int(dangling)):
                key = str(uuid4())
                self.assertEqual(await self.call(channel.address, key), 200)
                self.receipt(key)
                if i == count:
                    break
                self.assertEqual(await self.call(channel.address, key, 0), 200)
                self.receipt(key, status="answered")
            response = self.frame(state)
            channel.incoming.put_nowait(response)
            close = await channel.outgoing.get()
            if "held" not in close:
                self.assertEqual(close["receipts_sha256"], sha256(fixture.encode(self.rows)).hexdigest())
                channel.incoming.put_nowait(True)
            result = await task
        self.assertEqual(self.worker.calls.count("generate"), count)
        self.assertTrue(result["retired"] and self.worker.backend.retired)
        self.assertIsNone(self.service.peaks.window)
        self.assertNotIn(key, str(result))
        return result, close, response

    async def test_four_serial_groups_require_all_pairs_and_fresh_counters(self):
        result, close, raw = await self.load_run(36, "compared_pending")
        self.assertEqual(tuple(close[k] for k in record.CLOSE), (True, 36, 72, 36, 0, 0, 0, True, True))
        self.assertTrue(result["closed"] and not result["held"])
        self.assertEqual((result["validated"], result["matches"], result["measured"]), (36, 36, 36))
        self.assertEqual([r["users"] for r in result["waves"]], [1, 5, 10, 20])
        for row in result["waves"]:
            self.assertTrue(row["complete"] and row["covered"])
            self.assertEqual((row["peak_running"], row["peak_waiting"]), (1, 0))
            self.assertGreater(row["full_cpu_intervals"], 0)
        self.assertTrue(record.BOUND < len(raw) <= record.SERIES_BOUND + 1)
        with self.assertRaisesRegex(ValueError, "result_bound"):
            record.read(raw)
        with self.assertRaisesRegex(ValueError, "result_bound"):
            record.read(raw + b" " * 16384, positions=36)
        with self.assertRaisesRegex(ValueError, "comparison_scope"):
            record.review.compare(self.service, [], self.run, positions=10)
        changed = list(self.rows)
        changed[-1] = changed[-1] | dict(key=changed[-3]["key"])
        wrong = fixture.encode(dict(result="compared_pending", receipts=changed)) + b"\n"
        bad, ack = record.compare(self.service, self.service.run, wrong)
        self.assertIsNone(ack)
        self.assertFalse(bad["transport_complete"])

    async def test_controlled_stop_reconciles_prefix_without_conferring_success(self):
        result, close, _ = await self.load_run(6, "held_reconcile")
        self.assertEqual(tuple(close[k] for k in record.CLOSE), (False, 6, 12, 6, 0, 30, 0, True, True))
        self.assertTrue(result["closed"] and result["held"])
        self.assertEqual(len(result["waves"]), 2)
        claim = self.frame("compared_pending")
        _, ack = record.compare(self.service, self.service.run, claim)
        self.assertIsNone(ack)

    async def test_unpaired_probe_is_held_with_exact_omissions(self):
        result, close, _ = await self.load_run(1, "held_reconcile", dangling=True)
        self.assertEqual(close, {"held": True})
        self.assertTrue(result["held"] and not result["closed"])
        self.assertEqual((result["transport"]["arrivals"], result["transport"]["omitted"]), (3, 35))
        self.assertFalse(result["waves"][-1]["complete"])

    async def test_missing_cpu_delta_prevents_growth(self):
        result, _, _ = await self.load_run(1, "held_reconcile", short=True)
        self.assertTrue(self.service.stopped and result["held"])
        self.assertEqual(result["waves"][0]["full_cpu_intervals"], 0)

    async def test_load_authority_requires_its_own_store_and_reserve(self):
        with (patch.object(trial.pilot_gates, "check") as gate,
              patch.object(trial.private_endpoint, "configured") as cfg):
            trial.settings("K36")
            gate.assert_called_once_with("K36")
            cfg.assert_called_once_with(model=True, trial="K36")
            with self.assertRaisesRegex(ValueError, "comparison_scope"):
                trial.settings("K36-fault")
        self.browser()
        channel = Channel()
        settings = replace(self.window.settings, expires_at=datetime.now(UTC) + timedelta(seconds=490))
        async with self.supervised(channel, settings):
            with self.assertRaisesRegex(ValueError, "insufficient_listener_time"):
                await trial.run(channel, trial="K36")
        self.assertIsNone(channel.address)

    async def test_one_scoped_browser_turn_receipt_and_retirement(self):
        self.browser()
        channel = Channel()
        async with self.supervised(channel, self.window.settings), asyncio.timeout(6):
            task = asyncio.create_task(trial.run(channel, trial="K32"))
            ready = await channel.outgoing.get()
            self.assertEqual(ready, dict(ready=True, run_id=str(self.run),
                                         sampler_sha256=trial.runtime_worker.ANNUAL_MASK))
            key = str(uuid4())
            self.assertEqual(await self.call(channel.address, key), 200)
            self.receipt(key)
            self.assertEqual(await self.call(channel.address, key, 0), 200)
            self.receipt(key, status="answered")
            channel.incoming.put_nowait(self.frame())
            close = await channel.outgoing.get()
            self.assertEqual(tuple(close), ("run_id", "receipts_sha256") + record.CLOSE + ("empty",))
            self.assertEqual(tuple(close[k] for k in record.CLOSE), (True, 1, 2, 1, 0, 0, 0, True, True))
            self.assertTrue(close["empty"])
            self.assertEqual(close["receipts_sha256"], sha256(fixture.encode(self.rows)).hexdigest())
            channel.incoming.put_nowait(True)
            result = await task
        self.assertTrue(result["closed"] and result["retired"] and self.worker.backend.retired)
        self.assertEqual(result["positions"], [True])
        self.assertEqual(result["tokens"][0][0], 400)
        self.assertEqual(self.worker.calls.count("generate"), 1)
        self.assertNotIn(key, str(result))

    async def test_browser_receipt_cannot_shorten_family_or_invent_a_second_turn(self):
        with self.assertRaisesRegex(ValueError, "comparison_scope"):
            record.review.compare(self.service, [], self.run, positions=1)
        raw = self.browser()
        with self.assertRaisesRegex(ValueError, "fixture_identity"):
            trial.Comparison(self.window, self.worker.backend, metrics.ResourcePeaks(), raw + raw, trial="K32")
        with self.assertRaisesRegex(ValueError, "comparison_scope"):
            trial.Comparison(self.window, self.worker.backend, metrics.ResourcePeaks(), raw, trial="K26")
        for pos in range(2):
            key = str(uuid4())
            self.receipt(key)
            self.receipt(key, status="answered")
        with self.assertRaisesRegex(ValueError, "receipt_count"):
            record.read(self.frame(), positions=1)
        self.rows = self.rows[2:]
        with self.assertRaisesRegex(ValueError, "invalid_receipt"):
            record.read(self.frame(), positions=1)
        self.assertNotIn("generate", self.worker.calls)

    async def test_browser_lost_reply_never_generates_again(self):
        self.browser()
        async with self.service.loopback(self.server) as address:
            key = str(uuid4())
            self.assertEqual(await self.call(address, key), 200)
            self.receipt(key)
            self.assertEqual(await self.call(address, key, 0), 200)
            self.receipt(key, status="unknown")
            self.assertEqual(await self.call(address, str(uuid4())), 503)
        seen, close = record.compare(self.service, self.run.hex, self.frame("held_reconcile"))
        self.assertEqual((seen["unresolved"], seen["omitted"], close), (1, 0, None))
        self.assertEqual(self.worker.calls.count("generate"), 1)

    async def test_browser_rejects_substitution_and_invalid_meter(self):
        other = self.packets[0]
        self.browser()
        async with self.service.loopback(self.server) as address:
            key = str(uuid4())
            self.assertEqual(await self.call(address, key), 200)
            reply = await loopback_client.exchange(address, self.client, self.token, other, key=key)
            self.assertEqual(reply.status, 422)
        self.assertNotIn("generate", self.worker.calls)
        self.browser()
        self.worker.bad_count = True
        async with self.service.loopback(self.server) as address:
            key = str(uuid4())
            self.assertEqual(await self.call(address, key), 200)
            self.assertEqual(await self.call(address, key, 0), 503)
        self.assertEqual(self.service.token_mismatches, 1)
        self.assertFalse(self.service.validated)

    async def dynamic(self):
        from deploy.windows import dynamic_plan, dynamic_probe, worker_pipe
        from tests.windows.test_dynamic_plan import accept
        from tests.windows.test_resident import readiness

        self.packets = [dynamic_probe.request(question="different " + uuid4().hex[:12],
                                            summary="x " * i, state=dynamic_probe.vector() if i else None)
                        for i in range(dynamic_plan.LIMIT)]

        async def exchange(packet):
            if packet["op"] == "dynamic":
                return dict(readiness(), mask=dynamic_plan.MASK)
            if packet["op"] == "health":
                return await self.worker.exchange(packet)
            self.assertEqual(packet["op"], "plan")
            self.worker.calls.append("plan")
            wire = accept(packet)
            wire["stats"]["input_tokens"] += self.worker.calls.count("plan")
            wire["completion"] = dynamic_plan.completion(packet["id"], dynamic_probe.vector(), wire["stats"])
            if self.wrong_count:
                wire["stats"]["output_tokens"] += 1
            return wire

        self.worker = Simulated()
        self.worker.backend = worker_pipe.Interactive(self.worker.process)
        self.worker.backend.exchange = exchange
        await self.worker.backend.start()
        self.worker.backend.run_id = self.run.hex
        settings = replace(self.window.settings, expires_at=datetime.now(UTC) + timedelta(seconds=640))
        self.window = live_endpoint.Window(settings, self.folder, self.window.expected, monotonic() + 450)
        self.service = trial.Comparison(self.window, self.worker.backend, metrics.ResourcePeaks(), None,
                                        trial="DYNAMIC")

    async def dynamic_pairs(self, count, *, shorten=False, role="DYNAMIC"):
        from deploy.windows import dynamic_plan
        await self.dynamic()
        channel = Channel()
        async with self.supervised(channel, self.window.settings), asyncio.timeout(12):
            task = asyncio.create_task(trial.run(channel, trial=role))
            frame = await channel.outgoing.get()
            self.assertEqual(frame["sampler_sha256"], dynamic_plan.MASK)
            for i in range(count):
                key = str(uuid4())
                self.assertEqual(await self.call(channel.address, key), 200)
                self.receipt(key)
                response = await loopback_client.exchange(channel.address, self.client, self.token,
                                                          self.packets[i], key=key)
                self.assertTrue(response.status == 200 and response.echoed)
                dynamic_plan.verify(self.packets[i], fixture.decode(response.body), self.worker.backend.stats[i])
                self.receipt(key, status="answered")
            if shorten:
                del self.rows[-2:]
            channel.incoming.put_nowait(self.frame())
            close = await channel.outgoing.get()
            if "held" not in close:
                channel.incoming.put_nowait(True)
            doc = await task
        self.assertTrue(doc["retired"] and self.worker.backend.retired)
        self.assertEqual(self.worker.calls.count("plan"), count)
        self.assertEqual(self.worker.calls.count("generate"), 0)
        self.assertNotIn(str(self.run), str(doc))
        self.assertNotIn("different", str(doc))
        return doc, close

    async def test_new_proof_reuses_the_protocol_and_excludes_prior_authority(self):
        doc, close = await self.dynamic_pairs(2, role="REVIEW")
        self.assertTrue(doc["closed"] and not doc["held"])
        self.assertEqual(close["transport_prefix"], 2)
        self.assertEqual(doc["tokens"], [[401, 65], [402, 65]])
        self.assertEqual(self.service.trial, "REVIEW")
        self.assertEqual(len(list(self.folder.glob("danswer-*.json"))), 2)
        self.assertTrue(self.service.dynamic)

    def local_counts(self, doc):
        values = {k: doc[k] for k in ("closed", "held", "measured", "validated", "matches", "health",
                                      "active", "queued", "unavailable", "invalid_inputs",
                                      "invalid_outputs", "token_mismatches")}
        values.update(doc["transport"] or {})
        for pos, (usage, timing, match) in enumerate(zip(doc["tokens"], doc["engine_us"], doc["positions"],
                                                       strict=True), start=1):
            values[f"input_{pos}"], values[f"output_{pos}"] = usage
            values[f"first_{pos}_us"], values[f"elapsed_{pos}_us"] = timing
            values[f"match_{pos}"] = match
        return values

    def journal_entries(self):
        return [(*p.stem.split("-"), p.read_bytes()) for p in self.folder.glob("d*-*.json")]

    async def test_dynamic_journal_reconciles_protected_evidence_without_caller_data(self):
        from deploy.windows import interactive_audit

        doc, _ = await self.dynamic_pairs(2, role="REVIEW")
        entries = self.journal_entries()
        counters = self.local_counts(doc)
        check = interactive_audit.inspect
        report = check(self.run.hex, entries, counters)
        self.assertTrue(report["locally_matched"])
        for value in (str(self.run), self.token, self.rows[0]["key"], self.rows[2]["key"]):
            self.assertNotIn(value, str(report))
        for patch in ({"closed": False}, {"output_1": 101}, {"input_3": 1}, {"dispatches": True},
                      {"elapsed_1_us": 1}, {"active": 1}):
            with self.subTest(patch=patch):
                self.assertFalse(check(self.run.hex, entries, counters | patch)["locally_matched"])
        self.assertFalse(check(self.run.hex, entries[:-1], counters)["locally_matched"])
        self.assertFalse(check(self.run.hex, entries, {})["locally_matched"])

        plan = next(v for v in entries if v[0] == "dplan")
        other = [e for e in entries if e != plan]
        for change in ({"data": 1}, {"edit": "unrecognized"}, {"position": True}, {"dimensions": -1},
                       {"runtime": str(uuid4())}, {"changed_measure": 1}):
            with self.subTest(change=next(iter(change))), self.assertRaises(ValueError):
                check(self.run.hex, other + [(*plan[:2], fixture.encode(fixture.decode(plan[2]) | change))], counters)
        with self.assertRaisesRegex(ValueError, "journal_duplicate"):
            check(self.run.hex, entries + [plan], counters)
        with self.assertRaisesRegex(ValueError, "journal_correlation"):
            check(self.run.hex, other + [("dplan", uuid4().hex, plan[2])], counters)

    async def test_personal_mode_has_a_distinct_typed_session_and_closes_early(self):
        doc, close = await self.dynamic_pairs(1, role="PERSONAL")
        self.assertTrue(doc["closed"] and not doc["held"])
        self.assertEqual(close["transport_prefix"], 1)
        self.assertEqual(doc["tokens"], [[401, 65]])
        self.assertEqual(self.service.trial, "PERSONAL")

    async def test_dynamic_new_text_and_early_deliberate_completion(self):
        doc, close = await self.dynamic_pairs(3)
        self.assertTrue(doc["closed"] and not doc["held"])
        self.assertEqual(tuple(close[k] for k in record.CLOSE), (True, 3, 6, 3, 0, 0, 0, True, True))
        self.assertEqual(doc["tokens"], [[401, 65], [402, 65], [403, 65]])

    async def test_dynamic_capacity_and_variable_measurements(self):
        doc, close = await self.dynamic_pairs(10)
        self.assertTrue(doc["closed"] and not doc["held"])
        self.assertEqual(close["receipts_sha256"], sha256(fixture.encode(self.rows)).hexdigest())
        self.assertFalse(self.service.human.available())
        self.assertEqual(doc["dispatches"], 10)
        self.assertEqual(len(self.service.keys), len(set(self.service.keys)))

    async def test_dynamic_unmatched_close_never_releases_receipt(self):
        doc, close = await self.dynamic_pairs(2, shorten=True)
        self.assertTrue(doc["held"] and not doc["closed"])
        self.assertEqual(close, {"held": True})

    async def test_dynamic_held_after_two_pairs_persists_without_a_positive_close(self):
        await self.dynamic()
        exchange = self.worker.backend.exchange

        async def reject_third(packet):
            reply = await exchange(packet)
            if packet["op"] == "plan" and self.worker.calls.count("plan") == 3:
                reply.pop("completion")
                reply["status"] = "invalid_output"
            return reply

        self.worker.backend.exchange = reject_third
        channel = Channel()
        async with self.supervised(channel, self.window.settings), asyncio.timeout(12):
            task = asyncio.create_task(trial.run(channel, trial="DYNAMIC"))
            self.assertTrue((await channel.outgoing.get())["ready"])
            for i in range(3):
                key = str(uuid4())
                self.assertEqual(await self.call(channel.address, key), 200)
                self.receipt(key)
                self.assertEqual(await self.call(channel.address, key, i), 503 if i == 2 else 200)
                self.receipt(key, status="unknown" if i == 2 else "answered")
            channel.incoming.put_nowait(self.frame("held_reconcile"))
            self.assertEqual(await channel.outgoing.get(), {"held": True})
            doc = await task
        self.assertTrue(doc["held"] and doc["retired"] and not doc["closed"])
        self.assertEqual(self.worker.calls.count("plan"), 3)
        private = list(self.folder.glob("d*-*.json"))
        self.assertEqual(len(private), 3 + 3 + 3 + 2 + 1)
        for item in private:
            raw = item.read_bytes()
            self.assertNotIn(b"different", raw)
            self.assertNotIn(self.token.encode(), raw)
            self.assertNotIn(b'"c3"', raw)
            self.assertNotIn(b'"m1"', raw)
        def row(prefix, turn):
            return fixture.decode((self.folder / (prefix + "-" + UUID(turn).hex + ".json")).read_bytes())

        second = row("dplan", self.rows[2]["key"])
        self.assertTrue(second["prior"] and second["named_filter"])
        self.assertFalse(second["changed_measure"] or second["follow_up"])
        third = row("danswer", key)
        self.assertTrue(third["handler_dispatched"] and third["reserved"] and third["worker_called"])
        self.assertTrue(third["measured"] and not third["valid"])
        self.assertEqual(third["refusal"], "invalid_output")
        self.assertEqual(third["input_tokens"], 403)
        summary = row("dsummary", str(self.run))
        self.assertTrue(summary["held"] and summary["local_idle"])
        self.assertEqual(summary["terminal"], 6)
        self.assertEqual(summary["comparison"]["unresolved"], 1)
        self.assertFalse(summary["comparison"]["transport_complete"])

        from deploy.windows import interactive_audit
        report = interactive_audit.inspect(self.run.hex, self.journal_entries(), {})
        self.assertFalse(report["locally_matched"])
        self.assertEqual(report["preclose"]["comparison"]["unresolved"], 1)
        self.assertEqual(report["rows"][3]["danswer"]["refusal"], "invalid_output")

    async def test_dynamic_post_dispatch_storage_fault_is_uncertain(self):
        from deploy.windows.admission import Uncertain
        await self.dynamic()
        with self.assertRaises(Uncertain):
            async with self.service.loopback(self.server) as address:
                key = uuid4()
                self.assertEqual(await self.call(address, str(key)), 200)
                blocked = self.folder / ("dplan-" + key.hex + ".json")
                blocked.write_bytes(b"retained")
                self.assertEqual(await self.call(address, str(key), 0), 503)
                self.assertEqual(blocked.read_bytes(), b"retained")
                self.assertEqual(self.worker.calls.count("plan"), 1)
                self.assertTrue(self.service.journal.held and self.service.gate.uncertain)
        self.assertEqual(self.service.human.accepted, 0)

    async def test_dynamic_blocked_journal_is_never_overwritten_or_dispatched(self):
        await self.dynamic()
        key = uuid4()
        async with self.service.loopback(self.server) as address:
            self.assertEqual(await self.call(address, str(key)), 200)
            existing = self.folder / ("dreserve-" + key.hex + ".json")
            existing.write_bytes(b"reserved")
            self.assertEqual(await self.call(address, str(key), 0), 503)
            self.assertEqual(existing.read_bytes(), b"reserved")
            self.assertTrue(self.service.journal.held and self.service.stopped)
            self.assertFalse(self.service.gate.uncertain)
            self.assertFalse(self.service.generated)
            self.assertNotIn("plan", self.worker.calls)
            self.assertEqual(await self.call(address, str(uuid4())), 503)

    async def test_dynamic_annual_backend_and_frozen_controls_rejected(self):
        with self.assertRaisesRegex(ValueError, "fresh_worker"):
            trial.Comparison(self.window, self.worker.backend, metrics.ResourcePeaks(), None, trial="DYNAMIC")
        await self.dynamic()
        with self.assertRaisesRegex(ValueError, "no_frozen_inputs"):
            trial.Comparison(self.window, self.worker.backend, metrics.ResourcePeaks(), self.raw, trial="DYNAMIC")
        with self.assertRaisesRegex(ValueError, "fresh_worker"):
            trial.Comparison(self.window, self.worker.backend, metrics.ResourcePeaks(), self.raw, trial="K25")
        with self.assertRaises(fixture.Rejected):
            self.service.human.bind(cases.packets(self.raw)[0], 0)
        self.service.human.cutoff = monotonic() - 1
        async with self.service.loopback(self.server) as address:
            self.assertEqual(await self.call(address, str(uuid4())), 503)
        self.assertFalse(self.worker.calls)

    def test_dynamic_boundary_allows_only_settling_an_existing_request(self):
        from deploy.windows import dynamic_probe
        with patch.object(trial, "monotonic", return_value=10):
            session = trial.InteractiveSession(460)
            with self.assertRaises(fixture.Rejected):
                session.confirm(0, dynamic_probe.vector())
            session.bind(dynamic_probe.request(), 0)
            with self.assertRaises(fixture.Rejected):
                session.bind(dynamic_probe.request(), 0)
        with patch.object(trial, "monotonic", return_value=371):
            self.assertFalse(session.available())
            session.confirm(0, dynamic_probe.vector())
            with self.assertRaises(fixture.Rejected):
                session.bind(dynamic_probe.request(), 1)
        with patch.object(trial, "monotonic", return_value=10):
            other = trial.InteractiveSession(460)
            other.bind(dynamic_probe.request(), 0)
        with patch.object(trial, "monotonic", return_value=385):
            with self.assertRaises(fixture.Rejected):
                other.confirm(0, dynamic_probe.vector())
        self.assertEqual(session.accepted, 1)

    async def test_dynamic_drift_aborts_and_never_dispatches_again(self):
        from deploy.windows.admission import Uncertain

        await self.dynamic()
        self.wrong_count = True
        with self.assertRaisesRegex(Uncertain, "unconfirmed_shutdown"):
            async with self.service.loopback(self.server) as address:
                key = str(uuid4())
                self.assertEqual(await self.call(address, key), 200)
                self.assertEqual(await self.call(address, key, 0), 503)
                self.assertEqual(await self.call(address, str(uuid4())), 503)
        self.assertTrue(self.service.gate.uncertain)
        self.assertEqual(self.worker.calls.count("plan"), 1)
        self.assertTrue(self.worker.backend.retired)
        self.assertEqual(self.service.human.accepted, 0)

    async def test_dynamic_reject_extra_disclosure_before_generation(self):
        await self.dynamic()
        self.packets[0]["messages"][0]["content"] = '{"rows":[0]}'
        async with self.service.loopback(self.server) as address:
            key = str(uuid4())
            self.assertEqual(await self.call(address, key), 200)
            self.assertEqual(await self.call(address, key, 0), 422)
            self.assertEqual(await self.call(address, key, 0), 503)
        self.assertFalse(self.worker.calls)

    def interactive(self):
        from deploy.windows import human_meter as meter
        from tests.windows.test_period_cases import control

        # Independent placeholder projections with test-only pins. None are application input.
        packet = control()
        seed = trial.qualification_case
        self.enterContext(patch.dict(seed.HASHES, adapter=sha256(fixture.encode(packet) + b"\n").hexdigest()))
        self.enterContext(patch.object(seed, "read", return_value=packet))
        examples = tuple(period_cases.examples(packet))
        self.enterContext(patch.object(period_cases, "FROZEN", period_cases.digest(examples)))
        wires = [p for _, p in meter.positions(packet)]
        raw = b"".join(fixture.encode(p) + b"\n" for p in wires)
        self.enterContext(patch.object(meter, "WIRES", sha256(raw).hexdigest()))
        self.enterContext(patch.object(meter, "WIRE_BYTES", len(raw)))
        selected = (0, 19, 28, 33, 44, 57)
        self.packets = [wires[i] for i in selected]
        rows = meter.readings()["rows"]
        measured = {sha256(fixture.encode(p)).digest(): r[-1] for p, r in zip(wires, rows, strict=True)}

        async def observed(packet):
            if packet["op"] != "generate":
                return await self.worker.exchange(packet)
            payload = packet["payload"]
            state = proposal.servable(payload)["state"]
            year = state["year"] if self.wrong_year else 4049 - state["year"]
            self.worker.changes.update(period=period_cases.calendar(year))
            reply = await self.worker.exchange(packet)
            count = measured[sha256(fixture.encode(payload)).digest()]
            reply["stats"]["input_tokens"] = count + int(self.wrong_count)
            return reply

        self.worker.backend.exchange = observed
        settings = replace(self.window.settings, expires_at=datetime.now(UTC) + timedelta(seconds=640))
        self.window = live_endpoint.Window(settings, self.folder, self.window.expected, monotonic() + 450)
        self.service = trial.Comparison(self.window, self.worker.backend, metrics.ResourcePeaks(), None, trial="HUMAN")
        return wires

    async def human_pairs(self, number, *, omit=False):
        self.interactive()
        channel = Channel()
        async with self.supervised(channel, self.window.settings), asyncio.timeout(10):
            task = asyncio.create_task(trial.run(channel, trial="HUMAN"))
            frame = await channel.outgoing.get()
            self.assertTrue(frame["ready"])
            for i in range(number):
                key = str(uuid4())
                self.assertEqual(await self.call(channel.address, key), 200)
                self.receipt(key)
                self.assertEqual(await self.call(channel.address, key, i), 200)
                self.receipt(key, status="answered")
            if omit:
                del self.rows[-2:]
            channel.incoming.put_nowait(self.frame())
            close = await channel.outgoing.get()
            if "held" not in close:
                channel.incoming.put_nowait(True)
            doc = await task
        self.assertTrue(doc["retired"])
        self.assertEqual(self.worker.calls.count("generate"), number)
        self.assertNotIn(str(self.run), str(doc))
        self.assertNotIn("request", str(doc))
        return doc, close

    async def test_human_early_deliberate_finish_and_full_scope(self):
        doc, frame = await self.human_pairs(2)
        self.assertTrue(doc["closed"] and not doc["held"])
        self.assertEqual(tuple(frame[k] for k in record.CLOSE), (True, 2, 4, 2, 0, 0, 0, True, True))
        self.assertEqual(frame["receipts_sha256"], sha256(fixture.encode(self.rows)).hexdigest())

    async def test_human_six_alternating_proposals_consume_all_capacity(self):
        doc, frame = await self.human_pairs(6)
        self.assertTrue(doc["closed"] and not doc["held"])
        self.assertEqual(tuple(frame[k] for k in record.CLOSE), (True, 6, 12, 6, 0, 0, 0, True, True))
        self.assertEqual([pair[0] for pair in doc["tokens"]], [400, 417, 424, 421, 420, 422])
        self.assertFalse(self.service.human.available())

    async def test_human_cannot_shorten_a_completed_series_or_claim_zero(self):
        doc, close = await self.human_pairs(2, omit=True)
        self.assertEqual(close, {"held": True})
        self.assertEqual(doc["dispatches"], 2)
        self.assertTrue(doc["held"] and not doc["closed"])

    async def test_human_empty_session_is_never_a_live_result(self):
        doc, close = await self.human_pairs(0)
        self.assertTrue(doc["held"] and not doc["closed"])
        self.assertEqual(close, {"held": True})
        self.assertEqual(doc["dispatches"], 0)

    async def test_human_year_error_or_measured_drift_withholds_the_answer(self):
        for condition in ("wrong_count", "wrong_year"):
            self.wrong_count = condition == "wrong_count"
            self.wrong_year = condition == "wrong_year"
            # Each failure is checked on its own worker with a fresh stats buffer.
            if self.wrong_year:
                self.worker = Simulated()
                await self.worker.backend.start()
                self.worker.backend.run_id = self.run.hex
            self.interactive()
            async with self.service.loopback(self.server) as address:
                key = str(uuid4())
                self.assertEqual(await self.call(address, key), 200)
                self.assertEqual(await self.call(address, key, 0), 503)
                self.assertEqual(await self.call(address, str(uuid4())), 503)
            self.assertEqual(self.worker.calls.count("generate"), 1)
            self.assertEqual(self.service.human.accepted, 0)
            self.assertEqual(self.service.token_mismatches, int(self.wrong_count))

    async def test_human_rejects_pasted_text_old_projection_and_unguarded_inputs(self):
        wires = self.interactive()
        session = self.service.human
        self.assertEqual(sum(session.bind(p, 0) > 0 for p in wires[:10]), 10)
        base = proposal.servable(wires[0])
        changes = (dict(request=base["request"] + " more"), dict(summary=""),
                   dict(state=dict(base["state"], excluded=[])), dict(editable=["products"]))
        for p in [*wires[10:], *(proposal.request(base | v) for v in changes), dict(wires[0], max_tokens=1)]:
            with self.assertRaises(fixture.Rejected):
                session.bind(p, 0)
        async with self.service.loopback(self.server) as address:
            key = str(uuid4())
            self.assertEqual(await self.call(address, key), 200)
            self.assertEqual(await self.call(address, key, 1), 422)
            self.assertEqual(await self.call(address, key, 0), 503)
        self.assertNotIn("generate", self.worker.calls)

    async def test_human_expiry_and_repeat_key_stop_before_dispatch(self):
        self.interactive()
        async with self.service.loopback(self.server) as address:
            key = str(uuid4())
            self.assertEqual(await self.call(address, key), 200)
            with patch.object(trial.human_profile, "monotonic", return_value=self.service.human.cutoff):
                self.assertEqual(await self.call(address, key, 0), 503)
        self.assertNotIn("generate", self.worker.calls)
        self.interactive()
        async with self.service.loopback(self.server) as address:
            key = str(uuid4())
            self.assertEqual(await self.call(address, key), 200)
            self.assertEqual(await self.call(address, key, 0), 200)
            self.assertEqual(await self.call(address, key), 503)
        self.assertEqual(self.worker.calls.count("generate"), 1)

    def test_human_gate_and_identity_are_distinct(self):
        with (patch.object(trial.pilot_gates, "human") as gate, patch.object(private_endpoint, "configured") as cfg):
            trial.settings("HUMAN")
            gate.assert_called_once_with()
            cfg.assert_called_once_with(model=True, trial="HUMAN")
            for other in ("human", "HUMAN-fault", "interactive"):
                with self.assertRaisesRegex(ValueError, "comparison_scope"):
                    trial.settings(other)
            cfg.assert_called_once()

    def test_browser_requires_its_own_gate_and_identity(self):
        with patch.object(trial.pilot_gates, "check") as gate, patch.object(private_endpoint, "configured") as cfg:
            trial.settings("K32")
            gate.assert_called_once_with("K32")
            cfg.assert_called_once_with(model=True, trial="K32")
            with self.assertRaisesRegex(ValueError, "comparison_scope"):
                trial.settings("K24")
            gate.assert_called_once()
