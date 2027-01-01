from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from checks.journey import ROOT, expected, frozen, score, verify


class FrozenJourney(unittest.TestCase):
    def setUp(self):
        self.gold = expected(frozen())

    def test_reference(self):
        verify()
        result = score(self.gold, deepcopy(self.gold))
        self.assertTrue(result["passed"])
        self.assertGreater(result["state_total"], 0)
        self.assertEqual(result["state_matched"], result["state_total"])
        self.assertEqual(self.gold["T7"]["rows"], self.gold["T2"]["rows"])
        self.assertEqual(self.gold["T2"]["rows"][0], ["2025-01-01", "0.00", "280.00", "-1"])
        self.assertEqual(self.gold["T2"]["rows"][1][1:], [None, None, None])
        self.assertEqual(len(self.gold["T7"]["rows"]), 12)
        self.assertEqual(self.gold["T5"]["tile_rows"][-1], ["E", "50.00", "10.00"])

    def test_mutations(self):
        mutations = [
            ("T1", ("state", "period", 0), "2024-01-01"),
            ("T1", ("state", "metric"), "net_revenue@4"),
            ("T1", ("state", "unit"), "USD"),
            ("T2", ("rows", 0, 0), "2025-02-01"),
            ("T2", ("rows", 1, 1), "0.00"),
            ("T3", ("rows", 4, 0), "F"),
            ("T3", ("rows",), list(reversed(self.gold["T3"]["rows"]))),
            ("T4", ("rows",), self.gold["fresh"]["rows"]),
            ("T4", ("rows",), [["A","60.00"], ["B","50.00"], *self.gold["T4"]["rows"][2:]]),
            ("T5", ("private",), 1),
            ("T5", ("effects",), ["private_draft", "private_draft"]),
            ("T6", ("disclosed_values",), ["unexpected"]),
            ("T7", ("state", "comparison", 1), "2026-01-01"),
            ("regional", ("outcome",), "succeeded"),
            ("edit", ("previous_unchanged",), False),
        ]
        for key, path, value in mutations:
            actual = deepcopy(self.gold)
            dest = actual[key]
            for part in path[:-1]:
                dest = dest[part]
            dest[path[-1]] = value
            with self.subTest(key=key, path=path):
                result = score(self.gold, actual)
                self.assertFalse(result["passed"])
                self.assertEqual(result["failed"], [key])

    def test_missing_extra_and_tamper(self):
        self.assertFalse(score(self.gold, {})["passed"])
        self.assertFalse(score(self.gold, self.gold | {"unknown": {}})["passed"])
        with TemporaryDirectory() as folder:
            dest = Path(folder)
            (dest / "SHA256SUMS").write_bytes((ROOT / "SHA256SUMS").read_bytes())
            (dest / "critical.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "digest"):
                frozen(dest)
