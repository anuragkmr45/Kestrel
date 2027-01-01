import asyncio
from collections import deque
import unittest

from deploy.windows import metrics
from deploy.windows.admission import GenerationGate, Uncertain
from deploy.windows.fixture import Rejected


def limit():
    return asyncio.get_running_loop().time() + 3


async def value():
    return 7


class Admission(unittest.IsolatedAsyncioTestCase):
    async def test_single_active_fifo_staged_load_and_saturation(self):
        for clients in (1, 5, 10, 20):
            seen = []
            first = asyncio.Event()
            drain = asyncio.Event()
            gate = GenerationGate(clients - 1)
            active = 0

            async def operation(index):
                nonlocal active
                active += 1
                self.assertEqual(active, 1)
                first.set()
                await drain.wait()
                seen.append(index)
                active -= 1
                return index

            jobs = [asyncio.create_task(gate.run(lambda n=n: operation(n), limit())) for n in range(clients)]
            await asyncio.wait_for(first.wait(), 1)
            self.assertEqual(gate.depth, clients - 1)
            self.assertFalse(gate.has_capacity)
            with self.assertRaises(Rejected) as caught:
                await gate.run(value, limit())
            self.assertEqual(caught.exception.status, 429)
            self.assertEqual(gate.dispatched, 1)
            self.assertTrue(metrics.incidents(gate)["queue_alert"])
            self.assertFalse(gate.failure_times)
            drain.set()
            results = await asyncio.gather(*jobs)
            self.assertEqual([r.value for r in results], list(range(clients)))
            self.assertEqual(seen, list(range(clients)))
            self.assertTrue(all(r.queue_ms >= 0 and r.service_ms >= 0 for r in results))
            self.assertEqual((gate.active, gate.depth, gate.peak_waiting), (0, 0, clients - 1))
            self.assertEqual((gate.running, gate.peak_running, gate.finished), (0, 1, clients))
            self.assertTrue(gate.has_capacity)
            self.assertEqual(gate.overflows, 1)

    async def test_expired_or_cancelled_waiter_never_runs(self):
        gate = GenerationGate()
        stop = asyncio.Event()
        active = asyncio.create_task(gate.run(stop.wait, limit()))
        await asyncio.sleep(0)
        pending = asyncio.create_task(gate.run(value, limit()))
        await asyncio.sleep(0)
        pending.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await pending
        with self.assertRaises(Rejected) as caught:
            await gate.run(value, asyncio.get_running_loop().time() + 0.02)
        self.assertEqual(caught.exception.status, 504)
        self.assertEqual(gate.depth, 0)
        self.assertEqual(gate.dispatched, 1)
        self.assertEqual((gate.running, gate.peak_running, gate.finished), (1, 1, 0))
        summary = metrics.incidents(gate)
        self.assertTrue(summary["queue_alert"])
        self.assertEqual(summary["failed_wait_ms"]["n"], 2)
        self.assertEqual(summary["failed_service_ms"], {"n": 0})
        stop.set()
        await active
        self.assertEqual((await gate.run(value, limit())).value, 7)
        self.assertEqual((gate.running, gate.finished), (0, 2))

    async def test_queue_threshold_and_failure_history_bound(self):
        gate = GenerationGate()
        gate.peak_queue_ms = 999
        self.assertFalse(metrics.incidents(gate)["queue_alert"])
        gate.peak_queue_ms = 1000
        self.assertTrue(metrics.incidents(gate)["queue_alert"])
        gate.failure_times = deque(maxlen=2)

        async def invalid():
            raise Rejected("invalid_fields")

        for _ in range(3):
            with self.assertRaises(Rejected):
                await gate.run(invalid, limit())
        report = metrics.incidents(gate)
        self.assertEqual(report["timing_drops"], 1)
        self.assertEqual(report["failed_wait_ms"]["n"], 2)
        self.assertEqual(report["failed_service_ms"]["n"], 2)
        self.assertNotIn("invalid_fields", str(report))

    async def test_interrupted_engine_holds_slot_through_cleanup(self):
        gate = GenerationGate(0)
        cleanup, released = asyncio.Event(), asyncio.Event()

        async def slow():
            try:
                await asyncio.Event().wait()
            finally:
                cleanup.set()
                await released.wait()

        with self.assertRaisesRegex(Rejected, "deadline"):
            await gate.run(slow, asyncio.get_running_loop().time() + 0.05)
        await asyncio.wait_for(cleanup.wait(), 1)
        self.assertEqual(gate.active, 1)
        with self.assertRaisesRegex(Rejected, "capacity"):
            await gate.run(value, limit())
        released.set()
        async with asyncio.timeout(1):
            while gate.active:
                await asyncio.sleep(0)
        self.assertEqual((await gate.run(value, limit())).value, 7)
        self.assertEqual(gate.timeouts, 1)

    async def test_block_unknown_engine_and_pressure_until_reconciled(self):
        for issue in (Uncertain, MemoryError, RuntimeError):
            gate = GenerationGate()

            async def fault():
                raise issue("private details")

            with self.assertRaises(Rejected) as caught:
                await gate.run(fault, limit())
            self.assertEqual(str(caught.exception), "unavailable")
            self.assertEqual(caught.exception.status, 503)
            gate.available(True)
            self.assertFalse(gate.ready)
            with self.assertRaises(Rejected):
                await gate.run(value, limit())
            self.assertEqual(gate.dispatched, 1)
            gate.reconciled()
            self.assertEqual((await gate.run(value, limit())).value, 7)
            gate.available(False)
            with self.assertRaisesRegex(Rejected, "unavailable"):
                await gate.run(value, limit())

    async def test_shutdown_rejects_queue_and_does_not_restart(self):
        active = asyncio.Event()
        blocked = asyncio.Event()
        gate = GenerationGate()

        async def run():
            active.set()
            await blocked.wait()

        job = asyncio.create_task(gate.run(run, limit()))
        await asyncio.wait_for(active.wait(), 1)
        pending = asyncio.create_task(gate.run(value, limit()))
        await asyncio.sleep(0)
        with self.assertRaises(RuntimeError):
            gate.reconciled()
        gate.stop()
        for task in (job, pending):
            with self.assertRaisesRegex(Rejected, "unavailable"):
                await task
        self.assertEqual(gate.dispatched, 1)
        self.assertEqual((gate.active, gate.depth), (0, 0))
        gate.available(True)
        self.assertFalse(gate.ready)

    async def test_cancelled_caller_does_not_log_a_late_worker_error_or_release_the_hold(self):
        loop = asyncio.get_running_loop()
        reported = []
        old = loop.get_exception_handler()
        loop.set_exception_handler(lambda _, entry: reported.append(entry))
        try:
            started = asyncio.Event()
            gate = GenerationGate()

            async def uncertain():
                started.set()
                try:
                    await asyncio.Event().wait()
                except asyncio.CancelledError:
                    await asyncio.sleep(0)
                    raise Uncertain("restricted diagnostic") from None

            task = asyncio.create_task(gate.run(uncertain, limit()))
            await asyncio.wait_for(started.wait(), 1)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            async with asyncio.timeout(1):
                while gate.active:
                    await asyncio.sleep(0)
            await asyncio.sleep(0)
            self.assertFalse(gate.ready)
            with self.assertRaises(Uncertain):
                await gate.drain()
            self.assertEqual(len(reported), 0)
        finally:
            loop.set_exception_handler(old)

    async def test_configuration_and_deadline(self):
        for size in (True, -1, 20, None):
            with self.assertRaisesRegex(ValueError, "queue_limit"):
                GenerationGate(size)
        gate = GenerationGate()
        for deadline in (True, -1, float("nan"), float("inf"), None):
            with self.assertRaisesRegex(Rejected, "deadline"):
                await gate.run(value, deadline)
        self.assertEqual(gate.dispatched, 0)

    async def test_unknown_shutdown_holds_gate_until_confirmed(self):
        gate = GenerationGate()
        started, release = asyncio.Event(), asyncio.Event()

        async def operation():
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                await release.wait()

        job = asyncio.create_task(gate.run(operation, limit()))
        await asyncio.wait_for(started.wait(), 1)
        with self.assertRaisesRegex(Uncertain, "unconfirmed_shutdown"):
            await gate.drain(0.02)
        self.assertEqual(gate.active, 1)
        self.assertFalse(gate.ready)
        with self.assertRaisesRegex(Rejected, "unavailable"):
            await gate.run(value, limit())
        release.set()
        with self.assertRaisesRegex(Rejected, "unavailable"):
            await job
        self.assertEqual(gate.active, 0)
