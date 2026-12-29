"""Use a fake meter to test the checks. Only the sealed CPU run measures token counts."""
import re
import unittest
from unittest.mock import patch

from deploy.windows import fixture, history_budget as probe, proposal, template_probe


class Meter:
    all_special_tokens = ()

    def encode(self, text, **_):
        # Unique units for the pressure filler, plus fixed-width groups for other data.
        return [0] * len(re.findall(r" x|[^ ]{1,4}| ", text))

    def apply_chat_template(self, messages, **options):
        if options["enable_thinking"] or options["truncation"] or not options["add_generation_prompt"]:
            raise AssertionError("Wrong renderer options")
        return self.encode("".join(m["content"] for m in messages))


class HistoryBudget(unittest.TestCase):
    def test_recent_and_compacted_ordinals_never_include_a_future_or_duplicate_turn(self):
        self.assertEqual(probe.sources(0), [])
        self.assertEqual(probe.sources(7), [7, 6, 5])
        self.assertEqual(probe.sources(8), list(range(8, 0, -1)))
        self.assertEqual(probe.sources(16), list(range(16, 5, -1)))
        self.assertEqual(probe.sources(99), [99, 98, 97, 93, 92, 91, 90, 89, 88, 87, 86])
        for head in (True, -1, 100, "8"):
            with self.assertRaises(ValueError):
                probe.sources(head)

    def test_history_cannot_grant_new_edit_rights(self):
        self.assertEqual(probe.reject_controls(), 8)
        original = proposal.servable(probe.payload([]))
        cues = [dict(source=9 - i, topic=topic) for i, topic in enumerate(proposal.TOPICS)]
        with_history = proposal.servable(probe.payload(cues))
        self.assertEqual(with_history.pop("summary"), fixture.encode(cues).decode())
        self.assertEqual(original.pop("summary"), "")
        self.assertEqual(with_history, original)
        self.assertEqual(original["editable"], ["period"])

    def test_history_probe_refuses_guard_regression(self):
        with patch.object(proposal, "servable", return_value={}), self.assertRaises(ValueError):
            probe.reject_controls()
        with patch.object(proposal, "guided", return_value={"properties": {"dimensions": {"enum": [[]]}}}):
            with self.assertRaises(ValueError):
                probe.measure(Meter())

    def test_budget_reservation_and_redacted_report(self):
        result = probe.measure(Meter())
        report = probe.public_report(fixture.encode(result))
        self.assertEqual(report["boundary_recent"], 810)
        self.assertEqual(report["output_reserve"], 2048)
        self.assertEqual(report["negative_controls"], 9)
        self.assertFalse(report["live_model"])
        for invalid in ({}, dict(result, positions=True), dict(result, peak_recent=811),
                        dict(result, boundary_input=6145), dict(result, peak_cues=10),
                        dict(result, negative_controls=8), dict(result, content="untrusted"),
                        dict(result, output_reserve=2049), dict(result, peak_input=result["empty_input"])):
            with self.assertRaises(ValueError):
                probe.public_report(fixture.encode(invalid))

    def test_no_arbitrary_program_or_peer_data_in_history_probe(self):
        with patch.object(template_probe.subprocess, "run") as docker:
            for name in ("eval/memory", "turn_two.py", "--cpu", "other"):
                with self.assertRaises(ValueError):
                    template_probe.invoke(name)
            docker.assert_not_called()
        files = set(template_probe.COMMON + template_probe.PROGRAMS["history_budget"])
        self.assertTrue(all(p.startswith(("examples/", "contracts/", "deploy/windows/")) for p in files))
        self.assertFalse(any("turn_two" in p or "protected" in p or "weights" in p for p in files))
