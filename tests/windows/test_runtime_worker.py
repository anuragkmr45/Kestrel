import asyncio
import io
from pathlib import Path
import tempfile
from time import monotonic_ns
from types import SimpleNamespace as Row
import unittest
from unittest.mock import AsyncMock, patch

from deploy.windows import development_cases, fixture, guest_memory, proposal, runtime_worker as worker
from tests.windows.test_guest_memory import summary


KEY = "b" * 32


class Counter:
    all_special_tokens = ()

    def encode(self, text, **kwargs):
        return [1] * (len(text) // 3 + 1)

    def apply_chat_template(self, messages, **kwargs):
        return [3, 4, 5]


def step(*, final=True, count=8, **kwargs):
    output = Row(index=0, token_ids=[1] * count, text="{}", finish_reason="stop" if final else None)
    metrics = Row(is_corrupted=False, num_preemptions=0, queued_ts=1.0, scheduled_ts=1.1,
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
            self.assertEqual(prompt, {"prompt_token_ids": [3, 4, 5]})
            self.assertEqual(settings, {"reasoning_ended": True})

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
