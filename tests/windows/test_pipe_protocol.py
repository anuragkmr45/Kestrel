"""Cross-mode startup rejection. No actual child or model is needed."""
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock

from deploy.windows import fixture, model_service, worker_pipe
from tests.windows.probe_worker_pipe import FixturePipe
from tests.windows.test_resident import readiness


class Protocol(IsolatedAsyncioTestCase):
    def backend(self, kind, response):
        child = Mock(returncode=None)
        child.stdin.is_closing.return_value = False
        pipe = kind(child)
        pipe.exchange = AsyncMock(return_value=response)
        return pipe

    async def test_live_supervisor_rejects_fixture_startup(self):
        pipe = self.backend(worker_pipe.Backend, {"synthetic": True, "op": "cpu_fixture"})
        with self.assertRaises((KeyError, RuntimeError)):
            await pipe.start()
        pipe.exchange.assert_awaited_once_with({"op": "start"})
        self.assertTrue(pipe.retired and not pipe.started)
        pipe.process.stdin.close.assert_called_once()

    async def test_fixture_never_sends_start_or_reports_live_health(self):
        pipe = self.backend(FixturePipe, {"synthetic": True, "op": "cpu_fixture"})
        await pipe.start()
        self.assertIs(pipe.health()["synthetic"], True)
        self.assertFalse(model_service.live_health(pipe.health()))
        with self.assertRaisesRegex(ValueError, "fixture_handshake"):
            await pipe.start()
        pipe.exchange.assert_awaited_once_with({"op": "cpu_fixture"})
        with self.assertRaises(fixture.Rejected):
            pipe.health()

    async def test_fixture_rejects_live_mixed_and_untyped_health(self):
        for packet in (readiness(), {"op": "cpu_fixture", "synthetic": 1},
                       {"op": "cpu_fixture", "synthetic": False},
                       {"op": "cpu_fixture", "synthetic": True, "extra": None}):
            pipe = self.backend(FixturePipe, packet)
            with self.assertRaisesRegex(ValueError, "fixture_handshake"):
                await pipe.start()
            self.assertTrue(pipe.retired and not pipe.started)
            pipe.exchange.assert_awaited_once_with({"op": "cpu_fixture"})
            pipe.process.stdin.close.assert_called_once()
