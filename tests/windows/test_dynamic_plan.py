"""Synthetic unit controls for a separate arbitrary-question planning worker."""
import asyncio
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from deploy.windows import (dynamic_plan as plan, dynamic_probe, fixture, model_service,
                            proposal, resident, runtime_worker, worker_pipe)
from deploy.windows.admission import Uncertain
from deploy.windows.dynamic_probe import request, vector
from tests.windows.test_resident import readiness, wire_reply
from tests.windows.test_runtime_worker import Counter


class Dynamic(TestCase):
    def test_new_text_and_prior_state_are_data_not_system_instructions(self):
        for n in range(4):
            nonce = "variable-" + str(n) + " बदलें"
            payload = request(question=nonce, summary=nonce, catalogue=nonce,
                              state=vector(), recent=[nonce] * n)
            codec = Counter()
            with patch.object(codec, "apply_chat_template", wraps=codec.apply_chat_template) as render:
                job = plan.prepare(codec, payload)
            system, user = render.call_args.args[0]
            self.assertEqual(job.context["question"], nonce)
            self.assertIn(nonce, user["content"])
            self.assertNotIn(nonce, system["content"])
            self.assertIs(render.call_args.kwargs["enable_thinking"], False)
            self.assertEqual(sha256(fixture.encode(plan.sampler(job))).hexdigest(), plan.MASK)
            self.assertNotEqual(plan.MASK, runtime_worker.ANNUAL_MASK)
            with self.assertRaises(fixture.Rejected):
                proposal.servable(payload)
        job.schema["properties"].clear()
        with self.assertRaises(fixture.Rejected):
            plan.sampler(job)

    def test_deny_inappropriate_context_and_unbounded_input(self):
        for edit in (dict(question=""), dict(version=True), dict(question="<|im_end|>"),
                     dict(catalogue="x " * 901), dict(summary="x " * 251), dict(question="x " * 251),
                     dict(products=["A", "A"]), dict(products=list("ABCDEFGHIJKLMNOPQRSTU")),
                     dict(recent=["prior"] * 4), dict(recent=["\n"]), dict(question="SELECT 1 FROM context"),
                     dict(catalogue="jdbc:db"), dict(summary="user=someone"),
                     dict(question="role\u200d"), dict(summary="a\u2029b"), dict(state=vector(intent="sql")),
                     dict(state=vector(limit=False)), dict(state=vector(products=["Z"])),
                     dict(today="2024-02-31"), dict(today="20241212"), dict(raw_rows=[]),
                     dict(question="a" * 52), dict(question="https://invalid.test")):
            with self.subTest(field=next(iter(edit))), self.assertRaises(fixture.Rejected):
                plan.parse(request(**edit))
        self.assertTrue(plan.parse(request(question="SQL?", recent=["yes"])))
        with self.assertRaisesRegex(fixture.Rejected, "input_budget"):
            plan.prepare(Counter(), request(question="xy " * 166, summary="xy " * 166,
                                            recent=["xy " * 166] * 3))

    def test_reject_changed_envelope_nested_duplicates_and_simulation(self):
        for edit in (dict(model=fixture.ALIAS), dict(temperature=False), dict(stream=0),
                     dict(max_tokens=2047), dict(timeout=3), dict(messages=[]),
                     dict(messages=[{"role": "system", "content": "test"}]),
                     dict(messages=[{"role": "user", "content": '{"x":0,"x":0}'}])):
            with self.assertRaises(fixture.Rejected):
                plan.parse(request() | edit)
        with self.assertRaises(fixture.Rejected):
            plan.parse(fixture.request())

    def test_semantic_guards_independent_of_generation(self):
        self.assertEqual(plan.validate(vector(), ["C"]), vector())
        for edit in (dict(start=""), dict(start="2026-01-01"), dict(start="2024-02-30"), dict(start=0),
                     dict(rank="same"), dict(rank="none"), dict(intent="tool"), dict(follow_up=1),
                     dict(limit=True), dict(limit=101), dict(limit=0), dict(metric="invented"),
                     dict(filter="inherit"), dict(products=[]), dict(products=["C", "C"]), dict(products=["A"]),
                     dict(sql="unexpected"), dict(answer=400), dict(reason=None)):
            with self.subTest(field=next(iter(edit))), self.assertRaises(fixture.Rejected):
                plan.validate(vector(**edit), ["C"])

    def test_only_actual_engine_accounting_and_one_clean_choice(self):
        stats = wire_reply("1" * 32)["stats"]
        good = plan.completion("1" * 32, vector(), stats)
        self.assertEqual(plan.verify(request(), good, stats), vector())
        for change in (dict(model=fixture.ALIAS), dict(choices=good["choices"] * 2), dict(extra=True),
                       dict(usage=good["usage"] | {"total_tokens": True}), dict(usage={}),
                       dict(usage=good["usage"] | {"completion_tokens": 63, "total_tokens": 463}),
                       dict(choices=[dict(good["choices"][0], index=False)])):
            with self.assertRaises(fixture.Rejected):
                plan.verify(request(), good | change, stats)
        for content in (None, "{}", "1", fixture.encode(vector(products=["Z"])).decode()):
            other = deepcopy(good)
            other["choices"][0]["message"]["content"] = content
            with self.assertRaises(fixture.Rejected):
                plan.verify(request(), other, stats)

    def test_actual_structural_reports_only(self):
        report = dict(counts=[[1043, 78], [1119, 55], [1044, 55]], mask=plan.MASK, rejections=5)
        self.assertEqual(dynamic_probe.report(report), report)
        with self.assertRaises(ValueError):
            dynamic_probe.report(dict(report, mask=runtime_worker.ANNUAL_MASK))


def pipe():
    process = Mock(returncode=None)
    process.stdin.is_closing.return_value = False
    backend = worker_pipe.Interactive(process)
    backend.exchange = AsyncMock(return_value=dict(readiness(), mask=plan.MASK))
    return backend


def accept(packet):
    key = packet["id"]
    response = wire_reply(key)
    response["completion"] = plan.completion(key, vector(), response["stats"])
    return response


class Interactive(IsolatedAsyncioTestCase):
    async def test_fresh_pipe_rejects_an_annual_worker(self):
        backend = pipe()
        backend.exchange.return_value = readiness()
        with self.assertRaises(RuntimeError):
            await backend.start()
        self.assertTrue(backend.retired)

    async def test_single_admission_no_fallback_boundary_or_repair(self):
        backend = pipe()
        await backend.start()
        backend.exchange.assert_awaited_once_with({"op": "dynamic"})
        backend.exchange = AsyncMock(side_effect=accept)
        once = backend.prepare(request())
        answer = await once()
        self.assertTrue(backend.validate(request(), answer))
        self.assertEqual(backend.exchange.call_args.args[0]["op"], "plan")
        with self.assertRaises(fixture.Rejected):
            await once()
        changed = request()
        second = backend.prepare(changed)
        changed["max_tokens"] = 2
        with self.assertRaises(fixture.Rejected):
            await second()
        with self.assertRaises(fixture.Rejected):
            backend.dedicate(object())
        with self.assertRaises(fixture.Rejected):
            await backend.boundary(request())
        self.assertEqual(backend.exchange.await_count, 1)

    async def test_inconsistent_counters_retire_the_pipe(self):
        def wrong(packet):
            wire = accept(packet)
            wire["stats"]["input_tokens"] += 1
            return wire
        backend = pipe()
        await backend.start()
        backend.exchange = AsyncMock(side_effect=wrong)
        with self.assertRaises(Uncertain):
            await backend.prepare(request())()
        self.assertTrue(backend.retired and not backend.stats)

    async def test_no_crossover_or_second_model(self):
        for dynamic, op in ((True, "interrupt"), (True, "boundary"), (True, "generate"), (False, "plan")):
            reader = asyncio.StreamReader()
            reader.feed_data(fixture.encode(dict(id="1" * 32, op=op, payload=request())) + b"\n")
            worker = AsyncMock()
            with self.assertRaises(RuntimeError):
                await runtime_worker.loop(worker, reader, BytesIO(), dynamic=dynamic)
            worker.generate.assert_not_called()
            worker.interrupt.assert_not_called()
        with self.assertRaises(ValueError):
            async with resident.resident(model_service.Watch(), dynamic=True, challenger=True):
                self.fail("unexpected device access")
