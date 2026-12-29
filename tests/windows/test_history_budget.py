"""Use a fake meter to test the checks. Only the sealed CPU run measures token counts."""
import re
from hashlib import sha256
import unittest
from unittest.mock import patch

from deploy.windows import context_limit, fixture, history_budget as probe, proposal, schema_probe, template_probe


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
    def test_every_lagged_or_coalesced_window_through_one_hundred(self):
        checked = 0
        for head in range(101):
            for saved in [0, *range(4, head + 1)]:
                # Independently filter the allowed intervals in descending branch order.
                expected = [n for n in range(head, 0, -1) if n > head - 3 or saved - 11 < n <= saved - 3]
                self.assertEqual(probe.cited(head, saved), expected)
                self.assertLessEqual(len(expected), 11)
                checked += 1
            self.assertEqual(probe.cited(head, None), [])
        self.assertEqual(checked, 4854)
        self.assertEqual(probe.cited(9, 8), [9, 8, 7, 5, 4, 3, 2, 1])
        self.assertEqual(probe.cited(9, 9), list(range(9, 0, -1)))
        self.assertEqual(probe.cited(9, 0), [9, 8, 7])
        self.assertEqual(len(probe.cited(2**53 - 1, 2**53 - 1)), 11)
        for args in ((True, 0), (4, True), (3, 3), (8, 9), (-1, None), (2**53, 8)):
            with self.assertRaises(ValueError):
                probe.cited(*args)

    def test_schedule_drops_only_optional_history_and_preserves_the_exclusion(self):
        control = probe.payload([dict(source=1, topic="annual")])
        pin = sha256(fixture.encode(control) + b"\n").hexdigest()
        with patch.object(context_limit, "REQUEST_SHA256", pin):
            counts = probe.schedule(Meter(), control)
            self.assertEqual(counts["new_branch"], counts["withdrawn"])
            self.assertEqual(counts["idle_pending"][0], 3)
            self.assertEqual(counts["full_window"][0], 11)
            control["max_tokens"] -= 1
            with self.assertRaises(fixture.Rejected):
                probe.schedule(Meter(), control)
        for row in (dict(counts, saved=[8, 512, 80, 6145]), dict(counts, early=[True, 100, 60, 100]),
                    dict(counts, content="untrusted"), dict(counts, withdrawn=counts["idle_pending"]),
                    dict(counts, coalesced=counts["recalled"])):
            with self.assertRaises((ValueError, fixture.Rejected)):
                probe.schedule_report(row)

    def test_history_mode_cannot_be_mixed_or_selected_by_a_number(self):
        with patch.object(schema_probe.qualification_case, "read") as read:
            for options in (dict(limits=True), dict(paired=True), dict(history=True), dict(stream=True)):
                with self.assertRaisesRegex(ValueError, "single_check"):
                    schema_probe.run(schedule=True, **options)
            with self.assertRaisesRegex(ValueError, "single_check"):
                schema_probe.run(schedule=1)
            read.assert_not_called()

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
