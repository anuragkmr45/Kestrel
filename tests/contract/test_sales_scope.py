import json
import unittest
from datetime import datetime, timedelta, timezone

from checks.sales_scope import MANIFEST, check
from src.kestrel.domain.sales import SyntheticSales


class Restriction(unittest.TestCase):
    def setUp(self):
        self.record = json.loads(MANIFEST.read_text())

    def test_development_only(self):
        for target in ("development", "synthetic_pilot"):
            check(self.record, dataset="synthetic_only", environment=target)
        for label, target in (("customer", "development"), ("synthetic_only", "production"),
                              ("", "synthetic_pilot")):
            with self.assertRaises(PermissionError):
                check(self.record, dataset=label, environment=target)

    def test_manifest_drift(self):
        for change in ({"owner": "unknown"}, {"metric": "gross"}, {"data_class": "real"},
                       {"scope_by_role": {}}, {"currency": "USD"}, {"timezone": "UTC"},
                       {"grain": []}, {"allow_live": True}, {"late_refund": "ignore"}):
            with self.subTest(change=change), self.assertRaises(PermissionError):
                check(self.record | change, dataset="synthetic_only", environment="development")

    def test_earliest_expiry(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        day = timedelta(days=1)
        policy = SyntheticSales()

        def expiry(age, end):
            return policy.result_expiry(now=now, captured_at=now-age*day, source_expiry=now+end*day)

        self.assertEqual(expiry(0, 14), now + 7*day)
        self.assertEqual(expiry(13, 7), now + day)
        self.assertEqual(expiry(0, 2), now + 2*day)
        self.assertEqual(SyntheticSales(48, 6).result_expiry(
            now=now, captured_at=now, source_expiry=now+day), now + timedelta(hours=6))
        for age, end in ((-1, 2), (0, 0), (14, 1)):
            with self.assertRaises(PermissionError):
                expiry(age, end)
        for hours in ((337, 1), (336, 169), (1, 0), (True, 1)):
            with self.assertRaises(ValueError):
                SyntheticSales(*hours)
        with self.assertRaises(ValueError):
            policy.result_expiry(now=now.replace(tzinfo=None), captured_at=now, source_expiry=now+day)
