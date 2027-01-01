"""K25 projection and immutable CPU counts. No peer repo, model, evaluation text or answer file."""
from hashlib import sha256
import unittest
from unittest.mock import patch

from deploy.windows import coordination, fixture, period_cases, positive_cases as cases, proposal, schema_probe


def data():
    # Independent placeholder commands. Vary prior years without relying on alternation.
    samples = [[f"P{i:02d}", language, f"fixture:{i}:{2024 + (i % 3 == 1)}"]
               for i, language in enumerate(period_cases.MIX, 1)]
    return dict(schema=1, split="validation", family="india-positive-annual", setup="seed:2024", cases=samples)


def expected(source):
    rows = []
    for index, (_, _, command) in enumerate(source["cases"], 1):
        previous = 2025 if index % 3 == 2 else 2024
        ordinals = list(range(index, max(0, index - 3), -1))
        if index >= 8:
            ordinals.extend([5, 4, 3, 2, 1])
        topics = [dict(source=n, topic="annual") for n in ordinals]
        body = dict(version=1, action="analysis", request=command, summary=fixture.encode(topics).decode(),
                    aliases=["e1", "e2", "e6", "e7", "e8"],
                    state=dict(year=previous, population="all_permitted", top_n=None, comparison="none",
                               products=["e8"], excluded=[]), editable=["period"])
        rows.append(fixture.encode(proposal.request(body)) + b"\n")
    return b"".join(rows)


class PositiveCases(unittest.TestCase):
    def setUp(self):
        self.source = data()
        self.raw = fixture.encode(self.source)
        self.wire = expected(self.source)
        self.enterContext(patch.object(cases, "INPUT", sha256(self.raw).hexdigest()))
        self.enterContext(patch.object(cases, "REQUESTS", sha256(self.wire).hexdigest()))

    def test_frozen_family_reads_only_the_single_reviewed_input(self):
        ref = cases.REVISION + ":eval/period/v1/cases.json"
        with (patch.object(coordination, "require_reviewed") as checked,
              patch.object(coordination, "git", side_effect=[str(len(self.raw)).encode(), self.raw]) as git):
            value = cases.read()
            checked.assert_called_once_with(cases.REVISION, cases.seed.ANCHOR)
            self.assertEqual([c.args for c in git.call_args_list],
                             [("cat-file", "-s", ref), ("cat-file", "blob", ref)])
        self.assertEqual(value, self.wire)
        self.assertNotIn(b"seed:", value)
        contexts = [proposal.servable(packet) for packet in cases.packets(value)]
        self.assertEqual(len(contexts), 10)
        for i, ctx in enumerate(contexts):
            self.assertEqual(ctx["request"], self.source["cases"][i][2])
            self.assertEqual(ctx["editable"], ["period"])
            self.assertEqual(ctx["state"]["products"], ["e8"])
            self.assertEqual(ctx["state"]["excluded"], [])
        self.assertEqual([v["source"] for v in proposal.summary(contexts[8]["summary"])],
                         [9, 8, 7, 5, 4, 3, 2, 1])

    def test_reject_before_loading_inputs_without_ancestry_or_with_bad_size(self):
        with (patch.object(coordination, "require_reviewed", side_effect=ValueError),
              patch.object(coordination, "git") as git, self.assertRaises(ValueError)):
            cases.read()
        git.assert_not_called()
        for length in (0, cases.LIMIT + 1):
            with (patch.object(coordination, "require_reviewed"),
                  patch.object(coordination, "git", return_value=str(length).encode()) as git,
                  self.assertRaisesRegex(ValueError, "input_size")):
                cases.read()
            self.assertEqual(git.call_count, 1)

    def test_reordered_dropped_duplicate_and_malformed_inputs_are_held(self):
        rows = self.wire.splitlines(keepends=True)
        for bad in (self.wire[:-1], self.wire + rows[-1], b"".join(rows[1:]), self.wire.replace(b"\n", b"\r\n"),
                    b"".join([rows[1], rows[0], *rows[2:]]), b"".join([rows[1], *rows[1:]]),
                    b"".join([rows[0], *rows[:-1]]), self.wire.replace(b"e8", b"e9"),
                    self.wire.replace(b"2048", b"2047")):
            with patch.object(fixture, "decode") as decode, self.assertRaisesRegex(ValueError, "request_digest"):
                cases.packets(bad)
            decode.assert_not_called()
        with self.assertRaisesRegex(ValueError, "input_pin"):
            cases.project(self.raw + b" ")
        for changed in (dict(split="holdout"), dict(cases=self.source["cases"][::-1]),
                        dict(setup="seed:2024:2025"), dict(setup="seed:2025"), dict(setup="seed:102024")):
            wrong = fixture.encode(self.source | changed)
            with patch.object(cases, "INPUT", sha256(wrong).hexdigest()), self.assertRaises(ValueError):
                cases.project(wrong)

    def test_an_optional_topic_or_prior_state_change_cannot_pass_as_a_measured_case(self):
        with (patch.object(cases.history_budget, "sources", return_value=[1]),
              self.assertRaisesRegex(ValueError, "request_digest")):
            cases.project(self.raw)
        packet = self.wire.replace(b"products", b"excluded", 1)
        self.assertNotEqual(packet, self.wire)
        with self.assertRaises(ValueError):
            cases.packets(packet)

    def test_positive_mode_never_substitutes_a_checkout_or_kit_control(self):
        with (patch.object(cases, "read") as read, patch.object(schema_probe.gpu_kit, "inspect_local") as inspect,
              patch.object(schema_probe.qualification_case, "cpu_control") as kit):
            for options in (dict(history=True), dict(from_kit=True), dict(schedule=True), dict(paired=True)):
                with self.assertRaises(ValueError):
                    schema_probe.run(positive=True, **options)
            read.assert_not_called()
            kit.assert_not_called()
            inspect.assert_not_called()

    def test_only_exact_lengths_and_no_live_claim(self):
        report = dict(requests=cases.REQUESTS, rendered=list(cases.RENDERED),
                      recent=list(cases.RECENT), output_reserve=2048)
        self.assertEqual(cases.report(report), report)
        for field in ("rendered", "recent"):
            for i in range(10):
                altered = list(report[field])
                altered[i] += 1
                with self.assertRaises(ValueError):
                    cases.report(report | {field: altered})
        for change in (dict(requests="0" * 64), dict(qualified=True), dict(output_reserve=2048.0),
                       dict(recent=[False] * 10), dict(rendered=[402] * 9), dict(rendered="")):
            with self.assertRaises(ValueError):
                cases.report(report | change)
