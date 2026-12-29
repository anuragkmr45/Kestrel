"""Exercise K21 orchestration on real loopback TLS with a simulated worker pipe only."""
from contextlib import asynccontextmanager
from hashlib import sha256
import unittest
from unittest.mock import AsyncMock, Mock, patch

from deploy.windows import (context_limit, development_cases, fixture, metrics, model_service as service,
                            proposal, r08_probe, runtime_worker, worker_pipe)
from tests.windows.test_guest_memory import summary


class Simulated:
    def __init__(self):
        self.calls = []
        self.changes = {}
        self.bad_count = False
        self.refuse_budget = True
        self.process = Mock(returncode=None)
        self.process.stdin.is_closing.return_value = False
        self.backend = worker_pipe.Backend(self.process)
        self.backend.exchange = self.exchange

    async def exchange(self, packet):
        op = packet["op"]
        self.calls.append(op)
        if op == "start":
            return dict(status="ready", model=proposal.MODEL, revision=runtime_worker.PIN["revision"],
                        vllm=runtime_worker.VERSIONS["vllm"], load_ns=123000)
        key = packet["id"]
        if op == "health":
            return dict(id=key, status="ready", revision=runtime_worker.PIN["revision"],
                        memory=summary(self.calls.count("health")))
        context = proposal.servable(packet["payload"])
        if len(context["request"]) > 810 and self.refuse_budget:
            return dict(status="invalid_input", id=key)
        control = dict(fixture.FIXTURES["fixture:t4"], dimensions=[], population="all_permitted", source=None)
        value = proposal.completion(key, {**control, **self.changes})
        count = 6144 if op == "boundary" else (399 if self.bad_count else 400)
        stats = dict(input_tokens=count, output_tokens=65, first_ns=10000, total_ns=20000,
                     prefill_ns=1000, decode_ns=1500, engine_queue_ns=10)
        return dict(id=key, status="ok", stats=stats, completion=value)


class Probe(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.contexts = r08_probe.credentials()

    async def asyncSetUp(self):
        self.worker = Simulated()
        await self.worker.backend.start()
        self.control = proposal.request(development_cases.exclusion())
        self.peaks = metrics.ResourcePeaks()
        self.enterContext(patch.object(context_limit, "REQUEST_SHA256",
                                       sha256(fixture.encode(self.control) + b"\n").hexdigest()))

    async def local(self):
        return await service.check_local(self.worker.backend, self.control, self.contexts, self.peaks)

    async def test_mock_responses_cannot_qualify_the_worker(self):
        valid = dict(service.HEALTH)
        self.assertTrue(service.live_health(valid))
        for value in (None, [], {"ready": True}, dict(valid, synthetic=True, fixture="cpu"),
                      dict(valid, fixture="cpu"), dict(valid, synthetic=0), dict(valid, ready=1),
                      dict(valid, model="other"), dict(valid, ready=False), dict(valid, synthetic=True)):
            with self.subTest(value=value), patch.object(self.worker.backend, "health", return_value=value):
                with self.assertRaisesRegex(ValueError, "resource_or_engine"):
                    await self.local()
        self.assertEqual(self.worker.calls, ["start"])

    async def test_real_tls_denial_and_oversize_before_frozen_control_and_operator_job(self):
        result = await self.local()
        self.assertEqual(self.worker.calls, ["start", "generate", "generate", "health", "boundary", "health"])
        self.assertEqual(result["input_refusals"], 2)
        self.assertEqual(result["http_calls"], 6)
        self.assertEqual(result["identity_refusals"], 1)
        self.assertEqual(result["http_generations"], 1)
        self.assertEqual(result["control"]["input_tokens"]["max"], 400)
        self.assertEqual(result["window"]["input_tokens"]["max"], 6144)
        self.assertTrue(result["trace_echo_verified"])
        for field in ("fixture:", "authorization", "correlation_id", "request", "prompt", "e1"):
            self.assertNotIn(field, str(result))

    async def test_unexpected_count_or_intent_never_runs_boundary(self):
        self.worker.bad_count = True
        with self.assertRaisesRegex(ValueError, "token_or_schema"):
            await self.local()
        self.assertNotIn("boundary", self.worker.calls)
        self.worker = Simulated()
        await self.worker.backend.start()
        self.worker.changes = dict(period={"start": "2025-01-01", "end_exclusive": "2026-01-01"})
        with self.assertRaisesRegex(ValueError, "period_mismatch"):
            await self.local()
        self.assertNotIn("boundary", self.worker.calls)

    async def test_failed_budget_check_blocks_further_work(self):
        self.worker.refuse_budget = False
        with self.assertRaisesRegex(ValueError, "input_refusal"):
            await self.local()
        self.assertEqual(self.worker.calls, ["start", "generate"])

    async def test_bad_observer_or_worker_is_unavailable(self):
        self.peaks.fault = True
        with self.assertRaisesRegex(ValueError, "resource_or_engine"):
            await self.local()
        self.peaks.fault = False
        self.peaks.pressure = True
        with self.assertRaisesRegex(ValueError, "resource_or_engine"):
            await self.local()
        self.assertEqual(self.worker.calls, ["start"])
        watch = service.Watch()
        watch.worker = self.worker.backend
        watch.withdraw()
        self.assertTrue(watch.held)
        self.worker.process.stdin.close.assert_called_once()
        with self.assertRaises(fixture.Rejected):
            self.worker.backend.health()

    async def test_stop_before_secrets_or_launch_on_either_hold(self):
        with (patch.object(service.pilot_gates, "check", side_effect=ValueError("hold")) as gate,
              patch.object(service.resident, "resident") as launch,
              patch.object(service.r08_probe, "credentials") as credentials,
              patch.object(service.qualification_case, "read") as control):
            for action in (service.smoke, service.restart):
                with self.assertRaisesRegex(ValueError, "hold"):
                    await action()
            self.assertEqual([call.args for call in gate.call_args_list], [("K21",), ("R11",)])
            launch.assert_not_called()
            credentials.assert_not_called()
            control.assert_not_called()

    async def test_retirement_failure_prevents_replacement(self):
        attempts = []

        @asynccontextmanager
        async def simulated(watch):
            attempts.append(1)
            self.worker.backend.startup_ns = 12000000
            yield self.worker.backend
            raise ValueError("unsettled")

        @asynccontextmanager
        async def observer(**kwargs):
            yield self.peaks

        with (patch.object(service.pilot_gates, "check"),
              patch.object(service.resident, "resident", simulated),
              patch.object(service.metrics, "monitor", observer),
              patch.object(service.qualification_case, "read", return_value=self.control),
              patch.object(service.r08_probe, "credentials", return_value=self.contexts)):
            with self.assertRaisesRegex(ValueError, "unsettled"):
                await service.restart()
        self.assertEqual(attempts, [1])

    async def test_changed_dependencies_checked_between_runs(self):
        with (patch.object(service.pilot_gates, "check", side_effect=[None, ValueError("withdrawn")]),
              patch.object(service, "smoke", AsyncMock(return_value={"retired": True})) as first):
            with self.assertRaisesRegex(ValueError, "withdrawn"):
                await service.restart()
            self.assertEqual(first.await_count, 1)
