"""Offline K26 worker, envelope, ordered family and retirement guards. No private receipts."""
import asyncio
from contextlib import asynccontextmanager, nullcontext, redirect_stdout
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import tempfile
import runpy
import sys
from types import SimpleNamespace as Row
import warnings
import unittest
from unittest.mock import AsyncMock, patch

from deploy.windows import (challenger_profile as profile, challenger_trial as trial, context_limit, fixture,
                            metrics, period_cases, pilot_gates, positive_cases as cases, proposal,
                            resident, runtime_worker, worker_pipe)
from deploy.windows.admission import Uncertain
from tests.windows import test_positive_cases as synthetic
from tests.windows.test_model_service import Simulated
from tests.windows.test_period_cases import control
from tests.windows.test_resident import readiness


class Trial(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.raw = synthetic.expected(synthetic.data())
        self.control = control()
        pins = tuple(sha256(row + b"\n").hexdigest() for row in self.raw.splitlines())
        self.enterContext(patch.object(cases, "REQUESTS", sha256(self.raw).hexdigest()))
        self.enterContext(patch.object(profile, "INPUTS", pins))
        self.enterContext(patch.object(context_limit, "REQUEST_SHA256",
                                       sha256(fixture.encode(self.control) + b"\n").hexdigest()))
        self.controls = trial.aligned(self.raw)
        self.peaks = metrics.ResourcePeaks()
        self.observations = []
        self.sim = Simulated()
        self.worker = trial.Candidate(self.sim.process)
        self.mode = "ok"

        async def exchange(packet):
            op = packet["op"]
            if op == "k26":
                return readiness() | dict(model=profile.NAME, revision=profile.REVISION)
            if op == "health":
                return await self.sim.exchange(packet) | dict(revision=profile.REVISION)
            pos = self.sim.calls.count("generate")
            if op == "generate":
                year = cases.year(proposal.servable(packet["payload"])["request"])
                self.sim.changes.update(period=period_cases.calendar(4049 - year if self.mode == "wrong" else year))
            else:
                self.sim.changes.clear()
            result = await self.sim.exchange(packet)
            if op == "generate":
                result["stats"]["input_tokens"] = cases.RENDERED[pos] + int(self.mode == "count")
            if self.mode == "refused":
                result.pop("completion")
                result["status"] = "invalid_output"
            elif self.mode != "identity":
                result["completion"]["model"] = profile.NAME
            return result

        self.worker.exchange = exchange
        await self.worker.start()

    async def exercise(self):
        return await trial.evaluate(self.worker, self.peaks, self.raw, self.control, self.observations)

    async def test_separately_loaded_module_checks_the_same_concrete_worker(self):
        from deploy.windows import challenger_backend
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message=".*found in sys.modules.*", category=RuntimeWarning)
            snapshot = runpy.run_module(trial.__name__, run_name="isolated_entry")
        self.assertIs(snapshot["Candidate"], challenger_backend.Candidate)
        self.assertIs(type(self.worker), snapshot["Candidate"])
        report = await snapshot["evaluate"](self.worker, self.peaks, self.raw, self.control, self.observations)
        self.assertEqual(report["matched"], 10)
        foreign = worker_pipe.Backend(self.sim.process)
        with self.assertRaisesRegex(ValueError, "candidate_fresh"):
            await snapshot["evaluate"](foreign, self.peaks, self.raw, self.control, [])

    async def test_cli_entry_uses_the_actual_host_adapter_without_a_device(self):
        @asynccontextmanager
        async def service(watch, *, challenger):
            self.assertTrue(challenger)
            watch.worker = self.worker
            self.worker.startup_ns = 400_000
            try:
                yield self.worker
            finally:
                self.worker.withdraw()

        @asynccontextmanager
        async def monitor(**_):
            self.peaks.samples = 4
            yield self.peaks

        output = StringIO()

        def invoke():
            with (patch.object(sys, "argv", ["challenger_trial", "--compare"]),
                  patch.object(pilot_gates, "check"), patch.object(trial.runtime_log, "measure", return_value=nullcontext()),
                  patch.object(metrics, "monitor", monitor), patch.object(resident, "resident", service),
                  patch.object(cases, "read", return_value=self.raw),
                  patch.object(trial.qualification_case, "read", return_value=self.control),
                  redirect_stdout(output), warnings.catch_warnings()):
                warnings.filterwarnings("ignore", message=".*found in sys.modules.*", category=RuntimeWarning)
                runpy.run_module(trial.__name__, run_name="__main__")

        await asyncio.to_thread(invoke)
        result = json.loads(output.getvalue())
        self.assertTrue(result["retired"] and result["window"]["match"])
        self.assertEqual(result["model"], profile.NAME)
        self.assertEqual(result["matched"], 10)

    async def test_supervisor_preserves_results_after_retirement_and_holds_earlier_failure(self):
        @asynccontextmanager
        async def monitor(*, required, active):
            self.assertTrue(required)
            self.peaks.samples = 4
            yield self.peaks

        @asynccontextmanager
        async def service(watch, *, challenger):
            self.assertTrue(challenger)
            watch.worker = self.worker
            self.worker.startup_ns = 300_000
            try:
                yield self.worker
            finally:
                self.worker.withdraw()

        with (patch.object(pilot_gates, "check") as gate,
              patch.object(metrics, "monitor", monitor), patch.object(resident, "resident", service),
              patch.object(cases, "read", return_value=self.raw),
              patch.object(trial.qualification_case, "read", return_value=self.control)):
            partial = {}
            result = await trial.run(self.observations, partial)
            self.assertTrue(result["retired"] and self.worker.retired)
            self.assertEqual(result["matched"], 10)
            self.assertTrue(partial["boundary_attempted"])
            self.assertEqual(gate.call_count, 3)
            with patch.object(resident, "resident", side_effect=ValueError("media_mismatch")):
                failure = {}
                with self.assertRaisesRegex(ValueError, "media_mismatch"):
                    await trial.run([], failure)
                self.assertEqual(failure["omitted"], 10)
                self.assertFalse(failure["worker_ready"])

    async def test_exact_positions_and_separate_pressure(self):
        report = await self.exercise()
        self.assertEqual((report["accepted"], report["matched"], report["omitted"]), (10, 10, 0))
        self.assertEqual(report["model"], profile.NAME)
        self.assertEqual(report["window"]["input_tokens"], 6144)
        self.assertTrue(report["window"]["match"])
        self.assertEqual(report["family"]["observed"], 10)
        self.assertEqual(sum(r["input_tokens"] for r in report["positions"]), 4343)
        self.assertNotIn("p95", report["family"]["total_ms"])
        self.assertNotIn("request", str(report))
        with self.assertRaises(ValueError):
            await self.worker.compare(self.control, boundary=True)
        self.assertEqual(self.sim.calls.count("boundary"), 1)
        self.assertEqual(self.sim.calls.count("generate"), 10)

    async def test_frozen_projection_wrong_order_or_early_boundary_never_enters_the_pipe(self):
        for packet in (self.controls[1], self.controls[-1], self.control, self.controls[0] | {"max_tokens": 7}):
            with self.assertRaisesRegex(ValueError, "candidate_input"):
                await self.worker.compare(packet)
        with self.assertRaises(ValueError):
            await self.worker.compare(self.control, boundary=True)
        with self.assertRaises(ValueError):
            trial.aligned(self.raw + b" ")
        self.assertEqual(self.sim.calls, [])

    async def test_no_candidate_application_route(self):
        with self.assertRaises(fixture.Rejected):
            self.worker.prepare(self.controls[0])
        with self.assertRaises(fixture.Rejected):
            self.worker.dedicate(object())
        with self.assertRaises(fixture.Rejected):
            await self.worker.boundary(self.control)
        backend = worker_pipe.Backend(self.sim.process)
        backend.exchange = AsyncMock(return_value=readiness() | dict(model=profile.NAME, revision=profile.REVISION))
        with self.assertRaises(RuntimeError):
            await backend.start()
        self.assertTrue(backend.retired)

    async def test_do_not_accept_primary_reply_or_replay_uncertainty(self):
        self.mode = "identity"
        with self.assertRaises(Uncertain):
            await self.exercise()
        self.assertTrue(self.worker.retired)
        self.assertEqual(self.sim.calls.count("generate"), 1)
        self.assertEqual(self.observations, [])

    async def test_known_miss_preserves_attempt_and_denominator(self):
        self.mode = "wrong"
        report = await self.exercise()
        self.assertEqual((report["accepted"], report["matched"], report["omitted"]), (1, 0, 9))
        self.assertIsNone(report["window"])
        self.assertFalse(report["positions"][0]["match"])

    async def test_invalid_output_is_a_miss_not_a_repair(self):
        self.mode = "refused"
        report = await self.exercise()
        self.assertEqual((report["accepted"], report["matched"], report["omitted"]), (0, 0, 9))
        self.assertEqual(self.sim.calls.count("generate"), 1)
        self.assertFalse(report["positions"][0]["valid"])

    async def test_held_measurement_is_distinct_from_an_unattempted_suffix(self):
        self.mode = "identity"
        with self.assertRaises(Uncertain):
            await self.exercise()
        report = trial.stopped(self.worker, self.observations, self.peaks)
        self.assertEqual((report["held_positions"], report["omitted"], report["boundary_attempted"]), (1, 9, False))
        self.assertEqual((report["recorded_stats"], report["unavailable"]), (0, 1))
        self.assertNotIn("retired", report)
        self.assertNotIn("payload", str(report))
        self.assertEqual(trial.stopped(None, [], None)["omitted"], 10)
        with self.assertRaisesRegex(ValueError, "candidate_count"):
            trial.stopped(self.worker, [{}, {}], self.peaks)

    async def test_count_mismatch_and_pressure_hold(self):
        self.peaks.pressure = True
        with self.assertRaisesRegex(ValueError, "candidate_health"):
            await self.exercise()
        self.assertNotIn("generate", self.sim.calls)
        self.peaks.pressure = False
        self.mode = "count"
        with self.assertRaisesRegex(ValueError, "candidate_input_count") as held:
            await self.exercise()
        self.assertEqual(trial.hold_category(held.exception), "candidate_input_count")
        report = trial.stopped(self.worker, self.observations, self.peaks)
        self.assertEqual((report["recorded_stats"], report["unavailable"]), (1, 0))
        self.assertEqual(self.sim.calls.count("generate"), 1)

    def test_hold_category_cannot_export_worker_or_host_details(self):
        self.assertEqual(trial.hold_category(Uncertain("detail")), "uncertain_exchange")
        for reason in (ValueError("candidate_timing detail"), ValueError("candidate_timing", "detail"),
                       ValueError(["detail"]), OSError("candidate_timing")):
            self.assertEqual(trial.hold_category(reason), "unclassified")

    def test_only_selected_candidate_path_uses_k26(self):
        from deploy.windows import compose
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        work = root / "work"
        work.mkdir()
        other = root / profile.REVISION
        other.mkdir()
        (root / runtime_worker.PIN["revision"]).mkdir()
        self.assertEqual(compose.model_gate(other), "K26")
        with self.assertRaisesRegex(ValueError, "selected_snapshot"):
            compose.model_gate(work)
        with (patch.object(compose.kit, "require_local") as engine,
              patch.object(pilot_gates, "check") as gate):
            with self.assertRaisesRegex(ValueError, "selected_snapshot"):
                compose.Project(work, other)
            with self.assertRaisesRegex(ValueError, "selected_snapshot"):
                compose.Project(work, root / runtime_worker.PIN["revision"], challenger=True)
            gate.assert_called_once_with("K26")
            engine.assert_not_called()

    async def test_failed_gate_before_preflight_or_spawn(self):
        with (patch.object(pilot_gates, "check", side_effect=ValueError("withdrawn")) as gate,
              patch.object(resident, "preflight") as preflight, patch.object(asyncio, "create_subprocess_exec") as spawn,
              self.assertRaisesRegex(ValueError, "withdrawn")):
            async with resident.resident(Row(held=False, worker=None), challenger=True):
                self.fail()
        gate.assert_called_once_with("K26")
        preflight.assert_not_called()
        spawn.assert_not_called()

    async def test_guest_rejects_interrupt_and_duplicate_after_identifying_candidate(self):
        async def fake(key, packet, *, boundary):
            self.assertEqual(packet, self.controls[0])
            self.assertFalse(boundary)
            return dict(id=key, status="ok", completion=dict(model=proposal.MODEL))

        for wrong in ("interrupt", "generate", "boundary"):
            with self.subTest(wrong=wrong):
                guest = Row(generate=AsyncMock(side_effect=fake), interrupt=AsyncMock())
                reader, pipe = asyncio.StreamReader(), BytesIO()
                task = asyncio.create_task(runtime_worker.loop(guest, reader, pipe, trial=profile))
                first = dict(id="1" * 32, op="generate", payload=self.controls[0])
                reader.feed_data(fixture.encode(first) + b"\n")
                async with asyncio.timeout(2):
                    while not pipe.getvalue() and not task.done():
                        await asyncio.sleep(0)
                reader.feed_data(fixture.encode(first | dict(op=wrong)) + b"\n")
                with self.assertRaises(ValueError):
                    await task
                self.assertEqual(fixture.decode(pipe.getvalue())["completion"]["model"], profile.NAME)
                guest.generate.assert_awaited_once()
                guest.interrupt.assert_not_awaited()
