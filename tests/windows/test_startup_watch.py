"""Host pressure before/while loading. These cases must not start Docker or a device."""
import asyncio
from contextlib import asynccontextmanager
import unittest
from unittest.mock import AsyncMock, Mock, patch

from deploy.windows import benchmark, metrics, model_service, resident, worker_pipe


def sample(second, *, free=19000):
    t = 16 * 1024 * metrics.MIB
    return (second, 16, second * 100, second * 90, t, t // 2), (20475, free, 10), second * 10**9


class LoadWatch(unittest.IsolatedAsyncioTestCase):
    async def test_weight_by_windows_counter_ticks_only_between_interior_points(self):
        peaks = metrics.ResourcePeaks()
        total = 16 * 1024 * metrics.MIB

        def point(ms, busy):
            ticks = 4 * 10_000 * ms
            return (ms, 4, ticks, ticks - busy, total, total // 2), (20475, 19000, 5), ms * 10**6

        peaks.add(*point(100, 0))
        with patch.object(metrics, "monotonic_ns", return_value=110 * 10**6):
            async with peaks.interval() as current:
                peaks.add(*point(150, 2_000_000), began=109 * 10**6)
                peaks.add(*point(200, 4_000_000), began=180 * 10**6)
                self.assertIsNone(current.stage_report(200 * 10**6)["in_window_cpu_pct"])
                peaks.add(*point(450, 5_200_000), began=425 * 10**6)
                peaks.add(*point(950, 14_200_000), began=925 * 10**6)
                report = current.stage_report(950 * 10**6)
        self.assertTrue(report["covered"])
        self.assertEqual((report["excluded_crossing"], report["full_cpu_intervals"]), (1, 2))
        self.assertEqual(report["in_window_cpu_span_ms"], 750)
        self.assertEqual(report["in_window_peak_cpu_pct"], 45.0)
        self.assertEqual(report["in_window_cpu_pct"], 34.0)
        self.assertEqual(report["peak_cpu_pct"], 100.0)

    async def test_impossible_host_counter_intervals_do_not_qualify(self):
        for stamp, ticks in ((100, 4_100_000), (90, 4_100_000), (350, 4_100_000), (350, 20_000_000)):
            peaks = metrics.ResourcePeaks()
            host, device, _ = sample(1)
            peaks.add((100, 4, 4_000_000, 0, *host[4:]), device, 100_000_000)
            with self.subTest(ms=stamp, ticks=ticks), self.assertRaisesRegex(ValueError, "invalid_sample_delta"):
                peaks.add((stamp, 4, ticks, 0, *host[4:]), device, 350_000_000)
            self.assertEqual(peaks.samples, 1)

    async def test_only_whole_cpu_intervals_discard_activity_before_a_stage(self):
        peaks = metrics.ResourcePeaks()
        peaks.add(*sample(1))
        with patch.object(metrics, "monotonic_ns", return_value=2 * 10**9):
            async with peaks.interval() as current:
                baseline, dev, when = sample(3)
                # Idle counter advanced by zero before the first fresh reading.
                peaks.add((*baseline[:3], 90, *baseline[4:]), dev, when, began=2 * 10**9)
                first = current.stage_report(when)
                self.assertTrue(first["covered"])
                self.assertEqual(first["peak_cpu_pct"], 100.)
                self.assertEqual(first["full_cpu_intervals"], 0)
                self.assertIsNone(first["in_window_peak_cpu_pct"])
                for n, idle in ((4, 190), (5, 265)):
                    host, dev, when = sample(n)
                    peaks.add((*host[:3], idle, *host[4:]), dev, when, began=when-1)
                    report = current.stage_report(when)
                    self.assertEqual(report["full_cpu_intervals"], n-3)
                    self.assertEqual(report["in_window_peak_cpu_pct"], 0. if n == 4 else 25.)
                    self.assertEqual(report["peak_cpu_pct"], 100.)

    async def test_pressure_before_preflight_or_between_verification_and_launch(self):
        for when in ("before", "during"):
            watch = model_service.Watch()
            if when == "before":
                watch.withdraw()
            with (patch.object(resident, "preflight", side_effect=watch.withdraw) as preflight,
                  patch.object(resident.compose, "Project") as docker,
                  patch.object(resident, "mark") as claim):
                with self.assertRaisesRegex(ValueError, "launch_pressure"):
                    async with resident.resident(watch):
                        self.fail("unsafe admission")
                self.assertEqual(preflight.call_count, int(when == "during"))
                docker.assert_not_called()
                claim.assert_not_called()

    async def test_pressure_unblocks_waiting_for_load_ack_and_prevents_restart(self):
        watch = model_service.Watch()
        process = Mock(returncode=None)
        process.stdin.is_closing.return_value = False
        process.stdin.drain = AsyncMock()
        sent = asyncio.Event()
        process.stdin.write.side_effect = lambda _: sent.set()
        process.stdout = asyncio.StreamReader()
        backend = worker_pipe.Backend(process)
        async with asyncio.timeout(2):
            starting = asyncio.create_task(watch.start(backend))
            await sent.wait()
            watch.withdraw()
            with self.assertRaisesRegex(ValueError, "launch_pressure"):
                await starting
        self.assertTrue(watch.held and backend.retired)
        self.assertFalse(backend.started)
        self.assertIsNone(watch.starting)
        with self.assertRaisesRegex(ValueError, "launch_pressure"):
            await watch.start(backend)
        process.stdin.write.assert_called_once_with(b'{"op":"start"}\n')

    async def test_external_cancellation_is_not_a_resource_fault(self):
        watch = model_service.Watch()
        worker = Mock()
        launched = asyncio.Event()

        async def wait():
            launched.set()
            await asyncio.Event().wait()

        worker.start = wait
        task = asyncio.create_task(watch.start(worker))
        await asyncio.wait_for(launched.wait(), 1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertFalse(watch.held)
        self.assertIsNone(watch.starting)

    async def test_dead_counter_invalidates_window_and_ends_service(self):
        watch = model_service.Watch()
        with (patch.object(metrics, "os", Mock(name="nt")) as platform,
              patch.object(metrics, "snapshot", side_effect=[sample(1), RuntimeError("gone")])):
            platform.name = "nt"
            async with metrics.monitor(required=True, active=watch.withdraw) as peaks:
                async with peaks.interval() as current:
                    async with asyncio.timeout(2):
                        while not watch.held:
                            await asyncio.sleep(0.02)
        self.assertTrue(watch.held and peaks.fault and current.fault)

    async def test_resource_windows_share_one_stream_with_no_hidden_gap(self):
        peaks = metrics.ResourcePeaks()
        peaks.add(*sample(1, free=17000))
        peaks.add(*sample(2))
        async with peaks.interval() as first:
            peaks.add(*sample(3, free=18000))
            with self.assertRaisesRegex(ValueError, "invalid_sample_window"):
                async with peaks.interval():
                    self.fail("nested measurement")
        self.assertEqual(first.public()["peak_vram_mib"], 2475)
        self.assertFalse(first.fault)
        async with peaks.interval() as second:
            peaks.add(*sample(9))
        self.assertEqual(peaks.samples, 4)
        self.assertEqual(first.samples, 2)
        self.assertEqual(second.samples, 2)
        self.assertEqual(peaks.public()["peak_vram_mib"], 3475)
        self.assertTrue(peaks.fault and second.fault)
        self.assertFalse(first.fault)
        self.assertEqual(second.public()["max_sample_gap_ms"], 6000)

    async def test_busy_baseline_crossing_poll_and_cleanup_do_not_supply_stage_peaks(self):
        peaks = metrics.ResourcePeaks()
        peaks.add(*sample(1, free=6000))
        with patch.object(metrics, "monotonic_ns", return_value=2 * 10**9):
            async with peaks.interval() as current:
                peaks.add(*sample(3, free=8000), began=2 * 10**9 - 1)
                empty = current.stage_report(3 * 10**9)
                self.assertFalse(empty["covered"])
                self.assertEqual((empty["in_window_samples"], empty["excluded_crossing"]), (0, 1))
                self.assertNotIn("peak_vram_mib", empty)
                peaks.add(*sample(4), began=3 * 10**9)
                report = current.stage_report(4 * 10**9)
                self.assertTrue(report["covered"])
                self.assertEqual(report["in_window_samples"], 1)
                self.assertEqual(report["peak_cpu_pct"], 10)
                self.assertFalse(current.stage_report(10 * 10**9)["covered"])
                peaks.add(*sample(5, free=5000))
        self.assertEqual(report["peak_vram_mib"], 1475)
        self.assertEqual(peaks.public()["peak_vram_mib"], 15475)
        self.assertFalse(empty["covered"])

    async def test_benchmark_monitors_load_and_final_withdrawal(self):
        events = []
        peaks = metrics.ResourcePeaks()
        worker = Mock()

        @asynccontextmanager
        async def monitor(*, required, active):
            self.assertTrue(required)
            events.append("start")
            peaks.add(*sample(1))
            yield peaks
            active()
            peaks.add(*sample(2, free=1100))
            events.append("closed")

        @asynccontextmanager
        async def fake(watch):
            events.append("load")
            self.assertFalse(watch.held)
            yield worker
            events.append("retire")

        with (patch.object(benchmark.pilot_gates, "check", return_value=("gpu", "reviewed")) as gate,
              patch.object(benchmark.metrics, "monitor", monitor),
              patch.object(benchmark.resident, "resident", fake),
              patch.object(benchmark, "stages", AsyncMock(return_value={"stages": [], "withdrawn": False})) as stages):
            result = await benchmark.live(20)
        gate.assert_called_once_with("K36")
        stages.assert_awaited_once_with(20, backend=worker, monitor=peaks, approval=("gpu", "reviewed"))
        self.assertEqual(events, ["start", "load", "retire", "closed"])
        self.assertTrue(result["withdrawn"])
        self.assertTrue(result["lifetime_resources"]["pressure"])
