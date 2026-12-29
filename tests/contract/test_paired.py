import json
import unittest

from checks.paired_trace import compare
from checks.trace_case import FIXTURE


class Exchange(unittest.TestCase):
    def test_joint(self):
        records = [
            dict(correlation_id=str(FIXTURE), stage=s, outcome="ok", duration_ms=0)
            for s in ("accepted", "resolve", "execute")
        ]
        lines = [json.dumps(r) for r in records]
        self.assertTrue(compare(lines))
        for bad in (
            {"outcome": "error"},
            {"stage": "resolve"},
            {"duration_ms": 120001},
            {"label": "test"},
            {"correlation_id": "21cd69c8-2df8-4039-8b82-80b97e8c3424"},
        ):
            with self.assertRaises((TypeError, ValueError)):
                compare([*lines[:2], json.dumps(records[2] | bad)])
        for broken in (lines[:2], lines[::-1], [*lines[:2], lines[2][:-1] + ',"duration_ms":1}']):
            with self.assertRaises(ValueError):
                compare(broken)
