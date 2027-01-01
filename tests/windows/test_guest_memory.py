"""Guest pressure and loss tests without hardware access or real memory exhaustion."""
import asyncio
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from deploy.windows import guest_memory as mem, runtime_worker, worker_pipe


def summary(samples=1, **changes):
    return dict(dict(samples=samples, limit_mib=12288, min_available_mib=8000,
                     peak_charged_mib=201, peak_working_mib=200), **changes)


class LinuxReadout(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for path, text in {"memory.max": str(12288 * mem.MIB), "memory.swap.max": "0",
                           "memory.swap.current": "0", "memory.events": "max 17\noom 0\noom_kill 0\n",
                           "memory.current": str(201 * mem.MIB), "memory.stat": "inactive_file 1048576\n",
                           "meminfo": "MemAvailable:   8192000 kB\nMemTotal: 16384000 kB\n"}.items():
            (self.root / path).write_bytes(text.encode("ascii"))

    def read(self):
        return mem.read(self.root, self.root / "meminfo")

    def test_compose_limit_and_file_cache(self):
        self.assertEqual(self.read(), (8000, 201, 200))
        (self.root / "memory.stat").write_text("inactive_file 999999999", encoding="ascii")
        self.assertEqual(self.read(), (8000, 201, 201))
        (self.root / "memory.current").write_text(str(200 * mem.MIB + 1), encoding="ascii")
        self.assertEqual(self.read(), (8000, 201, 201))

    def test_missing_ambiguous_swap_oom_wrong_limit_or_bad_units_fail(self):
        for name, value in (("memory.max", "max"), ("memory.max", str(16384 * mem.MIB)),
                            ("memory.swap.max", "1"), ("memory.swap.current", "1"),
                            ("memory.events", "oom 1\noom_kill 0"), ("memory.events", "oom 0\noom_kill 1"),
                            ("memory.events", "oom 0\noom 0\noom_kill 0"), ("memory.current", "-1"),
                            ("memory.current", "0"), ("memory.stat", "file 50"),
                            ("meminfo", "MemAvailable: 8000000 kB\nMemTotal: 16000000 MB")):
            path = self.root / name
            before = path.read_bytes()
            path.write_bytes(value.encode("ascii"))
            with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                self.read()
            path.write_bytes(before)

    def test_cumulative_extrema_and_irreversible_latch(self):
        budget = mem.Budget()
        with patch.object(mem, "read", side_effect=[(8000, 201, 200), (1024, 12000, 11520),
                                                    (9000, 80, 75), (1023, 60, 50)]) as read:
            self.assertEqual(budget.sample(), summary())
            budget.sample()
            self.assertEqual(budget.sample(), summary(3, min_available_mib=1024, peak_charged_mib=12000,
                                                       peak_working_mib=11520))
            for _ in range(2):
                with self.assertRaises(ValueError):
                    budget.sample()
            self.assertEqual(read.call_count, 4)
        for short in ((6143, 201, 200), (8000, 11900, 11521), (8000, 1, 2)):
            with patch.object(mem, "read", return_value=short), self.assertRaises(ValueError):
                mem.Budget().sample()


class GuestMonitor(unittest.IsolatedAsyncioTestCase):
    async def test_heartbeat_must_be_exact_monotone_and_private(self):
        for change in (dict(samples=1), dict(samples=True), dict(limit_mib=16384),
                       dict(peak_charged_mib=200), dict(peak_working_mib=199),
                       dict(peak_working_mib=202), dict(min_available_mib=8100),
                       dict(min_available_mib=1023), dict(path="untrusted")):
            process = Mock(returncode=None)
            process.stdin.is_closing.return_value = False
            backend = worker_pipe.Backend(process)
            backend.started = True

            async def answer(packet):
                memory = summary() if backend.memory is None else dict(summary(2), **change)
                return dict(status="ready", id=packet["id"], revision=runtime_worker.PIN["revision"],
                            memory=memory)

            backend.exchange = answer
            await backend.check()
            self.assertEqual(backend.memory, summary())
            self.assertNotIn("memory", backend.health())
            with self.subTest(change=change), self.assertRaises(ValueError):
                await backend.check()
            self.assertTrue(backend.retired)
            process.stdin.close.assert_called_once()

    async def test_pressure_cancels_pending_operation_and_disallows_reuse(self):
        budget, stopped = mem.Budget(), asyncio.Event()

        async def pending():
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

        with patch.object(mem, "read", return_value=(8000, 12288, 12000)):
            with self.assertRaises(ExceptionGroup) as captured:
                async with asyncio.timeout(2):
                    await budget.supervise(pending)
        self.assertTrue(stopped.is_set())
        self.assertTrue(budget.failed)
        self.assertIsInstance(captured.exception.exceptions[0], ValueError)

    async def test_clean_retirement_cancels_polling(self):
        budget = mem.Budget()
        operation = AsyncMock(return_value="done")
        self.assertEqual(await budget.supervise(operation), "done")
        operation.assert_awaited_once()
        self.assertFalse(budget.failed)
