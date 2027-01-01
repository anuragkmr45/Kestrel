from contextlib import asynccontextmanager
from dataclasses import replace
from time import monotonic_ns
from unittest.mock import patch
import unittest
from uuid import uuid4

from deploy.windows import benchmark as bench, development_cases, fixture, metrics, proposal, r08_probe, trace
from tests.windows.test_model_service import Simulated


@asynccontextmanager
async def counters(**kwargs):
    yield metrics.ResourcePeaks()


class ResourceMeasurements(unittest.TestCase):
    def test_receipts_reject_wrong_stage_or_outcome_duplicate_substitute_and_lost_spans(self):
        keys = [str(uuid4()) for _ in range(300)]
        results = [("ok", 1)] * len(keys)

        def compare(ids, size=300, stage="execute", last="ok"):
            collector = trace.Collector(size)
            for k in ids:
                collector.emit(trace.Span(k, stage, last if k == keys[-1] else "ok", 1))
            return bench.receipts(keys, results, collector)

        self.assertEqual(compare(keys[::-1]),
                         dict(matched=300, missing=0, unexpected=0, duplicates=0, dropped=0))
        self.assertEqual(compare(keys, size=256)["dropped"], 44)
        self.assertEqual(compare(keys, stage="health")["matched"], 0)
        self.assertEqual(compare(keys, last="unavailable")["matched"], 299)
        self.assertEqual(compare(keys[:-1] + [keys[0]]),
                         dict(matched=298, missing=1, unexpected=0, duplicates=1, dropped=0))
        self.assertEqual(compare(keys[:-1] + [str(uuid4())]),
                         dict(matched=299, missing=1, unexpected=1, duplicates=0, dropped=0))
        with self.assertRaisesRegex(ValueError, "repeated_attempt"):
            bench.receipts([keys[0], keys[0]], results[:2], trace.Collector())

    def test_upper_tail_support_and_failure_proportions(self):
        self.assertEqual(metrics.quantiles([]), {"n": 0})
        self.assertNotIn("p50", metrics.quantiles([1]))
        self.assertNotIn("p95", metrics.quantiles(range(19)))
        self.assertNotIn("p99", metrics.quantiles(range(99)))
        row = metrics.quantiles(range(1, 101))
        self.assertEqual([row["p50"], row["p95"], row["p99"]], [50, 95, 99])
        for sample in ([1] * 4097, [float("nan")], [-1], [True]):
            with self.assertRaises(ValueError):
                metrics.quantiles(sample)
        counts = bench.record([("ok", 10), ("capacity", 1), ("timeout", 30), ("invalid", 8)],
                              [(2, 5)], 10**9, 3)
        self.assertEqual(counts["failure_pct"], 75)
        self.assertEqual(counts["timeout_pct"], 25)
        self.assertEqual(counts["structured_success_pct"], 25)
        self.assertEqual(counts["end_to_end_ms"]["n"], 1)
        self.assertEqual(counts["failed_ms"]["n"], 3)
        with self.assertRaises(ValueError):
            bench.record([("bad-label", 0)], [], 1, 0)
        for elapsed, dispatched in ((True, 1), (1, True), (float("inf"), 1), (1, 1.0)):
            with self.assertRaises(ValueError):
                bench.record([("ok", 1)], [(0, 1)], elapsed, dispatched)

    def test_health_type_and_route_must_match_measured_backend(self):
        actual = dict(bench.model_service.HEALTH)
        cpu = bench.gateway.Synthetic().health()
        for live, expected, wrong in ((True, actual, cpu), (False, cpu, actual)):
            valid = bench.client.Reply(200, fixture.encode(expected), True, 1)
            self.assertTrue(bench.ready_for_stage(valid, live))
            for body in (wrong, [], {}, expected | {"extra": 1},
                         expected | {"synthetic": int(expected["synthetic"])}):
                self.assertFalse(bench.ready_for_stage(replace(valid, body=fixture.encode(body)), live))
            for delta in (dict(echoed=1), dict(echoed=False), dict(status=503)):
                self.assertFalse(bench.ready_for_stage(replace(valid, **delta), live))

    def test_engine_rates_are_measured_intervals_only(self):
        stats = {"valid": True, "input_tokens": 400, "output_tokens": 65, "first_ns": 150000000,
                 "total_ns": 510000000, "engine_queue_ns": None, "prefill_ns": 100000000,
                 "decode_ns": 320000000}
        rows = metrics.engine([stats, dict(stats, valid=False, decode_ns=None, prefill_ns=None)])
        self.assertEqual(rows["observed"], 2)
        self.assertEqual(rows["validated"], 1)
        self.assertEqual(rows["first_ms"]["p50"], 150)
        self.assertEqual(rows["engine_queue_ms"], {"n": 0})
        self.assertEqual(rows["prefill_tokens_per_second"]["max"], 4000)
        self.assertEqual(rows["decode_tokens_per_second"]["max"], 200)
        with self.assertRaises(RuntimeError):
            metrics.engine([dict(stats, content="unsafe")])

    def test_peaks_and_hold_on_pressure(self):
        monitor = metrics.ResourcePeaks()
        total = 16 * 1024 * metrics.MIB
        monitor.add((0, 16, 100, 30, total, total // 2), (20475, 20000, 10), 100)
        self.assertIsNone(monitor.public()["peak_cpu_pct"])
        monitor.add((1, 16, 200, 110, total, total // 8), (20475, 2047, 90), 250000100)
        result = monitor.public()
        self.assertEqual((result["peak_cpu_pct"], result["max_sample_gap_ms"]), (20.0, 250))
        self.assertEqual((result["peak_gpu_pct"], result["peak_vram_mib"]), (90, 18428))
        self.assertEqual(result["peak_ram_mib"], 14 * 1024)
        self.assertTrue(result["pressure"])
        with self.assertRaises(ValueError):
            monitor.add((2, 16, 220, 140, total, total), (20475, 20000, 10), 500000100)


class LoadChecks(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.contexts = r08_probe.credentials()

    async def test_authenticated_fixture_and_aggregate_only(self):
        with patch.object(metrics, "monitor", counters):
            data = await bench.stage(5, 5, self.contexts)
        self.assertTrue(data["passed"])
        self.assertEqual((data["dispatches"], data["requests"], data["generation_limit"]), (5, 5, 1))
        self.assertTrue(data["gateway_idle"])
        self.assertEqual((data["peak_running"], data["finished"], data["receipts"]["matched"]), (1, 5, 5))
        self.assertNotIn("engine", data)
        self.assertNotIn("p95", data["service_ms"])
        for target in ("token", "model", "credential", "fixture:", "correlation", "prompt", "content"):
            self.assertNotIn(target, str(data))

    async def test_failed_wave_stops_load_without_repeat(self):
        with (patch.object(metrics, "monitor", counters),
              patch.object(bench, "attempt", return_value=("timeout", 100.0)) as attempt):
            data = await bench.stage(5, 20, self.contexts)
        self.assertFalse(data["passed"])
        self.assertEqual(data["timeout_pct"], 100)
        self.assertEqual((data["requests"], attempt.await_count, data["dispatches"]), (5, 5, 0))
        self.assertEqual((data["peak_running"], data["finished"], data["receipts"]["missing"]), (0, 0, 5))
        self.assertEqual(data["attempts"]["omitted"], 15)
        self.assertEqual(data["attempts"]["client_ms"]["n"], 5)
        self.assertEqual(data["attempts"]["service_ms"], {"n": 0})
        self.assertFalse(data["attempts"]["covered"])

    async def test_success_longer_than_its_wave_retains_receipts_and_stops_followups(self):
        original = bench.attempt

        async def altered(*args, **options):
            name, _ = await original(*args, **options)
            return name, 150_000.

        with patch.object(metrics, "monitor", counters), patch.object(bench, "attempt", altered):
            data = await bench.stage(1, 2, self.contexts)
        self.assertFalse(data["passed"])
        self.assertEqual(data["outcomes"], {"ok": 1})
        self.assertEqual((data["dispatches"], data["receipts"]["matched"]), (1, 1))
        self.assertEqual((data["attempts"]["omitted"], data["attempts"]["outside_wave"]), (1, 1))
        self.assertEqual(data["attempts"]["client_ms"]["max"], 150_000.)
        self.assertTrue(data["gateway_idle"])

    async def test_numeric_readiness_cannot_start_a_stage(self):
        exchange = bench.client.exchange

        async def altered(*args, **options):
            reply = await exchange(*args, **options)
            if options.get("ready"):
                body = dict(fixture.decode(reply.body), synthetic=1)
                return replace(reply, body=fixture.encode(body))
            return reply

        with (patch.object(bench.client, "exchange", altered), patch.object(metrics, "monitor", counters),
              self.assertRaisesRegex(ValueError, "readiness")):
            await bench.stage(1, 1, self.contexts)

    async def test_error_without_trusted_echo_cannot_claim_a_capacity_refusal(self):
        for status in (429, 503, 504):
            reply = bench.client.Reply(status, b"{}", False, 1)
            with patch.object(bench.client, "exchange", return_value=reply):
                outcome, _ = await bench.attempt(None, None, None, fixture.request(), False, str(uuid4()))
            self.assertEqual(outcome, "interrupted")

    async def test_missing_validation_is_not_a_success(self):
        reply = bench.client.Reply(200, b"{}", True, 1)
        with patch.object(bench.client, "exchange", return_value=reply), patch.object(fixture, "verify", return_value=None):
            outcome, _ = await bench.attempt(None, None, None, fixture.request(), False, str(uuid4()))
        self.assertEqual(outcome, "invalid")

    async def test_mixed_wave_accounts_for_failed_dispatch_and_pending_work(self):
        original = bench.gateway.Synthetic.validate

        def withhold(self, payload, result):
            if payload == fixture.request():
                return None
            return original(self, payload, result)

        with patch.object(metrics, "monitor", counters), patch.object(bench.gateway.Synthetic, "validate", withhold):
            data = await bench.stage(5, 20, self.contexts)
        self.assertFalse(data["passed"])
        self.assertEqual(data["outcomes"], {"ok": 3, "unavailable": 2})
        self.assertEqual(data["receipts"]["matched"], 5)
        self.assertEqual((data["end_to_end_ms"]["n"], data["failed_ms"]["n"]), (3, 2))
        self.assertEqual(data["admission"]["failed_service_ms"]["n"], 2)
        all_calls = data["attempts"]
        self.assertTrue(all_calls["covered"])
        self.assertEqual((all_calls["omitted"], all_calls["failed_dispatch"]), (15, 2))
        for key in ("client_ms", "queue_ms", "service_ms", "settlement_ms"):
            self.assertEqual(all_calls[key]["n"], 5)
            self.assertNotIn("p95", all_calls[key])

    async def test_retired_worker_cannot_pass_on_prior_good_counters(self):
        worker = Simulated()
        await worker.backend.start()
        monitor = metrics.ResourcePeaks()
        total = 16 * 1024 * metrics.MIB
        monitor.add((1, 16, 100, 20, total, total // 2), (20475, 15000, 8), monotonic_ns())

        async def observe(packet):
            reply = await worker.exchange(packet)
            if packet["op"] == "generate":
                monitor.add((2, 16, 200, 100, total, total // 2), (20475, 13000, 21), monotonic_ns())
                worker.backend.withdraw()
            return reply

        worker.backend.exchange = observe
        data = await bench.stage(1, 1, self.contexts, backend=worker.backend,
                                 control=proposal.request(development_cases.exclusion()), monitor=monitor)
        self.assertTrue(data["engine_complete"] and data["resources"]["covered"])
        self.assertFalse(data["passed"])
        self.assertFalse(data["worker_healthy"])
        self.assertEqual(data["attempts"]["service_ms"]["n"], 1)

    async def test_revoked_gate_before_next_stage_preserves_completed_measurements(self):
        worker = Simulated()
        await worker.backend.start()
        with (patch.object(bench.pilot_gates, "check", side_effect=[("a", "b"), ValueError("withdrawn")]),
              patch.object(bench, "stage", return_value={"users": 1, "passed": True}) as sample,
              patch.object(bench.qualification_case, "read", return_value={}),
              patch.object(bench.r08_probe, "credentials", return_value=self.contexts)):
            data = await bench.stages(20, backend=worker.backend, monitor=metrics.ResourcePeaks())
        self.assertEqual(sample.await_count, 1)
        self.assertEqual(data["stages"], [{"users": 1, "passed": True}])
        self.assertTrue(data["withdrawn"])
        self.assertEqual(data["pending_users"], [5, 10, 20])

    async def test_failure_to_confirm_worker_and_revision_prevents_dispatch(self):
        worker = Simulated()
        await worker.backend.start()
        with (patch.object(bench.pilot_gates, "check", return_value=("a", "b")),
              patch.object(bench, "stage") as sample, patch.object(bench.qualification_case, "read", return_value={}),
              patch.object(bench.r08_probe, "credentials", return_value=self.contexts)):
            with self.assertRaisesRegex(ValueError, "prerequisites"):
                await bench.stages(20, backend=worker.backend, monitor=metrics.ResourcePeaks(), approval=("a", "c"))
            with patch.object(worker.backend, "check", side_effect=TimeoutError):
                report = await bench.stages(20, backend=worker.backend, monitor=metrics.ResourcePeaks())
            sample.assert_not_called()
        self.assertTrue(worker.backend.retired)
        self.assertTrue(report["withdrawn"])
        self.assertEqual(report["pending_users"], [1, 5, 10, 20])
        self.assertEqual(report["stages"], [])

    async def test_sample_size_is_validated_before_loading_the_model(self):
        with patch.object(bench.resident, "resident") as launch, patch.object(bench.pilot_gates, "check") as check:
            for size in (None, True, 0, 100.0, 101, 1020):
                with self.assertRaisesRegex(ValueError, "sample_size"):
                    await bench.live(size)
            launch.assert_not_called()
            check.assert_not_called()

    async def test_successful_transport_needs_complete_engine_and_fresh_host_evidence(self):
        control = proposal.request(development_cases.exclusion())
        total = 16 * 1024 * metrics.MIB
        for mode in ("complete", "stale", "partial", "wrong_size", "missing_decode", "missing_queue", "missing_prefill"):
            worker = Simulated()
            worker.bad_count = mode == "wrong_size"
            await worker.backend.start()
            monitor = metrics.ResourcePeaks()
            monitor.add((1, 16, 100, 20, total, total // 2), (20475, 5000, 90), monotonic_ns())

            async def observe(packet):
                response = await worker.exchange(packet)
                if packet["op"] == "generate":
                    if mode != "stale":
                        monitor.add((2, 16, 200, 100, total, total // 2), (20475, 16000, 20), monotonic_ns())
                    if mode not in ("stale", "partial"):
                        monitor.add((3, 16, 300, 195, total, total // 2), (20475, 17500, 10), monotonic_ns())
                    if mode.startswith("missing_"):
                        name = mode.removeprefix("missing_")
                        response["stats"]["engine_queue_ns" if name == "queue" else name + "_ns"] = None
                return response

            worker.backend.exchange = observe
            with self.subTest(mode=mode):
                result = await bench.stage(1, 1, self.contexts, backend=worker.backend,
                                           control=control, monitor=monitor)
                self.assertEqual(result["outcomes"], {"ok": 1})
                self.assertEqual(result["passed"], mode == "complete")
                self.assertEqual(result["engine_complete"], mode in ("complete", "stale", "partial"))
                self.assertEqual(result["resources"]["covered"], mode != "stale")
                interval = mode not in ("stale", "partial")
                self.assertEqual(result["resources"]["full_cpu_intervals"], int(interval))
                self.assertEqual(result["resources"]["in_window_peak_cpu_pct"], 5 if interval else None)
                if mode != "stale":
                    self.assertEqual(result["resources"]["peak_vram_mib"], 4475)
                self.assertEqual(worker.calls.count("generate"), 1)

    async def test_missing_span_and_repeated_request_keys_cannot_pass(self):
        emit = trace.Collector.emit

        def lose(collector, span):
            if span.stage == "health":
                emit(collector, span)

        with patch.object(metrics, "monitor", counters), patch.object(trace.Collector, "emit", lose):
            data = await bench.stage(1, 1, self.contexts)
        self.assertEqual(data["outcomes"], {"ok": 1})
        self.assertFalse(data["passed"])
        self.assertEqual(data["receipts"]["missing"], 1)
        with (patch.object(bench, "uuid4", return_value=uuid4()), patch.object(bench, "attempt") as send,
              self.assertRaisesRegex(ValueError, "repeated_attempt")):
            await bench.stage(5, 5, self.contexts)
        send.assert_not_called()

    async def test_live_benchmark_blocked_before_worker_start(self):
        with (patch.object(bench.pilot_gates, "check", side_effect=ValueError("dependency")) as gate,
              patch.object(bench.resident, "resident") as launch):
            with self.assertRaisesRegex(ValueError, "dependency"):
                await bench.live(100)
            launch.assert_not_called()
            gate.assert_called_once_with("K36")
        for size in (True, 0, 10, 101, 1020):
            with self.assertRaises(ValueError):
                await bench.stages(size)
        for users, size in ((2, 20), (5, 7), (20, 10)):
            with self.assertRaises(ValueError):
                await bench.stage(users, size, self.contexts)
