"""Synthetic unit controls for a separate arbitrary-question planning worker."""
import asyncio
from copy import deepcopy
from io import BytesIO
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from deploy.windows import (dynamic_plan as plan, dynamic_probe, fixture, model_service,
                            proposal, resident, runtime_worker, worker_pipe)
from deploy.windows.admission import Uncertain
from deploy.windows.dynamic_probe import metadata, request, vector
from tests.windows.test_resident import readiness, wire_reply
from tests.windows.test_runtime_worker import Counter, Engine, step


class Dynamic(TestCase):
    def test_new_text_and_prior_state_are_data_not_system_instructions(self):
        for n in range(4):
            nonce = "variable-" + str(n) + " बदलें"
            tables = [dict(metadata()["tables"][0], description=nonce)]
            payload = request(question=nonce, summary=nonce, tables=tables, state=vector(), recent=[nonce] * n)
            codec = Counter()
            with patch.object(codec, "apply_chat_template", wraps=codec.apply_chat_template) as render:
                job = plan.prepare(codec, payload)
            system, user = render.call_args.args[0]
            self.assertEqual(job.context["question"], nonce)
            self.assertIn(nonce, user["content"])
            self.assertNotIn(nonce, system["content"])
            self.assertIs(render.call_args.kwargs["enable_thinking"], False)
            self.assertEqual(plan.sampler(job), plan.grammar(job.context))
            self.assertEqual(plan.policy_digest(), plan.MASK)
            self.assertNotEqual(plan.MASK, runtime_worker.ANNUAL_MASK)
            with self.assertRaises(fixture.Rejected):
                proposal.servable(payload)
        job.schema.clear()
        with self.assertRaises(fixture.Rejected):
            plan.sampler(job)

    def test_deny_inappropriate_context_and_unbounded_input(self):
        for edit in (dict(question=""), dict(version=True), dict(question="<|im_end|>"),
                     dict(catalogue="x " * 901), dict(summary="x " * 251), dict(question="x " * 251),
                     dict(values=[1]), dict(columns=[None] * 33),
                     dict(recent=["prior"] * 4), dict(recent=["\n"]), dict(question="SELECT 1 FROM context"),
                     dict(catalogue="jdbc:db"), dict(summary="user=someone"),
                     dict(question="role\u200d"), dict(summary="a\u2029b"), dict(state=vector(intent="sql")),
                     dict(state=vector(limit=False)), dict(state=vector(dimensions=["c44"])),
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
        scope = plan.Scope(metadata())
        self.assertEqual(plan.validate(vector(), scope), vector())
        for edit in (dict(start=""), dict(start="2031-01-01"), dict(start="2024-02-30"), dict(start=0),
                     dict(rank="same"), dict(rank="none"), dict(intent="tool"), dict(follow_up=1),
                     dict(limit=True), dict(limit=101), dict(limit=0), dict(measures=[dict(ref="m2", aggregate="metric")]),
                     dict(edit="inherit"), dict(filters=[]), dict(dimensions=["c3", "c3"]), dict(date="c3"),
                     dict(sql="unexpected"), dict(answer=400), dict(reason=None)):
            with self.subTest(field=next(iter(edit))), self.assertRaises(fixture.Rejected):
                plan.validate(vector(**edit), scope)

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
        for content in (None, "{}", "1", fixture.encode(vector(date="c4")).decode()):
            other = deepcopy(good)
            other["choices"][0]["message"]["content"] = content
            with self.assertRaises(fixture.Rejected):
                plan.verify(request(), other, stats)

    def test_actual_structural_reports_only(self):
        report = dict(counts=[[1100, 120], [1001, 87], [967, 125], [1090, 72], [968, 72]],
                      mask=plan.MASK, rejections=5)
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


class ScopeTests(TestCase):
    def test_generation_order_and_public_plan_have_identical_fields(self):
        self.assertEqual(tuple(plan.DEFAULTS), plan.ORDER)
        self.assertCountEqual(plan.DECODE_ORDER, plan.ORDER)
        self.assertLess(plan.DECODE_ORDER.index("filters"), plan.DECODE_ORDER.index("dimensions"))
        for state in (None, vector()):
            spec = plan.grammar(metadata() | {"state": state})
            for alternative in spec["anyOf"]:
                self.assertEqual(tuple(alternative["properties"]), plan.DECODE_ORDER)
                self.assertEqual(tuple(alternative["required"]), plan.DECODE_ORDER)

    def test_grants_and_roles_are_request_scoped(self):
        data = metadata()
        for edit in (dict(columns=[]), dict(metrics=[dict(data["metrics"][0], dimensions=["c1"])]),
                     dict(columns=[data["columns"][0]] * 2), dict(values=[dict(data["values"][0], column="c1")]),
                     dict(links=[dict(id="j1", left="c1", right="c2", kind="many_one")]),
                     dict(capabilities=["query", "arbitrary"]), dict(snapshot="bad id"), dict(locale=""),
                     dict(timezone=".."), dict(budget={"input": 4096, "output": 2048, "rows": 101}),
                     dict(tables=[dict(data["tables"][0], description="role\\n<|system|>")])):
            with self.subTest(field=next(iter(edit))), self.assertRaises(fixture.Rejected):
                plan.parse(request(**edit))
        for change in (dict(type="text"), dict(aggregates=["avg", "avg"]), dict(roles=["date"]),
                       dict(description="select 1 from unsafe"), dict(table="t9")):
            changed = metadata()
            changed["columns"][1].update(change)
            with self.assertRaises(fixture.Rejected):
                plan.parse(request(**changed))
        minimal = metadata() | dict(tables=[], columns=[], metrics=[], links=[], values=[], capabilities=["schema"])
        scope = plan.Scope(plan.parse(request(**minimal)))
        missing = plan.DEFAULTS | dict(intent="unsupported", reason="unavailable")
        self.assertEqual(plan.validate(missing, scope), missing)
        with self.assertRaises(fixture.Rejected):
            plan.validate(vector(), scope)

    def test_aliases_not_names_or_business_fields_in_grammar(self):
        before = metadata()
        after = metadata()
        after["tables"][0].update(name="new_view", description="غير معروف", kind="view")
        after["columns"][1].update(unit="kg", name="mass")
        after["metrics"][0].update(name="mean mass", unit="kg")
        self.assertEqual(plan.grammar(before), plan.grammar(after))
        after["metrics"] = []
        self.assertNotEqual(plan.grammar(before), plan.grammar(after))
        self.assertNotIn('"m1"', fixture.encode(plan.grammar(after)).decode())
        with self.assertRaises(fixture.Rejected):
            plan.validate(vector(), plan.Scope(after))
        plan.validate(vector(measures=[dict(ref="c2", aggregate="avg")]), plan.Scope(after))
        with self.assertRaises(fixture.Rejected):
            plan.validate(vector(measures=[dict(ref="c2", aggregate="sum")]), plan.Scope(after))

    def test_directed_joins_and_nonadditive_columns(self):
        data = metadata()
        data["tables"].append(dict(id="t2", name="stations", description="", kind="view"))
        data["columns"].append(dict(data["columns"][2], id="c4", table="t2"))
        data["metrics"][0]["dimensions"].append("c4")
        data["links"] = [dict(id="j1", left="c3", right="c4", kind="many_one")]
        scope = plan.Scope(plan.parse(request(**data)))
        joined = vector(dimensions=["c4"], links=["j1"])
        variants = [v["properties"] for v in plan.grammar(data)["anyOf"]
                    if v["properties"]["intent"] == {"enum": ["query"]}]
        remote = [v for v in variants if v["source"] == {"enum": ["t1"]}
                  and "c4" in v["dimensions"].get("items", {}).get("enum", [])]
        self.assertTrue(remote)
        self.assertTrue(all(v["links"] == {"const": ["j1"]} for v in remote))
        self.assertTrue(all(b'"m1"' not in fixture.encode(v["measures"])
                            for v in variants if v["source"] == {"enum": ["t2"]}))
        changed = deepcopy(data)
        changed["columns"][-1]["type"] = "integer"
        with self.assertRaises(fixture.Rejected):
            plan.Scope(changed)
        self.assertEqual(plan.validate(joined, scope), joined)
        for other in (dict(links=[]), dict(links=["j1", "j1"]), dict(source="t2"),
                      dict(measures=[{"ref": "c4", "aggregate": "count_distinct"}])):
            with self.assertRaises(fixture.Rejected):
                plan.validate(joined | other, scope)
        with self.assertRaises(fixture.Rejected):
            plan.Scope(data | {"links": [dict(data["links"][0], kind="many_many")]})
        with self.assertRaises(fixture.Rejected):
            plan.validate(joined, plan.Scope(data | {"capabilities": ["query", "group"]}))

    def test_smaller_authorized_budgets_cannot_be_overridden(self):
        budget = dict(input=1024, output=64, rows=2)
        data = metadata() | dict(budget=budget)
        with self.assertRaises(fixture.Rejected):
            plan.validate(vector(), plan.Scope(data))
        with self.assertRaisesRegex(fixture.Rejected, "input_budget"):
            plan.prepare(Counter(), request(budget=dict(budget, input=2)))
        stats = wire_reply("1" * 32)["stats"]
        reply = plan.completion("1" * 32, vector(limit=2), stats)
        with self.assertRaises(fixture.Rejected):
            plan.verify(request(**data), reply, stats)
        for field, value in (("input", 6145), ("rows", 101), ("rows", True), ("output", 2049)):
            with self.assertRaises(fixture.Rejected):
                plan.parse(request(budget=budget | {field: value}))

    def test_live_metadata_changes_invalidate_a_previous_plan_before_model_execution(self):
        # Mac supplies a fresh snapshot and rebinds or drops state. A removed or revoked leaf must
        # never be kept solely because an earlier query used it.
        original = vector()
        before = metadata() | dict(state=original)
        plan.parse(request(**before))
        for key in ("tables", "columns", "metrics", "values"):
            after = dict(before, snapshot="revoked") | {key: []}
            with self.assertRaises(fixture.Rejected):
                plan.parse(request(**after))
        after = metadata() | dict(snapshot="expanded", state=original)
        after["tables"].append(dict(id="t2", name="new_domain.report", description="new measurement", kind="view"))
        after["columns"].append(dict(id="c4", table="t2", name="rate", description="", type="number",
                                     roles=[], aggregates=["median"], unit="kW"))
        fresh = vector(source="t2", measures=[dict(ref="c4", aggregate="median")], dimensions=[], date="",
                       grain="none", start="", end_exclusive="", edit="inherit", filters=[],
                       rank="none", limit=0, comparison="none", order="auto")
        plan.validate(fresh, plan.Scope(plan.parse(request(**after))))
        with self.assertRaises(fixture.Rejected):
            plan.validate(fresh, plan.Scope(before))
        with self.assertRaises(fixture.Rejected):
            plan.validate(fresh | dict(follow_up=True), plan.Scope(after))

    def test_null_filter_and_filter_candidate_are_typed(self):
        scope = plan.Scope(metadata())
        for op, value in (("is_null", ""), ("not_null", "")):
            plan.validate(vector(filters=[dict(column="c2", op=op, value=value)]), scope)
        for op, value in (("is_null", "v1"), ("eq", "v1"), ("between", ""), ("gt", "1"), ("eq", "")):
            with self.assertRaises(fixture.Rejected):
                plan.validate(vector(filters=[dict(column="c2", op=op, value=value)]), scope)

    def test_principal_and_snapshot_do_not_enter_the_rendered_prompt(self):
        context = request(snapshot="unrelated-registry-version", summary="agency-note")
        codec = Counter()
        with patch.object(codec, "apply_chat_template", wraps=codec.apply_chat_template) as render:
            plan.prepare(codec, context)
        system, user = render.call_args.args[0]
        self.assertNotIn("unrelated-registry-version", system["content"] + user["content"])
        self.assertNotIn("agency-note", system["content"])
        self.assertIn("agency-note", user["content"])
        for key in ("principal", "records", "entitlements", "grant", "rows", "sql", "raw"):
            with self.assertRaises(fixture.Rejected):
                plan.parse(request(**{key: []}))

    def test_no_full_schema_can_enter_the_worker(self):
        for kind, cap in (("tables", 6), ("columns", 32), ("metrics", 8), ("values", 20), ("links", 8)):
            with self.assertRaises(fixture.Rejected):
                plan.parse(request(**{kind: [None] * (cap + 1)}))
        packet = request()
        packet["messages"][0]["content"] = "x" * 24001
        with self.assertRaisesRegex(fixture.Rejected, "input_budget"):
            plan.parse(packet)

    def test_neutral_plans_and_half_open_calendar(self):
        for year in (1987, 2000, 2041):
            result = plan.calendar(f"{year}-06-30")
            self.assertEqual(result["last_year"], [f"{year - 1}-01-01", f"{year}-01-01"])
        scope = plan.Scope(metadata())
        neutral = plan.DEFAULTS | dict(intent="schema", reason="relationships")
        plan.validate(neutral, scope)
        for bad in (dict(measures=vector()["measures"]), dict(follow_up=True),
                    dict(intent="visualize"), dict(dimensions=["c3"])):
            with self.assertRaises(fixture.Rejected):
                plan.validate(neutral | bad, scope)
        for bad in (dict(follow_up=True), dict(reason="metric")):
            with self.assertRaises(fixture.Rejected):
                plan.validate(vector(**bad), scope)

    def test_dense_scope_cannot_expand_the_grammar_without_a_bound(self):
        from deploy.windows import dynamic_budget
        data = dynamic_budget.projection(100)
        data["links"] = [dict(id="j" + str(i + 1), left="c2", right="c5" if i % 2 else "c9",
                              kind="many_one") for i in range(8)]
        scope = plan.Scope(data)
        self.assertEqual(len(plan.projections(scope)), len(scope.tables))
        self.assertLessEqual(len(plan.grammar(data)["anyOf"]), 40)
        with self.assertRaisesRegex(fixture.Rejected, "invalid_plan_link"):
            plan.validate(data["state"] | dict(links=["j2", "j4"]), scope)

    def test_contact_details_and_cross_table_metric_dates_are_rejected(self):
        from deploy.windows import dynamic_budget
        for text in ("somebody" + "@" + "example.test", ".".join(["203", "0", "113", "5"])):
            with self.assertRaises(fixture.Rejected):
                plan.parse(request(question=text))
        data = dynamic_budget.projection(10)
        data["metrics"][0]["date"] = "c7"
        with self.assertRaises(fixture.Rejected):
            plan.parse(request(**data))

    def test_no_incompatible_state_carryover(self):
        ctx = plan.parse(request(state=vector()))
        inherited = vector(source="", measures=[], follow_up=True, rank="same", limit=0, edit="inherit", filters=[])
        plan.validate(inherited, plan.Scope(ctx))
        for bad in (dict(source="t2"), dict(filters=[{"column": "c2", "op": "eq", "value": "v1"}])):
            with self.assertRaises(fixture.Rejected):
                plan.validate(inherited | bad, plan.Scope(ctx))
        with self.assertRaises(fixture.Rejected):
            plan.validate(inherited, plan.Scope(metadata()))


class Interactive(IsolatedAsyncioTestCase):
    async def test_fresh_pipe_rejects_an_annual_worker(self):
        backend = pipe()
        backend.exchange.return_value = readiness()
        with self.assertRaises(RuntimeError):
            await backend.start()
        self.assertTrue(backend.retired)

    async def test_dynamic_diagnostics_are_private_bounded_and_scope_specific(self):
        for category in runtime_worker.PLAN_ERRORS:
            self.assertNotIn(category, worker_pipe.Backend.refusals)
            backend = pipe()
            await backend.start()

            async def refuse(packet):
                data = accept(packet)
                data.pop("completion")
                return data | {"status": category}

            backend.exchange = AsyncMock(side_effect=refuse)
            with self.assertRaises(fixture.Rejected) as held:
                await backend.prepare(request())()
            self.assertEqual((held.exception.code, held.exception.status), ("unavailable", 503))
            self.assertEqual(backend.last_refusal, category)
            self.assertFalse(backend.stats[-1]["valid"])
            self.assertEqual(backend.exchange.await_count, 1)

    async def observed(self, *, first=None, final=None, fail=False):
        backend = pipe()
        await backend.start()
        events = []

        def observe(**values):
            events.append(values)
            if fail:
                raise OSError("evidence_failure")

        def respond(data):
            reply = accept(data)
            self.assertEqual(data["op"], "observed_plan")
            msg = dict(id=data["id"], status="first_token", input_tokens=400, first_ns=10)
            backend.receive = AsyncMock(return_value=reply if final is None else final(reply, msg))
            return msg if first is None else first(reply, msg)

        backend.exchange = AsyncMock(side_effect=respond)
        return backend, events, backend.prepare(request(), on_first=observe)

    async def test_streaming_dispatch_holds_the_private_pipe_until_interruption(self):
        # Connect both production frame readers. Only the scheduler and SDK are synthetic.
        inbound, outbound = asyncio.StreamReader(), asyncio.StreamReader()
        process, wire = Mock(returncode=None), Mock()
        process.stdin.is_closing.return_value = False
        process.stdin.drain = AsyncMock()
        process.stdin.write.side_effect = inbound.feed_data
        process.stdin.close.side_effect = inbound.feed_eof
        process.stdout = outbound
        wire.write.side_effect = outbound.feed_data
        outbound.feed_data(fixture.encode(dict(readiness(), mask=plan.MASK)) + b"\n")
        host = worker_pipe.Interactive(process)
        await host.start()
        # The entry point consumes the initial start command before loop().
        self.assertEqual(fixture.decode(await inbound.readline()), {"op": "dynamic"})
        engine = Engine()
        worker = runtime_worker.Worker(engine, Counter(), Mock())
        first = asyncio.Event()
        progress = []

        def observe(**fields):
            progress.append(fields)
            first.set()

        async def blocked(prompt, params, key, **kwargs):
            yield step(request_id=key, final=False, count=2)
            await asyncio.Event().wait()

        engine.generate = blocked
        with patch.object(runtime_worker, "sampling", return_value=object()):
            async with asyncio.timeout(4):
                device = asyncio.create_task(runtime_worker.loop(worker, inbound, wire, dynamic=True))
                action = host.prepare(request(), on_first=observe)
                call = asyncio.create_task(action())
                try:
                    await first.wait()
                    self.assertTrue(host.lock.locked() and host.generating and worker.active)
                    self.assertEqual(progress[0]["input_tokens"], 3)
                    self.assertFalse(call.done() or host.stats)
                    with self.assertRaises(fixture.Rejected):
                        await action()
                finally:
                    call.cancel()
                    await asyncio.gather(call, return_exceptions=True)
                    await device
                self.assertIsInstance(call.exception(), Uncertain)
        self.assertTrue(host.retired and not worker.active)
        self.assertEqual(len(progress), 1)
        engine.abort.assert_awaited_once()
        self.assertEqual(wire.write.call_count, 1)

    async def test_progress_is_single_fixed_and_reconciled_with_the_measured_answer(self):
        backend, events, once = await self.observed()
        result = await once()
        self.assertTrue(backend.validate(request(), result))
        self.assertEqual(events, [dict(input_tokens=400, first_ns=10)])
        with self.assertRaises(fixture.Rejected):
            await once()
        self.assertEqual(backend.exchange.await_count, 1)
        self.assertEqual(backend.receive.await_count, 1)

    async def test_unmatched_progress_is_never_evidence_and_never_retried(self):
        for update in (dict(id="0" * 32), dict(first_ns=False), dict(first_ns=0), dict(input_tokens=10000),
                       dict(status="unrecognized"), dict(extra=1), dict(input_tokens=1.0), None):
            backend, events, once = await self.observed(
                first=lambda reply, msg: msg | update if update else reply)
            with self.assertRaises(Uncertain):
                await once()
            self.assertFalse(events or backend.stats)
            self.assertTrue(backend.retired)
            self.assertEqual(backend.exchange.await_count, 1)

    async def test_lost_or_changed_terminal_preserves_only_first_observation(self):
        for final in (lambda r, m: m, lambda r, m: {},
                      lambda r, m: dict(id=r["id"], status="invalid_input"),
                      lambda r, m: r | {"stats": r["stats"] | {"first_ns": 11}},
                      lambda r, m: r | {"stats": r["stats"] | {"input_tokens": 401}}):
            backend, events, once = await self.observed(final=final)
            with self.assertRaises(Uncertain):
                await once()
            self.assertTrue(backend.retired and not backend.stats)
            self.assertEqual(events, [dict(input_tokens=400, first_ns=10)])
            with self.assertRaises(fixture.Rejected):
                await once()
            self.assertEqual(backend.exchange.await_count, 1)
        backend, _, once = await self.observed(fail=True)
        with self.assertRaises(Uncertain):
            await once()
        self.assertTrue(backend.retired and not backend.stats)
        backend.receive.assert_not_called()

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

    async def test_a_health_probe_does_not_discard_a_real_submission(self):
        from tests.windows.test_guest_memory import summary
        backend = pipe()
        await backend.start()
        busy, release = asyncio.Event(), asyncio.Event()
        sent = []

        async def exchange(packet):
            sent.append(packet["op"])
            if packet["op"] == "health":
                busy.set()
                await release.wait()
                return dict(id=packet["id"], status="ready", revision=backend.revision, memory=summary())
            return accept(packet)

        backend.exchange = exchange
        async with asyncio.timeout(3):
            heartbeat = asyncio.create_task(backend.check())
            await busy.wait()
            original = asyncio.create_task(backend.prepare(request())())
            await asyncio.sleep(0)
            self.assertTrue(backend.generating)
            with self.assertRaises(fixture.Rejected):
                await backend.prepare(request())()
            self.assertEqual(sent, ["health"])
            release.set()
            await heartbeat
            result = await original
        self.assertFalse(backend.generating)
        self.assertTrue(backend.validate(request(), result))
        self.assertEqual(sent, ["health", "plan"])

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
        for dynamic, op in ((True, "interrupt"), (True, "boundary"), (True, "generate"),
                            (False, "plan"), (False, "observed_plan")):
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
