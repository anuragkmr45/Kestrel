import unittest
from dataclasses import replace
from uuid import uuid4

from jsonschema import Draft202012Validator

from src.kestrel.adapters.inference.projection import MODEL, project, read_output, year_decoder
from src.kestrel.domain.analysis import Base, Evidence, Explicit, ProductEdit
from src.kestrel.domain.plan import FIRST, SalesPlan, period
from src.kestrel.domain.proposal import BYTE_FIXTURE, Cue, History, Meter, prepare
from src.kestrel.http.contract import ROOT, decode, encode
from tests.contract.test_proposal import material


def second():
    b = material()
    prior = replace(b.evidence.base, version=1, plan=SalesPlan(excluded=("F",)))
    binding = replace(
        b,
        evidence=Evidence(prior, FIRST, product_codes=("F",)),
        request=Explicit(year=2024),
        utterance="Keep these filters for 2024.",
    )
    return prepare(binding, BYTE_FIXTURE, History((Cue(1, "annual"),)))


def completion():
    doc = dict(
        action="analysis",
        metric="e1",
        period=period(2024),
        dimensions=[],
        changes=[],
        population="all_permitted",
        source=None,
        top_n=None,
        comparison="none",
    )
    return dict(
        id="reply-123",
        model=MODEL,
        object="chat.completion",
        choices=[
            dict(
                index=0,
                finish_reason="stop",
                message=dict(role="assistant", content=encode(doc).decode()),
            )
        ],
    )


def unpack(wire):
    return decode(decode(wire)["messages"][0]["content"].encode())


class Projection(unittest.TestCase):
    def test_shared_wire_and_stricter_copy(self):
        prompt = second()
        call = project(prompt, BYTE_FIXTURE)
        decoder = year_decoder(prompt)
        self.assertEqual(call.wire + b"\n", (ROOT / "eval/memory/v1/adapter.json").read_bytes())
        self.assertEqual(encode(decoder) + b"\n", (ROOT / "eval/memory/v1/decoder.json").read_bytes())
        self.assertNotIn(b"uniqueItems", encode(decoder))
        self.assertEqual(prompt.schema.count(b"uniqueItems"), 2)
        self.assertNotIn(b"2024", encode(decoder))
        core = unpack(call.wire)
        self.assertEqual(core["aliases"], ["e1", "e2", "e6", "e7", "e8"])
        self.assertEqual(core["editable"], ["period"])
        self.assertEqual(core["state"]["excluded"], ["e8"])
        self.assertEqual(core["state"]["year"], 2025)
        self.assertNotIn(b'"F"', call.wire)
        original = decode(read_output(call, encode(completion()), BYTE_FIXTURE))
        validator = Draft202012Validator(decoder)
        self.assertTrue(validator.is_valid(original))
        for changes in (
            dict(changes=[dict(field="e2", values=[], operation="remove")]),
            dict(dimensions=["e2"]),
            dict(dimensions=["e2", "e2"]),
            dict(action="edit_draft"),
            dict(extra=True),
            dict(metric="e7"),
        ):
            self.assertFalse(validator.is_valid(original | changes))

    def test_limited_projection_and_no_general_decoder(self):
        b = material()
        prompt = prepare(b, BYTE_FIXTURE)
        doc = unpack(project(prompt, BYTE_FIXTURE).wire)
        self.assertIn("e3", doc["aliases"])
        self.assertEqual(doc["state"]["top_n"], 5)
        self.assertNotIn(str(b.evidence.cohort), str(doc))
        with self.assertRaisesRegex(ValueError, "unsupported_decoder"):
            year_decoder(prompt)
        before = Base(uuid4(), uuid4(), 0)
        bind = replace(
            b,
            evidence=Evidence(before, FIRST, product_codes=("F",)),
            request=Explicit(year=2025, edit=ProductEdit("exclude", ("F",))),
            utterance="Show India net revenue in 2025 excluding product F.",
        )
        first = prepare(bind, BYTE_FIXTURE)
        wire = unpack(project(first, BYTE_FIXTURE).wire)
        self.assertEqual(wire["request"], "Show India net revenue in 2025 excluding product e8.")
        self.assertNotIn("reverse_exclusion", wire["editable"])
        with self.assertRaisesRegex(ValueError, "unsupported_decoder"):
            year_decoder(first)
        changed = replace(bind, utterance="Unexpected product")
        with self.assertRaisesRegex(ValueError, "unbound_product"):
            project(prepare(changed, BYTE_FIXTURE), BYTE_FIXTURE)

    def test_reject_response_without_complete_semantics(self):
        call = project(second(), BYTE_FIXTURE)
        for variant in (
            "alias",
            "extra",
            "tools",
            "thought",
            "noanswer",
            "boolean",
            "invalid_year",
            "id",
        ):
            reply = completion()
            choice = reply["choices"][0]
            if variant == "alias":
                reply["model"] = "kestrel-synthetic"
            if variant == "extra":
                reply["choices"] *= 2
            if variant == "tools":
                choice["message"]["tool_calls"] = []
            if variant == "thought":
                choice["message"]["reasoning"] = "private"
            if variant == "noanswer":
                choice["finish_reason"] = "length"
            if variant == "boolean":
                choice["index"] = False
            if variant == "id":
                reply["id"] = "invalid id"
            if variant == "invalid_year":
                content = choice["message"]["content"]
                choice["message"]["content"] = encode(
                    decode(content.encode()) | dict(period=period(2025))
                ).decode()
            with self.subTest(variant=variant), self.assertRaises(ValueError):
                read_output(call, encode(reply), BYTE_FIXTURE)
        with self.assertRaises(ValueError):
            read_output(call, b'{"choices":[],' + encode(completion())[1:], BYTE_FIXTURE)

    def test_wire_budget_counts_template_and_output(self):
        p = second()
        self.assertEqual(project(p, Meter(len, lambda _: 6144)).input_tokens, 6144)
        with self.assertRaisesRegex(ValueError, "narrow_request"):
            project(p, Meter(len, lambda _: 6145))
        with self.assertRaisesRegex(ValueError, "output_budget"):
            read_output(project(p, BYTE_FIXTURE, max_tokens=1), encode(completion()), BYTE_FIXTURE)

    def test_request_and_summary_share_the_section_limit(self):
        prompt = second()
        seen = []

        def count(data):
            if data.startswith(b'{"request":'):
                recent = decode(data)
                self.assertEqual(set(recent), {"request", "summary"})
                self.assertEqual(recent["request"], prompt.binding.utterance)
                seen.append(recent["summary"])
                return 811 if recent["summary"] else 810
            return len(data)

        call = project(prompt, Meter(count, len))
        self.assertEqual(unpack(call.wire)["summary"], "")
        self.assertTrue(seen[0])
        self.assertEqual(seen[1:], [""])
        self.assertEqual(unpack(call.wire)["state"]["excluded"], ["e8"])
        with self.assertRaisesRegex(ValueError, "narrow_request"):
            project(
                prompt, Meter(lambda data: 811 if data.startswith(b'{"request":') else len(data), len)
            )
