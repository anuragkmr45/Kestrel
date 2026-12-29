"""Check the CPU Docker interruption selector and settlement, with no Docker daemon or process."""
import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from deploy.windows import admission, fixture, r08_probe
from tests.windows import probe_worker_outage as trial


class Target(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.cid = uuid4().hex * 2
        self.label = uuid4().hex
        self.backend = trial.sdk.FixturePipe(Mock(returncode=None))
        self.backend.opcode = "cpu_stop"
        await self.backend.lock.acquire()
        self.enterContext(patch.object(trial.resident, "store"))
        self.pending = self.enterContext(patch.object(trial.resident, "pending", return_value=None))
        self.lookup = self.enterContext(patch.object(trial.resident, "existing", return_value=self.cid))
        self.inspect = self.enterContext(patch.object(trial.resident, "identity"))
        self.retire = self.enterContext(patch.object(trial.resident, "retire"))

    async def stop(self):
        await trial.stop(self.backend, self.cid, self.label)

    async def test_resident_name_and_pending_receipt_never_stop(self):
        with self.assertRaisesRegex(ValueError, "wrong_target"):
            await self.stop()
        self.pending.return_value = self.label
        with (patch.object(trial.resident, "NAME", "kestrel-sdk-check-" + uuid4().hex),
              self.assertRaisesRegex(ValueError, "wrong_target")):
            await self.stop()
        self.lookup.assert_not_called()
        self.retire.assert_not_called()

    async def test_wrong_id_or_label_never_stops(self):
        with patch.object(trial.resident, "NAME", "kestrel-sdk-check-" + uuid4().hex):
            self.lookup.return_value = uuid4().hex * 2
            with self.assertRaisesRegex(ValueError, "instance_changed"):
                await self.stop()
            self.inspect.assert_not_called()
            self.lookup.return_value = self.cid
            self.inspect.side_effect = ValueError("changed")
            with self.assertRaisesRegex(ValueError, "changed"):
                await self.stop()
        self.retire.assert_not_called()

    async def test_only_bound_disposable_stop_with_busy_slot(self):
        with patch.object(trial.resident, "NAME", "kestrel-sdk-check-" + uuid4().hex):
            await self.stop()
            self.backend.lock.release()
            with self.assertRaisesRegex(ValueError, "wrong_target"):
                await self.stop()
        self.inspect.assert_called_once_with(self.cid, self.label)
        self.retire.assert_called_once_with(self.label, self.cid)

    async def test_eof_withdraws_only_the_synthetic_pipe(self):
        self.backend.opcode = "cpu_eof"
        with patch.object(trial.resident, "NAME", "kestrel-sdk-check-" + uuid4().hex):
            await self.stop()
        self.assertTrue(self.backend.retired)
        self.retire.assert_not_called()


class Saturation(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.contexts = r08_probe.credentials()

    async def sample(self, users, *, lost=False):
        arrived = asyncio.Event()
        exit_now = asyncio.Event()
        backend = SimpleNamespace(retired=False, unavailable=0, stats=[{}], opcode="cpu_stop")

        def prepare(payload):
            async def blocked():
                arrived.set()
                await exit_now.wait()
                backend.retired = True
                backend.unavailable = 1
                raise admission.Uncertain("synthetic_exit")
            return blocked

        async def observe(*args):
            await asyncio.wait_for(arrived.wait(), 2)

        async def stop(*args):
            exit_now.set()

        backend.prepare = prepare
        original = trial.observations.Window.matches
        with (patch.object(trial.sdk.lifecycle, "observe", observe),
              patch.object(trial, "stop", stop),
              patch.object(trial.observations.Window, "matches", (lambda *_: False) if lost else original)):
            return await trial.interrupt(users, backend, None, None, self.contexts, uuid4().hex * 2, fixture.request())

    async def test_one_running_nineteen_waiting_and_no_reissue(self):
        _, row = await self.sample(20)
        self.assertEqual((row["dispatches"], row["peak_waiting"], row["unavailable_503"]), (1, 19, 20))
        self.assertEqual((row["overflow_429"], row["retries"]), (1, 0))
        self.assertEqual((row["queue_ms"]["n"], row["service_ms"]["n"]), (20, 1))
        self.assertIn("p95", row["failed_ms"])
        self.assertNotIn("p99", row["failed_ms"])

    async def test_unmatched_terminal_evidence_is_never_accepted(self):
        with self.assertRaisesRegex(ValueError, "incomplete_outage"):
            await self.sample(1, lost=True)

    async def test_unknown_workload_cannot_stop_a_worker(self):
        with patch.object(trial, "stop", AsyncMock()) as stop:
            for users in (True, 2, 21):
                with self.assertRaisesRegex(ValueError, "stage"):
                    await trial.interrupt(users, None, None, None, None, None, None)
            stop.assert_not_called()
