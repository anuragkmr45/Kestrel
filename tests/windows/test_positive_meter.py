"""Isolated CPU meter boundaries. Synthetic numbers are not measurements."""
from hashlib import sha256
import unittest
from unittest.mock import patch

from deploy.windows import fixture, positive_meter as meter, template_probe


class TinyTokenizer:
    all_special_tokens = ()

    def __init__(self):
        self.observed = []
        self.chat_template = "local"

    def encode(self, text, *, add_special_tokens, truncation):
        if add_special_tokens or truncation or "\n" in text:
            raise AssertionError("tokenizer options")
        self.observed.append(text)
        return [1] * len(text)

    def apply_chat_template(self, messages, **opts):
        if opts != dict(add_generation_prompt=True, enable_thinking=False, tokenize=True,
                        return_dict=False, truncation=False):
            raise AssertionError("template options")
        return [1] * 32


class Meter(unittest.TestCase):
    def setUp(self):
        self.messages = [{"role": "user", "content": "local"}]
        prompt = fixture.encode(dict(messages=self.messages, schema={}))
        rows = [b"core", b"schema", b"[]", prompt, b"empty", b"skip-recent", b"skip-projection"]
        self.columns = (b"\n".join(rows) + b"\n") * 10
        self.answers = b"answer\n" * 4
        self.raw = self.columns + self.answers
        self.enterContext(patch.multiple(meter, SIZE=len(self.columns), LIMIT=len(self.raw),
                                         POSITIONS=sha256(self.columns).hexdigest(),
                                         ANSWERS=sha256(self.answers).hexdigest()))
        self.tokenizer = TinyTokenizer()

    def render(self, config, tokenizer, messages, **opts):
        self.assertIsNone(config)
        self.assertIs(tokenizer, self.tokenizer)
        self.assertEqual(messages, self.messages)
        self.assertEqual(opts, dict(chat_template="local", tokenize=True, enable_thinking=False,
                                    add_generation_prompt=True))
        return [1] * 32

    def test_exact_counts_exclude_delimiters_and_skip_previously_measured_columns(self):
        result = meter.measure(*meter.split(self.raw), self.tokenizer, self.render)
        self.assertEqual(result, dict(positions=[[4, 6, 2, 32, 5]] * 10, answers=[6] * 4))
        self.assertEqual(self.tokenizer.observed, ["core", "schema", "[]", "empty"] * 10 + ["answer"] * 4)

    def test_bad_order_size_template_and_answer_never_count(self):
        for bad in (self.raw[:-1], self.raw + b"\n", b"x" + self.raw[1:], self.raw[:-2] + b"x\n",
                    self.raw.replace(b"core\nschema", b"schema\ncore", 1), bytearray(self.raw)):
            with self.assertRaises(ValueError):
                meter.split(bad)
        with self.assertRaises(ValueError):
            meter.measure(*meter.split(self.raw), self.tokenizer, lambda *a, **k: [2] * 32)

    def test_only_bounded_counts_may_return(self):
        report = meter.measure(*meter.split(self.raw), self.tokenizer, self.render)
        actual = dict(positions=meter.OBSERVED, answers=meter.COMPACT)
        with patch.object(template_probe, "invoke", return_value=fixture.encode(actual)) as run:
            checked = meter.run()
        run.assert_called_once_with("positive_meter")
        self.assertEqual(checked["answers"], [65, 65, 63, 63])
        self.assertEqual(len(checked["positions"]), 10)
        with patch.object(template_probe, "invoke", return_value=fixture.encode(report)), self.assertRaises(ValueError):
            meter.run()
        rows = report["positions"]
        for change in (dict(extra="data"), dict(answers=[False] * 4), dict(answers=[1] * 3),
                       dict(positions=rows[:-1]), dict(positions=rows[1:] + [[4, 6, 2, 7000, 5]]),
                       dict(positions=rows[1:] + [[4, 7, 2, 32, 5]])):
            with self.assertRaises(ValueError):
                meter.report(report | change)

    def test_sender_rejects_changed_bytes_before_docker(self):
        with (patch.object(meter, "inputs", return_value=(self.columns, self.answers[:-1])),
              patch.object(template_probe.subprocess, "run") as docker,
              self.assertRaises(ValueError)):
            template_probe.invoke("positive_meter")
        docker.assert_not_called()
        self.assertEqual(template_probe.PROGRAMS["positive_meter"], ("deploy/windows/positive_meter.py",))
