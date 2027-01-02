"""Provider qualification uses synthetic fixtures and no network."""

from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase

from apps.interactive.alias_projection_v5 import bridge_payload
from apps.interactive.bridge import Bridge
from apps.interactive.context import Fragment
from apps.interactive.providers import LOCAL, ChatAdapter, Policy, Profile
from apps.interactive.query import compile_query
from apps.interactive.wire import MODEL
from src.kestrel.http.contract import decode, encode
from tests.contract.test_interactive import context, plan


def fixture():
    ctx = context()
    tables, columns, keys = {}, {}, {}
    for i, t in enumerate(ctx.tables, 1):
        schema, name = t.name.split(".")
        tables[t.id] = {"schema": schema, "name": name, "id": i}
        keys[t.id] = ["t", i]
    for i, c in enumerate(ctx.columns, 1):
        owner = tables[c.table]["id"]
        columns[c.id] = {
            "id": owner,
            "att": i,
            "name": c.name,
            "type": c.type,
            "rules": {},
            "table": c.table,
        }
        keys[c.id] = ["c", owner, i]
    a = SimpleNamespace(release=SimpleNamespace(hex=ctx.snapshot))
    return ctx, Fragment(a, tables, columns, {}, keys, None, (1,))


def response(model, **fields):
    item = {"content": plan().model_dump_json(), "role": "assistant"}
    return {
        "id": "chatcmpl-" + "a" * 32,
        "object": "chat.completion",
        "model": model,
        "choices": [{"index": 0, "finish_reason": "stop", "message": item}],
        "usage": {"prompt_tokens": 45, "completion_tokens": 22, "total_tokens": 67},
    } | fields


def approved(p):
    return ChatAdapter(p, Policy(frozenset({p}), True, True))


P = Profile("llmpanel", "https://127.0.0.1:8443/v1/chat/completions", "sample", "ref:qa", "ref:ca")
R = replace(
    P,
    kind="openrouter",
    external=True,
    route="approved",
    endpoint="https://openrouter.ai/api/v1/chat/completions",
)


class ProviderTests(TestCase):
    def test_direct_bytes_reply_and_sql(self):
        ctx, f = fixture()
        bridge = Bridge.__new__(Bridge)
        bridge.pending = (ctx, f)
        self.assertIs(bridge.provider, LOCAL)
        self.assertEqual(bridge.model_payload().encode(), bridge_payload(ctx, f).body)
        self.assertEqual(bridge.pending_snapshot, ctx.snapshot)
        p, usage = LOCAL.accept(encode(response(MODEL)), ctx)
        self.assertEqual(usage.total_tokens, 67)
        compiled = compile_query(ctx, f, p)
        self.assertNotIn("O'Reilly", compiled.query.sql)
        self.assertIn("O'Reilly", compiled.query.args.values())
        with self.assertRaises(ValueError):
            LOCAL.accept(encode(response(P.model)), ctx)

    def test_requested_formats(self):
        ctx, f = fixture()
        original = decode(LOCAL.prepare(ctx, f).body)["messages"][0]
        for p in [
            P,
            replace(P, kind="vllm"),
            replace(P, kind="compatible"),
            R,
            replace(
                P, kind="openai", external=True, endpoint="https://api.openai.com/v1/chat/completions"
            ),
            replace(
                P,
                kind="azure",
                external=True,
                endpoint="https://site.openai.azure.com/openai/v1/chat/completions",
            ),
        ]:
            with self.subTest(p.kind):
                adapter = approved(p)
                envelope = adapter.prepare(ctx, f)
                doc = decode(envelope.body, 32768)
                self.assertEqual(doc["messages"][-1], original)
                self.assertEqual(envelope.expected_snapshot, ctx.snapshot)
                self.assertNotIn(p.credential_ref.encode(), envelope.body)
                self.assertNotIn(p.trust_ref, repr(adapter))
                self.assertTrue(doc["response_format"]["json_schema"]["strict"])
                self.assertFalse(doc["stream"])
                if p.kind == "openrouter":
                    self.assertFalse(doc["provider"]["allow_fallbacks"])
                    self.assertEqual(doc["provider"]["only"], ["approved"])
                if p.kind in {"openai", "azure"}:
                    self.assertFalse(doc["store"])
                    self.assertEqual(doc["max_completion_tokens"], ctx.budget.output)
                self.assertEqual(adapter.accept(encode(response(p.model)), ctx)[0], plan())

    def test_no_implicit_outbound(self):
        for policy in (
            Policy(),
            Policy(frozenset({R})),
            Policy(frozenset({R}), True),
            Policy(frozenset({P}), True, True),
        ):
            with self.assertRaises(ValueError):
                ChatAdapter(R, policy)
        with self.assertRaises(ValueError):
            ChatAdapter(P, Policy())
        for p in (
            replace(P, credential_ref="inline"),
            replace(P, trust_ref=""),
            replace(P, external=True),
            replace(R, route=""),
            replace(R, external=False),
            replace(R, kind="openai"),
            replace(P, kind="other"),
            replace(P, model="unsafe\n"),
        ):
            with self.assertRaises(ValueError):
                approved(p)

    def test_endpoint_restrictions(self):
        for value in (
            "http://127.0.0.1",
            "https://127.0.0.1@x",
            "https://169.254.169.254",
            "https://untrusted.example",
            "https://1.1.1.1",
            "https://127.0.0.1?q=",
            "https://127.0.0.1/../v1",
            "https://127.0.0.1:99999",
        ):
            with self.assertRaises(ValueError):
                approved(replace(P, endpoint=value + "/v1/chat/completions"))

    def test_held_replies(self):
        adapter = approved(P)
        ctx = context()
        for mode in (
            "scope",
            "wrong_model",
            "refusal",
            "too_many",
            "partial",
            "tool",
            "meter",
            "oversize",
            "reasoning",
            "unmetered",
            "sql",
            "duplicate",
            "wrong_role",
        ):
            doc = response(P.model)
            c = doc["choices"][0]
            m = c["message"]
            match mode:
                case "scope":
                    m["content"] = plan(dimensions=["c99"]).model_dump_json()
                case "wrong_model":
                    doc["model"] = "other"
                case "refusal":
                    m["refusal"] = "hold"
                case "too_many":
                    doc["choices"].append(c)
                case "partial":
                    c["finish_reason"] = "length"
                case "tool":
                    m["tool_calls"] = []
                case "meter":
                    doc["usage"]["total_tokens"] = 77
                case "oversize":
                    m["content"] = "x" * 17000
                case "reasoning":
                    m["reasoning"] = "hold"
                case "unmetered":
                    del doc["usage"]
                case "sql":
                    m["content"] = "select 1"
                case "duplicate":
                    m["content"] = '{"a":0,"a":1}'
                case "wrong_role":
                    m["role"] = "user"
            with self.subTest(mode), self.assertRaisesRegex(ValueError, "^invalid_provider_reply$"):
                adapter.accept(encode(doc, 24000), ctx)

    def test_stale_scope(self):
        ctx, f = fixture()
        f.access.release.hex = "revoked"
        for adapter in (LOCAL, approved(P)):
            with self.assertRaises(ValueError):
                adapter.prepare(ctx, f)
