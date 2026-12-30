import asyncio
import io
from pathlib import Path
import tempfile
from time import monotonic_ns
from types import SimpleNamespace as Row
import unittest
from unittest.mock import AsyncMock, patch

from deploy.windows import (development_cases, fixture, guest_memory, proposal,
                            runtime_worker as worker, schema_probe, stream_probe)
from tests.windows.test_guest_memory import summary


KEY = "b" * 32


class Counter:
    all_special_tokens = ()
    all_special_ids = (8, 9)
    eos_token_id = 9

    def convert_ids_to_tokens(self, ids, *, skip_special_tokens):
        return ["piece" if item == 1 else None for item in ids]

    def decode(self, ids, **kwargs):
        return "{}" if ids == [1] * 8 else "invalid"

    def encode(self, text, **kwargs):
        return [1] * (len(text) // 3 + 1)

    def apply_chat_template(self, messages, **kwargs):
        return [3, 4, 5]


def step(*, final=True, count=8, **kwargs):
    output = Row(index=0, token_ids=[1] * count, text="{}", finish_reason="stop" if final else None)
    metrics = Row(is_corrupted=False, num_preemptions=0, num_generation_tokens=count,
                  queued_ts=1.0, scheduled_ts=1.1,
                  first_token_ts=1.2, last_token_ts=1.5)
    sample = dict(request_id=KEY, prompt_token_ids=[3, 4, 5], outputs=[output], finished=final, metrics=metrics)
    return Row(**{**sample, **kwargs})


async def sequence(*steps):
    for value in steps:
        yield value


class Engine:
    is_running = True
    unfinished = 0

    def __init__(self):
        self.abort = AsyncMock()
        self.check_health = AsyncMock()
        self.calls = []

    def get_num_unfinished_requests(self):
        return self.unfinished

    def generate(self, prompt, params, key, **opts):
        self.calls.append((prompt, key, opts))
        return sequence(step(final=False, count=2), step())


class WorkerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.engine = Engine()
        self.model = worker.Worker(self.engine, Counter(), Row(sample=summary))
        self.request = proposal.request(development_cases.exclusion())
        self.job = proposal.prepare(self.model.tokenizer, self.request)

    def test_host_or_missing_model_fails_before_import_or_lookup(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError):
                worker.args_for(Path(tmp))
        with self.assertRaises(RuntimeError):
            worker.load(Row(sample=summary))

    async def test_interruption_requires_explicit_eof_and_never_admits_another_frame(self):
        for extra in (False, True):
            reader, wire = asyncio.StreamReader(), io.BytesIO()
            reader.feed_data(fixture.encode(dict(id=KEY, op="interrupt", payload=self.request)) + b"\n")
            stub = Row(interrupt=AsyncMock(return_value=dict(id=KEY, status="interrupted")))
            async with asyncio.timeout(3):
                task = asyncio.create_task(worker.loop(stub, reader, wire))
                while not wire.getvalue() and not task.done():
                    await asyncio.sleep(.001)
                if extra:
                    reader.feed_data(fixture.encode(dict(id=KEY, op="health")) + b"\n")
                reader.feed_eof()
                if extra:
                    with self.assertRaisesRegex(RuntimeError, "unavailable"):
                        await task
                else:
                    await task
            self.assertEqual(fixture.decode(wire.getvalue()), dict(id=KEY, status="interrupted"))
            stub.interrupt.assert_awaited_once_with(KEY, self.request)

    async def test_interruption_must_observe_active_generation_and_confirm_cleanup(self):
        job = self.job
        job.ids[:] = [3] * 400
        value = step(count=1, final=False, prompt_token_ids=list(job.ids))
        for before, after in ((0, 0), (2, 0), (True, 0), (1, 1)):
            with (patch.object(worker.context_limit, "control"),
                  patch.object(proposal, "prepare", return_value=job),
                  patch.object(worker, "sampling", return_value=object()),
                  patch.object(self.engine, "get_num_unfinished_requests", side_effect=[0, before, after]),
                  patch.object(self.engine, "generate", return_value=sequence(value)),
                  self.assertRaisesRegex(RuntimeError, "unavailable")):
                await self.model.interrupt(KEY, self.request)

    async def test_interruption_only_closes_matching_inflight_annual_output(self):
        job = self.job
        job.ids[:] = [3] * 400
        call = step(count=1, final=False, prompt_token_ids=list(job.ids))
        closed = []

        async def streaming():
            self.engine.unfinished = 1
            try:
                yield call
                self.fail("must not consume a second output")
            finally:
                closed.append(True)
                self.engine.unfinished = 0

        with (patch.object(worker.context_limit, "control"),
              patch.object(proposal, "prepare", return_value=job),
              patch.object(worker, "sampling", return_value=object()),
              patch.object(self.engine, "generate", side_effect=lambda *a, **k: streaming())):
            reply = await self.model.interrupt(KEY, self.request)
            self.assertEqual(set(reply), {"id", "status", "input_tokens", "first_ns", "settled_ns"})
            self.assertEqual(reply["status"], "interrupted")
            self.assertEqual(reply["input_tokens"], 400)
            self.assertLessEqual(0, reply["first_ns"])
            self.assertLessEqual(reply["first_ns"], reply["settled_ns"])
            for attr, changed in (("finished", True), ("request_id", "c" * 32),
                                  ("prompt_token_ids", [4] * 400), ("outputs", [])):
                prior = getattr(call, attr)
                setattr(call, attr, changed)
                with self.assertRaisesRegex(RuntimeError, "unavailable"):
                    await self.model.interrupt(KEY, self.request)
                setattr(call, attr, prior)
            self.assertEqual(len(closed), 5)
            self.assertFalse(self.model.active)
        with self.assertRaises(fixture.Rejected):
            await self.model.interrupt(KEY, self.request)

    def test_stream_probe_refuses_mixed_modes_or_unexpected_evidence(self):
        with patch.object(schema_probe.gpu_kit, "inspect_local") as inspect:
            for field in ("paired", "limits", "history"):
                with self.assertRaisesRegex(ValueError, "single_check"):
                    schema_probe.run(stream=True, **{field: True})
            inspect.assert_not_called()
        known = dict(fixture_tokens=400, boundary_tokens=6144, completion_tokens=65,
                     valid=3, invalid=6, protocol_failures=4, cancelled=1,
                     processed=4, stopped_tokens=66, interrupted=1)
        self.assertEqual(stream_probe.report(known), known)
        for field in known:
            with self.assertRaisesRegex(ValueError, "stream_report"):
                stream_probe.report(known | {field: known[field] + 1})
        for bad in (known | {"cancelled": True}, known | {"extra": 1}, {}, []):
            with self.assertRaisesRegex(ValueError, "stream_report"):
                stream_probe.report(bad)

    async def test_full_prompt_count_and_guest_timings(self):
        stream = sequence(step(final=False, count=2), step())
        output, stats = await worker.collect(stream, self.job, KEY, monotonic_ns())
        self.assertEqual(output.finish_reason, "stop")
        self.assertEqual((stats["input_tokens"], stats["output_tokens"]), (3, 8))
        self.assertEqual(stats["prefill_ns"], 100_000_000)
        self.assertEqual(stats["engine_queue_ns"], 100_000_000)
        self.assertEqual(stats["decode_ns"], 300_000_000)
        self.assertGreaterEqual(stats["total_ns"], stats["first_ns"])
        self.assertIsNone(worker.delta_ns(float("nan"), 1))
        self.assertIsNone(worker.delta_ns(1, 2))
        for delta in (dict(first_ns=stats["total_ns"] + 1), dict(prefill_ns=0),
                      dict(total_ns=True), dict(prompt="hidden"), dict(output_tokens=2049)):
            with self.assertRaises((RuntimeError, fixture.Rejected)):
                worker.stats_valid({**stats, **delta})

    async def test_partial_extra_wrong_and_corrupt_results_never_released(self):
        faulty = step()
        faulty.metrics.is_corrupted = True
        for values in ((), (step(final=False),), (step(), step()), (step(request_id="wrong"),),
                       (step(prompt_token_ids=[8]),), (step(count=2049),), (step(count=0),),
                       (step(outputs=[]),), (step(final=False), step(count=1)), (faulty,)):
            with self.assertRaises(RuntimeError):
                await worker.collect(sequence(*values), self.job, KEY, monotonic_ns())
        unavailable = step(metrics=None)
        _, stats = await worker.collect(sequence(unavailable), self.job, KEY, monotonic_ns())
        self.assertIsNone(stats["prefill_ns"])
        self.assertIsNone(stats["decode_ns"])

    async def test_typed_engine_input_owns_no_reference_and_cumulative_tokens_cannot_change(self):
        request = worker.engine_input(self.job)
        self.assertEqual(request, {"type": "token", "prompt_token_ids": [3, 4, 5]})
        request["prompt_token_ids"].append(6)
        self.assertEqual(self.job.ids, [3, 4, 5])
        for field, value in (("token_ids", [2, 1, 1]), ("token_ids", [1, 1, False]),
                             ("token_ids", [1, 1, -1]), ("index", False)):
            final = step()
            setattr(final.outputs[0], field, value)
            with self.assertRaises(RuntimeError):
                await worker.collect(sequence(step(final=False, count=2), final), self.job, KEY, monotonic_ns())
        for field, value in (("is_corrupted", 0), ("num_preemptions", False), ("num_preemptions", -1),
                             ("num_generation_tokens", 7), ("num_generation_tokens", 8.0)):
            final = step()
            setattr(final.metrics, field, value)
            with self.assertRaises(RuntimeError):
                await worker.collect(sequence(final), self.job, KEY, monotonic_ns())
        with self.assertRaises(RuntimeError):
            await worker.collect(sequence(step(finished=1)), self.job, KEY, monotonic_ns())

    async def test_rejected_field_status_never_includes_model_values(self):
        good = dict(fixture.FIXTURES["fixture:t4"], dimensions=[], population="all_permitted", source=None)
        for change, expected in (
            ({"period": dict(good["period"], start="untrusted")}, "invalid_period_start"),
            ({"period": dict(good["period"], end_exclusive="untrusted")}, "invalid_period_end"),
            ({"top_n": 1}, "invalid_population"),
            ({"comparison": "prior_year"}, "invalid_comparison"),
            ({"extra": "untrusted"}, "invalid_shape"),
            ({}, "invalid_output"),
        ):
            label = worker.rejected_fields(fixture.encode(good | change).decode())
            self.assertEqual(label, expected)
            self.assertIn(label, worker.INVALID)
        self.assertEqual(worker.rejected_fields("incomplete"), "invalid_output")

    async def test_validated_success_and_hidden_errors(self):
        value = dict(fixture.FIXTURES["fixture:t4"], dimensions=[], population="all_permitted", source=None)
        with patch.object(worker, "sampling", return_value=object()), \
                patch.object(proposal, "validate_output", return_value=value) as validate:
            ok = await self.model.generate(KEY, self.request)
            self.assertEqual(proposal.verify(self.request, ok["completion"]), value)
            validate.side_effect = fixture.Rejected("hidden")
            bad = await self.model.generate(KEY, self.request)
            self.assertEqual(bad["status"], "invalid_output")
            self.assertNotIn("completion", bad)
            self.assertNotIn(b"hidden", fixture.encode(bad))
        for prompt, _, settings in self.engine.calls:
            self.assertEqual(prompt, {"type": "token", "prompt_token_ids": [3, 4, 5]})
            self.assertEqual(settings, {"reasoning_ended": True})

    async def test_final_frame_cannot_be_rewritten_by_stream_cleanup(self):
        final = step()

        async def mutated_after_yield():
            yield final
            final.outputs[0].text = "different"
            final.outputs[0].token_ids[:] = [8] * 8
            final.metrics.first_token_ts = 1.3

        output, stats = await worker.collect(mutated_after_yield(), self.job, KEY, monotonic_ns())
        self.assertEqual(output.text, "{}")
        self.assertEqual(list(output.token_ids), [1] * 8)
        self.assertEqual(stats["prefill_ns"], 100_000_000)
        self.assertNotIn(output.text, repr(output))

    async def test_received_corruption_and_numeric_substitution_cannot_be_repaired_by_cleanup(self):
        final = step()
        final.metrics.is_corrupted = True

        async def late_change():
            yield final
            final.metrics.is_corrupted = False

        for stream in (late_change(), sequence(step(prompt_token_ids=[3.0, 4, 5]))):
            with self.assertRaises(RuntimeError):
                await worker.collect(stream, self.job, KEY, monotonic_ns())

    async def test_worker_receives_an_explicit_matching_review_before_sending_the_frame(self):
        accepted = dict(fixture.FIXTURES["fixture:t4"], dimensions=[], population="all_permitted", source=None)
        for decision in (None, False, True, {}, {"disallowed": 1}, dict(accepted, metric="e2")):
            with (patch.object(worker, "sampling", return_value=object()),
                  patch.object(proposal, "validate_output", return_value=accepted),
                  patch.object(proposal, "verify", return_value=decision)):
                result = await self.model.generate(KEY, self.request)
            self.assertEqual(set(result), {"status", "id", "stats"})
            self.assertEqual(result["status"], "invalid_output")
            self.assertEqual(result["stats"]["output_tokens"], 8)

    async def test_worker_review_cannot_edit_admitted_request_or_reviewed_response(self):
        accepted = dict(fixture.FIXTURES["fixture:t4"], dimensions=[], population="all_permitted", source=None)
        original = proposal.verify

        def drift(payload, response):
            decision = original(payload, response)
            if field == "request":
                payload["temperature"] = False
            else:
                response["choices"][0]["index"] = False
            return decision

        for field in ("request", "response"):
            packet = proposal.request(development_cases.exclusion())
            with (patch.object(worker, "sampling", return_value=object()),
                  patch.object(proposal, "validate_output", return_value=accepted),
                  patch.object(proposal, "verify", side_effect=drift)):
                result = await self.model.generate(KEY, packet)
            self.assertEqual(result["status"], "invalid_output")
            self.assertNotIn("completion", result)

    async def test_contradictory_text_or_hidden_token_never_reaches_the_proposal_parser(self):
        for token_ids in ([1] * 7, [1] * 7 + [8], [1, 9, 1], [1, 2]):
            sample = step(count=len(token_ids))
            sample.outputs[0].token_ids = token_ids
            self.engine.generate = lambda *a, **kw: sequence(sample)
            with (patch.object(worker, "sampling", return_value=object()),
                  patch.object(proposal, "validate_output") as validate):
                reply = await self.model.generate(KEY, self.request)
            validate.assert_not_called()
            self.assertEqual(reply["status"], "invalid_output")
            self.assertNotIn("completion", reply)

    async def test_busy_invalid_or_unsupported_never_reaches_engine(self):
        bad = await self.model.generate(KEY, {})
        self.assertEqual(bad["status"], "invalid_input")
        unsupported = await self.model.generate(KEY, proposal.request(development_cases.context("lookup")))
        self.assertEqual(unsupported["status"], "unsupported")
        self.engine.unfinished = 1
        with self.assertRaises(RuntimeError):
            await self.model.generate(KEY, self.request)
        self.assertFalse(self.engine.calls)

    async def test_disconnect_requests_engine_abort_and_drops_output(self):
        started = asyncio.Event()
        command = {"op": "generate", "id": KEY, "payload": self.request}

        async def held(*args, **kwargs):
            started.set()
            await asyncio.Event().wait()
            yield step()

        self.engine.generate = held
        reader, writer = asyncio.StreamReader(), io.BytesIO()
        with patch.object(worker, "sampling", return_value=object()):
            pending = asyncio.create_task(worker.loop(self.model, reader, writer))
            reader.feed_data(fixture.encode(command) + b"\n")
            await asyncio.wait_for(started.wait(), 1)
            reader.feed_eof()
            await asyncio.wait_for(pending, 1)
        self.assertEqual(writer.getvalue(), b"")
        self.engine.abort.assert_awaited_once_with(KEY)
        self.assertFalse(self.model.active)

    async def test_guest_pressure_while_busy_aborts_generation_without_reply(self):
        reader, writer = asyncio.StreamReader(), io.BytesIO()
        budget = self.model.budget = guest_memory.Budget()
        issued = asyncio.Event()

        async def held(*args, **kwargs):
            issued.set()
            await asyncio.Event().wait()
            yield step()

        self.engine.generate = held
        command = {"op": "generate", "id": KEY, "payload": self.request}
        reader.feed_data(fixture.encode(command) + b"\n")
        with (patch.object(worker, "sampling", return_value=object()),
              patch.object(guest_memory, "read", side_effect=[(8000, 201, 200), (1000, 201, 200)])):
            async with asyncio.timeout(2):
                with self.assertRaises(ExceptionGroup) as failure:
                    await budget.supervise(lambda: worker.loop(self.model, reader, writer))
        self.assertTrue(issued.is_set())
        self.assertTrue(budget.failed)
        self.assertIsInstance(failure.exception.exceptions[0], ValueError)
        self.assertEqual(writer.getvalue(), b"")
        self.engine.abort.assert_awaited_once_with(KEY)
        self.assertFalse(self.model.active)

    async def test_first_observation_precedes_failure_and_never_contains_content(self):
        events = []

        async def lost():
            yield step(final=False, count=0)
            self.assertFalse(events)
            yield step(final=False, count=2)
            self.assertEqual(len(events), 1)
            yield step(final=False, count=4)
            raise RuntimeError("failed after progress")

        job = Row(ids=[3, 4, 5], output=16)
        with self.assertRaisesRegex(RuntimeError, "after progress"):
            await worker.collect(lost(), job, KEY, monotonic_ns(), on_first=events.append)
        self.assertEqual(len(events), 1)
        self.assertEqual(set(events[0]), {"id", "status", "input_tokens", "first_ns"})
        self.assertEqual(events[0]["id"], KEY)
        self.assertEqual((events[0]["status"], events[0]["input_tokens"]), ("first_token", 3))
        self.assertGreater(events[0]["first_ns"], 0)
        for bad in (step(request_id="other"), step(prompt_token_ids=[3., 4, 5])):
            with self.assertRaises(RuntimeError):
                await worker.collect(sequence(bad), job, KEY, monotonic_ns(), on_first=events.append)
        self.assertEqual(len(events), 1)

    async def test_observed_plan_sends_only_a_fixed_frame_before_the_matched_terminal(self):
        reader, wire = asyncio.StreamReader(), io.BytesIO()
        reader.feed_data(fixture.encode(dict(id=KEY, op="observed_plan", payload=self.request)) + b"\n")
        release = asyncio.Event()

        async def generate(key, payload, *, dynamic, on_first):
            self.assertTrue(dynamic)
            self.assertEqual(key, KEY)
            self.assertEqual(payload, self.request)
            on_first(dict(status="first_token", id=key, input_tokens=3, first_ns=4))
            await release.wait()
            return dict(status="ok", id=key)

        async with asyncio.timeout(3):
            task = asyncio.create_task(worker.loop(Row(generate=generate), reader, wire, dynamic=True))
            while not wire.getvalue() and not task.done():
                await asyncio.sleep(0)
            self.assertEqual(fixture.decode(wire.getvalue()),
                             dict(status="first_token", id=KEY, input_tokens=3, first_ns=4))
            release.set()
            while wire.getvalue().count(b"\n") < 2 and not task.done():
                await asyncio.sleep(0)
            reader.feed_eof()
            await task
        self.assertEqual(fixture.decode(wire.getvalue().splitlines()[1]), dict(status="ok", id=KEY))

    async def test_control_frames_are_bounded_and_single_use(self):
        reader, writer = asyncio.StreamReader(), io.BytesIO()
        reader.feed_data(fixture.encode({"op": "health", "id": KEY}) + b"\n")
        reader.feed_eof()
        await worker.loop(self.model, reader, writer)
        self.assertEqual(fixture.decode(writer.getvalue()),
                         {"id": KEY, "status": "ready", "revision": worker.PIN["revision"], "memory": summary()})
        with self.assertRaises(RuntimeError):
            worker.send(io.BytesIO(), {"unsafe": "X" * worker.OUT_CAP})
        for op in ({"op": "unknown", "id": KEY}, {"op": "health", "id": "invalid"},
                   {"op": "health", "id": KEY, "extra": False}):
            reader = asyncio.StreamReader()
            reader.feed_data(fixture.encode(op) + b"\n")
            reader.feed_eof()
            with self.assertRaises(RuntimeError):
                await worker.loop(self.model, reader, io.BytesIO())
