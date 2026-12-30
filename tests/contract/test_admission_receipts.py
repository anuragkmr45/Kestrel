"""K32. Wrong dashboard associations may preserve every aggregate count."""

import json
from hashlib import sha256
from unittest import TestCase

from checks.identities import INDIA, OTHER, TENANT, VIEWER
from scripts.validation.compose_admission import compare


class AdmissionReceipts(TestCase):
    def setUp(self):
        self.rows = []
        self.browser = []
        for n, action in enumerate(("createTurn", "reviseDashboard"), 1):
            row = {
                "tenant": str(TENANT),
                "principal": str(INDIA),
                "action": action,
                "key": f"key-{n}",
                "turn": f"turn-{n}",
                "thread": "root",
                "branch": "first",
                "dashboard": "board",
                "version": 3 + n,
                "base": None if n == 1 else 1,
                "revision": n,
                "settled": True,
            }
            self.rows.append(row)
            fields = [action, n, f"key-{n}", "root", "first", f"turn-{n}"]
            wire = json.dumps(fields, separators=(",", ":")).encode()
            self.browser.append(sha256(wire).hexdigest().encode())

    def test_only_original_pair_matches_even_when_counts_agree(self):
        compare(self.rows, self.browser)
        for mask in range(1, 16):
            a, b = (row.copy() for row in self.rows)
            for bit, row in enumerate((a, b)):
                if mask & (1 << bit):
                    row["principal"] = str(VIEWER)
            for bit, field in ((4, "action"), (8, "key")):
                if mask & bit:
                    a[field], b[field] = b[field], a[field]
            with self.subTest(mask=mask), self.assertRaises(RuntimeError):
                compare([a, b], self.browser)

    def test_scoped_ticket_and_operation_must_match_both_positions(self):
        for name, value in {
            "tenant": str(OTHER),
            "turn": "unrelated",
            "thread": "other",
            "branch": "second",
            "dashboard": "another",
            "revision": 3,
            "base": 2,
            "version": 6,
            "settled": False,
        }.items():
            for index in (0, 1):
                rows = self.rows.copy()
                rows[index] = rows[index] | {name: value}
                with self.subTest(field=name, index=index), self.assertRaises(RuntimeError):
                    compare(rows, self.browser)
        for rows in (self.rows[:1], self.rows + self.rows[:1], self.rows[::-1]):
            with self.assertRaises(RuntimeError):
                compare(rows, self.browser)
        for browser in (self.browser[:1], self.browser * 2, self.browser[::-1]):
            with self.assertRaises(RuntimeError):
                compare(self.rows, browser)
