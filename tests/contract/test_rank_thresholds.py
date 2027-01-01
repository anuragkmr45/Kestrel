"""A filter bound and the requested number of groups are independent."""
import unittest

from apps.interactive.query import Clarify
from apps.interactive.ranking import direction, requested_limit


class RankThresholds(unittest.TestCase):
    def test_limits_are_not_filter_bounds(self):
        for term in ("at least", "at most"):
            for operand in ("19", "5.3", "eleven"):
                condition = f"duration {term} {operand}"
                self.assertIsNone(requested_limit(condition))
                self.assertEqual(direction(condition), (False, False))
                self.assertEqual(requested_limit(f"top six branches with {condition}"), 6)
                self.assertEqual(requested_limit(f"{condition}, bottom 3 regions"), 3)
                self.assertIsNone(requested_limit(f"{condition} highest revenue"))

    def test_preserve_real_rank_conflicts(self):
        self.assertEqual(requested_limit("the 5 highest counts"), 5)
        with self.assertRaises(Clarify):
            requested_limit("top six groups with at least 15 records and bottom two groups")
