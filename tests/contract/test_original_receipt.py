"""GPU-K36-004. The sole ready receipt must belong to the interrupted caller."""

import unittest
from uuid import uuid4

from scripts.validation.compose_overload import Original
from scripts.validation.load_ledger import bind_receipt


class OriginalReceipt(unittest.TestCase):
    def setUp(self):
        self.source = {
            "op": str(uuid4()),
            "owner": str(uuid4()),
            "result": str(uuid4()),
            "ready": True,
        }

    def interrupted(self, actual):
        row = {
            "op": self.source["op"],
            "owner": self.source["owner"],
            "terminal": 0,
            "attempt": 1,
            "effect": "dispatching",
            "result": None,
        }
        bind_receipt(row, actual)
        self.assertFalse(row["witness"])
        return row

    def test_wrong_or_nonready_receipt_stops_before_replacement(self):
        op = self.source["op"]
        for actual in (
            {},
            {str(uuid4()): self.source},
            {op: self.source | {"owner": str(uuid4())}},
            {op: self.source | {"op": str(uuid4())}},
            {op: self.source | {"ready": False}},
            {op: self.source | {"ready": 1}},
            {op: self.source | {"result": None}},
            {op: self.source | {"result": "invalid"}},
        ):
            row = self.interrupted(actual)
            self.assertIsNone(row["warehouse_result"])
            with self.assertRaisesRegex(RuntimeError, "before restart"):
                Original.before_restart(row)

    def test_result_substitution_even_with_matching_control_and_warehouse(self):
        op = self.source["op"]
        first = self.interrupted({op: self.source})
        original = Original.before_restart(first)
        self.assertNotIn(self.source["result"], repr(original))
        final = self.source.copy()
        bind_receipt(final, {op: self.source})
        original.settled(final)
        for field in ("result", "op", "owner"):
            substituted = self.source | {field: str(uuid4())}
            row = substituted.copy()
            bind_receipt(row, {row["op"]: substituted})
            self.assertTrue(row["witness"])
            with self.assertRaisesRegex(RuntimeError, "original warehouse result"):
                original.settled(row)
        self.assertEqual(original.result, self.source["result"])

    def test_dispatch_does_not_imply_an_accessible_result(self):
        op = self.source["op"]
        revoked = self.source | {"ready": False}
        target = self.source.copy()
        bind_receipt(target, {op: revoked})
        self.assertTrue(target["dispatch_seen"])
        self.assertFalse(target["witness"])
        self.assertIsNone(target["warehouse_result"])
