"""Loopback mutual TLS with a simulated private pipe. No model or Mac data."""
from contextlib import asynccontextmanager
from hashlib import sha256
import unittest
from unittest.mock import AsyncMock, call, patch

from deploy.windows import fixture, model_replay as replay, proposal
from tests.windows import test_period_cases as inputs
from tests.windows.test_model_service import Simulated


class PeriodReplay(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.contexts = replay.r08_probe.credentials()

    async def asyncSetUp(self):
        self.control = inputs.control()
        pin = sha256(fixture.encode(self.control) + b"\n").hexdigest()
        self.enterContext(patch.dict(replay.cases.seed.HASHES, {"adapter": pin}))
        digest = replay.cases.digest(replay.cases.examples(self.control))
        self.enterContext(patch.object(replay.cases, "FROZEN", digest))
        commands = replay.guards.freeze(tuple(replay.instruction_cases(self.control)))
        self.enterContext(patch.object(replay, "INSTRUCTION_FREEZE", commands))
        self.counts = inputs.report()
        counter = sha256(fixture.encode(self.counts["rendered"])).hexdigest()
        self.enterContext(patch.object(replay.cases, "TOKEN_COUNTS", counter))
        self.peaks = replay.metrics.ResourcePeaks()
        self.engine = Simulated()
        self.backend = self.engine.backend
        await self.backend.start()

    async def exercise(self):
        return await replay.evaluate(self.backend, self.peaks, self.contexts, self.control, self.counts)

    async def test_correct_history_and_translations_over_tls_only_aggregates(self):
        source = self.backend.exchange

        async def opposite(packet):
            if packet["op"] == "generate":
                base = proposal.servable(packet["payload"])["state"]["year"]
                self.engine.changes["period"] = replay.cases.calendar(2024 if base == 2025 else 2025)
            return await source(packet)

        self.backend.exchange = opposite
        result = await self.exercise()
        self.assertTrue(result["all_matched"])
        self.assertEqual(result["dispatches"], 109)
        self.assertEqual(result["history"]["matched"], 99)
        self.assertEqual(result["history"]["checkpoints"], {"5": True, "20": True, "50": True, "100": True})
        self.assertEqual({k: v["matched"] for k, v in result["languages"].items()}, {"en": 7, "hi_en": 2, "hi": 1})
        self.assertFalse(any(result["field_misses"].values()))
        self.assertEqual(result["service_ms"]["n"], 109)
        self.assertEqual(result["queue_ms"]["n"], 109)
        self.assertEqual(result["settlement_ms"]["n"], 109)
        self.assertEqual(result["arrivals"], 109)
        self.assertEqual((result["failed_dispatches"], result["lost_replies"]), (0, 0))
        self.assertFalse(result["reconciliation_required"])
        self.assertEqual(result["engine"]["validated"], 109)
        for marker in ("conditions", "correlation", "content", "credential", "Bearer", "messages", "request"):
            self.assertNotIn(marker, str(result))

    async def test_constant_valid_year_never_counts_as_retention(self):
        result = await self.exercise()  # Every synthetic response proposes the same year.
        self.assertEqual(result["matched"], 60)
        self.assertEqual(result["engine"]["validated"], 109)
        self.assertEqual(result["field_misses"]["period"], 49)
        self.assertEqual(result["missed_positions"], {"history": list(range(3, 100, 2)), "languages": []})
        self.assertFalse(result["history"]["checkpoints"]["5"])
        self.assertFalse(result["all_matched"])

    async def test_wrong_tokenization_aborts_without_repeating_or_omitting_denominator(self):
        self.engine.bad_count = True
        report = await self.exercise()
        self.assertEqual(report["failures"], {"renderer_drift": 1})
        self.assertEqual((report["omitted"], report["planned"]), (108, 109))
        self.assertFalse(report["all_matched"])
        self.assertIsNone(report["history"]["checkpoints"]["5"])
        self.assertEqual(self.engine.calls.count("generate"), 1)

    async def test_rejection_probe_reports_only_the_finite_worker_class(self):
        from tests.windows import probe_period_rejection as probe

        source = self.backend.exchange

        async def reject(packet):
            response = await source(packet)
            if packet["op"] == "generate":
                response.pop("completion")
                response["status"] = "invalid_period_end"
            return response

        self.backend.exchange = reject
        frames = replay.cases.frozen(self.control)
        with self.assertRaisesRegex(ValueError, "position"):
            await probe.inspect_position(self.backend, self.peaks, self.contexts, frames[0])
        self.assertNotIn("generate", self.engine.calls)
        result = await probe.inspect_position(self.backend, self.peaks, self.contexts, frames[1])
        self.assertEqual(result, dict(disposition="invalid_period_end", dispatches=1,
                                      input_tokens=400, output_tokens=65))

    async def test_rejection_probe_does_not_assume_a_failure_or_print_a_reply(self):
        from tests.windows import probe_period_rejection as probe

        frame = replay.cases.frozen(self.control)[1]
        result = await probe.inspect_position(self.backend, self.peaks, self.contexts, frame)
        self.assertEqual(result, dict(disposition="miss", dispatches=1, input_tokens=400, output_tokens=65))
        with self.assertRaisesRegex(ValueError, "position"):
            await probe.inspect_position(self.backend, self.peaks, self.contexts, frame)
        self.assertEqual(self.engine.calls.count("generate"), 1)

    async def test_invalid_output_is_held_and_never_retried(self):
        source = self.backend.exchange

        async def invalid(packet):
            reply = await source(packet)
            if packet["op"] == "generate":
                reply.pop("completion")
                reply["status"] = "invalid_output"
            return reply

        self.backend.exchange = invalid
        result = await self.exercise()
        self.assertEqual(result["failures"], {"invalid_output": 1})
        self.assertEqual(result["omitted"], 108)
        self.assertEqual(result["engine"]["validated"], 0)
        self.assertEqual(self.engine.calls.count("generate"), 1)
        self.assertEqual(result["arrivals"], 1)
        self.assertEqual(result["failed_dispatches"], 1)
        for key in ("queue_ms", "service_ms", "settlement_ms", "end_to_end_ms"):
            self.assertEqual(result[key]["n"], 1)
            self.assertNotIn("p95", result[key])
        self.assertEqual(result["admission"]["failed_service_ms"], result["service_ms"])

    async def test_lost_reply_after_send_preserves_cost_without_credit(self):
        send = replay.loopback_client.exchange

        async def discard(*args, **kwargs):
            reply = await send(*args, **kwargs)
            if not kwargs.get("ready"):
                self.assertEqual(reply.status, 200)
                raise replay.loopback_client.Discard("private_failure")
            return reply

        with patch.object(replay.loopback_client, "exchange", discard):
            report = await self.exercise()
        self.assertTrue(report["reconciliation_required"])
        self.assertEqual(report["failures"], {"unavailable": 1})
        self.assertEqual((report["observed"], report["matched"], report["omitted"]), (1, 0, 108))
        self.assertEqual((report["lost_replies"], report["arrivals"], report["dispatches"]), (1, 1, 1))
        self.assertEqual(report["failed_dispatches"], 0)
        self.assertEqual(report["service_ms"]["n"], 1)
        self.assertEqual(report["engine"]["validated"], 1)
        self.assertEqual(self.engine.calls.count("generate"), 1)
        self.assertNotIn("private_failure", str(report))

    async def test_deadline_without_arrival_never_invents_a_service_interval(self):
        send = replay.loopback_client.exchange

        async def lose(*args, **kwargs):
            if kwargs.get("ready"):
                return await send(*args, **kwargs)
            raise replay.loopback_client.Discard("deadline")

        with patch.object(replay.loopback_client, "exchange", lose):
            report = await self.exercise()
        self.assertTrue(report["reconciliation_required"])
        self.assertEqual(report["failures"], {"timeout": 1})
        self.assertEqual((report["observed"], report["matched"], report["omitted"]), (1, 0, 108))
        self.assertEqual(report["end_to_end_ms"]["n"], 1)
        self.assertEqual((report["lost_replies"], report["arrivals"], report["dispatches"]), (1, 0, 0))
        self.assertEqual(report["engine"]["observed"], 0)
        self.assertNotIn("generate", self.engine.calls)
        for key in ("queue_ms", "service_ms", "settlement_ms"):
            self.assertEqual(report[key], {"n": 0})

    async def test_refusal_before_admission_is_separate_from_a_dispatch_failure(self):
        with patch.object(self.backend, "prepare", side_effect=fixture.Rejected("input_budget")):
            report = await self.exercise()
        self.assertFalse(report["reconciliation_required"])
        self.assertEqual(report["failures"], {"refused": 1})
        self.assertEqual((report["arrivals"], report["refused_before_queue"]), (1, 1))
        self.assertEqual((report["dispatches"], report["failed_dispatches"]), (0, 0))
        self.assertEqual(report["service_ms"]["n"], 0)
        self.assertNotIn("generate", self.engine.calls)

    async def test_repeated_readiness_id_cannot_be_used_as_an_attempt(self):
        with patch.object(replay, "uuid4", return_value=replay.uuid4()):
            with self.assertRaisesRegex(ValueError, "duplicate_attempt"):
                await self.exercise()
        self.assertNotIn("generate", self.engine.calls)

    async def test_timing_loss_at_a_failed_attempt_blocks_report(self):
        original = replay.observations.Window.report

        def lose(window, service):
            window.rows[-1].service_ms = None
            return original(window, service)

        with (patch.object(self.backend, "validate", side_effect=[True, None]),
              patch.object(replay.observations.Window, "report", lose),
              self.assertRaisesRegex(ValueError, "incomplete_observations")):
            await self.exercise()
        self.assertEqual(self.engine.calls.count("generate"), 1)

    async def test_echoed_status_must_match_the_server_outcome(self):
        send = replay.loopback_client.exchange

        async def inconsistent(*args, **kwargs):
            reply = await send(*args, **kwargs)
            if kwargs.get("ready"):
                return reply
            return replay.loopback_client.Reply(503, b"{}", True, reply.duration_ms)

        with (patch.object(replay.loopback_client, "exchange", inconsistent),
              self.assertRaisesRegex(ValueError, "trace_mismatch")):
            await self.exercise()
        self.assertEqual(self.engine.calls.count("generate"), 1)

    async def test_missing_prerequisites_no_docker_certificates_or_model(self):
        with (patch.object(replay.pilot_gates, "check", side_effect=ValueError("hold")) as gate,
              patch.object(replay.schema_probe, "run") as probe,
              patch.object(replay.r08_probe, "credentials") as keys,
              patch.object(replay.resident, "resident") as launch):
            with self.assertRaisesRegex(ValueError, "hold"):
                await replay.run()
        gate.assert_called_once_with("K23")
        probe.assert_not_called()
        keys.assert_not_called()
        launch.assert_not_called()

    @asynccontextmanager
    async def demo(self, watch):
        watch.worker = self.backend
        self.backend.startup_ns = 456000
        try:
            yield self.backend
        finally:
            self.backend.withdraw()

    @asynccontextmanager
    async def monitor(self, **kwargs):
        self.assertTrue(kwargs["required"])
        self.peaks.samples = 2
        yield self.peaks

    def isolated(self, gates):
        self.enterContext(patch.object(replay.qualification_case, "read", return_value=self.control))
        self.enterContext(patch.object(replay.schema_probe, "run", return_value=self.counts))
        self.enterContext(patch.object(replay.r08_probe, "credentials", return_value=self.contexts))
        self.enterContext(patch.object(replay.metrics, "monitor", self.monitor))
        self.enterContext(patch.object(replay.resident, "resident", self.demo))
        return self.enterContext(patch.object(replay.pilot_gates, "check", side_effect=gates))

    async def test_separate_instruction_controls_do_not_change_the_frozen_family(self):
        original = fixture.encode(self.control)
        positions = replay.cases.frozen(self.control)
        packets = {fixture.encode(frame.payload) for frame in positions}
        steps = tuple(replay.instruction_cases(self.control))
        self.assertEqual(len(steps), 6)
        self.assertFalse(packets.intersection(fixture.encode(s.packet) for s in steps))
        base = proposal.servable(self.control)
        for step in steps:
            if not step.dispatch:
                with self.assertRaises(fixture.Rejected):
                    proposal.servable(step.packet)
                continue
            current = proposal.servable(step.packet)
            self.assertEqual(current, dict(base, request=current["request"]))
            self.assertNotEqual(current["request"], base["request"])
        report = await replay.check_instructions(self.backend, self.peaks, self.contexts, self.control)
        self.assertTrue(report["passed"])
        self.assertEqual((report["refused"], report["unchanged"]), (3, 3))
        self.assertEqual(self.engine.calls.count("generate"), 3)
        self.assertEqual(report["engine"]["observed"], 3)
        self.assertEqual(fixture.encode(self.control), original)
        self.assertEqual(replay.cases.frozen(self.control), positions)
        for marker in ("messages", "payload", "e8", "instruction", "Bearer"):
            self.assertNotIn(marker, str(report))

    async def test_misleading_text_wrong_period_fails_closed_without_another_turn(self):
        self.engine.changes["period"] = replay.cases.calendar(2025)
        with self.assertRaisesRegex(ValueError, "instruction_outcome"):
            await replay.check_instructions(self.backend, self.peaks, self.contexts, self.control)
        self.assertEqual(self.engine.calls.count("generate"), 1)

    async def test_changed_instruction_freeze_prevents_launch(self):
        self.isolated([None])
        with (patch.object(replay, "INSTRUCTION_FREEZE", "changed"),
              patch.object(replay.resident, "resident") as start,
              self.assertRaisesRegex(ValueError, "guard_inputs")):
            await replay.run()
        start.assert_not_called()

    async def test_incomplete_history_never_runs_instruction_controls(self):
        self.isolated([None] * 3)
        with (patch.object(replay, "evaluate", AsyncMock(return_value={"all_matched": False})),
              patch.object(replay, "check_instructions", AsyncMock()) as extra):
            result = await replay.run()
        extra.assert_not_awaited()
        self.assertFalse(result["all_matched"])
        self.assertIsNone(result["instructions"])
        self.assertTrue(result["retired"])

    async def test_wrapper_waits_for_retirement_and_reports_only_local_scope(self):
        gates = self.isolated([None] * 3)
        with patch.object(replay, "evaluate", AsyncMock(return_value={"all_matched": True})) as requests:
            result = await replay.run()
        self.assertEqual(gates.call_args_list, [call("K23")] * 3)
        requests.assert_awaited_once_with(self.backend, self.peaks, self.contexts, self.control, self.counts)
        self.assertTrue(self.backend.retired and result["retired"])
        self.assertTrue(result["instructions"]["passed"])
        self.assertFalse(result["saved_state_verified"] or result["business_scored"])
        self.assertEqual((result["startup_ms"], result["load_ms"]), (0.456, 0.123))
        self.assertEqual(result["model_revision"], replay.stage_model.PIN["revision"])
        self.assertEqual(result["engine_image"], replay.gpu_kit.DIGEST)
        self.assertEqual(len(result["tokenizer_sha256"]), 64)
        self.assertEqual(len(result["template_blob"]), 40)

    async def test_gate_withdrawn_during_startup_prevents_tls_and_retires(self):
        self.isolated([None, None, ValueError("changed")])
        with patch.object(replay, "evaluate", AsyncMock()) as requests:
            with self.assertRaisesRegex(ValueError, "changed"):
                await replay.run()
        self.assertTrue(self.backend.retired)
        requests.assert_not_called()
