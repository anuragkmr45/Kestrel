from contextlib import asynccontextmanager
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

    async def test_successful_transport_needs_complete_engine_and_fresh_host_evidence(self):
        control = proposal.request(development_cases.exclusion())
        total = 16 * 1024 * metrics.MIB
        for mode in ("complete", "stale", "wrong_size", "missing_decode", "missing_queue", "missing_prefill"):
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
                self.assertEqual(result["engine_complete"], mode in ("complete", "stale"))
                self.assertEqual(result["resources"]["covered"], mode != "stale")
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
