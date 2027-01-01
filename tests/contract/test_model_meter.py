import unittest

from checks.model_meter import FROZEN
from src.kestrel.adapters.inference.projection import project, read_output
from src.kestrel.domain.proposal import Cue, History, prepare
from src.kestrel.http.contract import ROOT, decode, encode
from tests.contract.test_projection import completion, second


class MeasuredControl(unittest.TestCase):
    def test_local_and_served_templates_have_different_measurements(self):
        prompt = prepare(second().binding, FROZEN, History((Cue(1, "annual"),)))
        proposal = encode({"messages": decode(prompt.messages), "schema": decode(prompt.schema)})
        self.assertEqual(FROZEN.units(proposal, full=True), 224)
        call = project(prompt, FROZEN)
        self.assertEqual(call.input_tokens, 400)
        self.assertEqual(call.wire + b"\n", (ROOT / "eval/memory/v1/adapter.json").read_bytes())
        for population, expected in (("all_permitted", 65), ("inherit", 63)):
            for comparison in ("none", "inherit"):
                doc = completion()
                reply = doc["choices"][0]["message"]
                value = decode(reply["content"].encode())
                value.update(population=population, comparison=comparison)
                reply["content"] = encode(value).decode()
                content = read_output(call, encode(doc), FROZEN)
                self.assertEqual(FROZEN.units(content), expected)

    def test_exact_bytes_and_role_are_required(self):
        path = [
            "net_revenue",
            5,
            "certified.daily_sales",
            1,
            "product_id",
            1,
            "requires",
            "contains",
            {},
            {},
        ]
        data = encode(path)
        self.assertEqual(FROZEN.units(data), 25)
        path[4] = "business_day"
        day = encode(path)
        self.assertEqual((len(day), FROZEN.units(day)), (88, 25))
        for other in (
            data + b"\n",
            day.replace(b"day", b"tax"),
            data.replace(b"5", b"4"),
            b"",
            b" " * 2049,
        ):
            with self.assertRaisesRegex(ValueError, "unmeasured"):
                FROZEN.units(other)
        with self.assertRaisesRegex(ValueError, "unmeasured"):
            FROZEN.units(data, full=True)
        with self.assertRaisesRegex(ValueError, "unmeasured"):
            FROZEN.units((ROOT / "eval/memory/v1/proposal.json").read_bytes().rstrip())
