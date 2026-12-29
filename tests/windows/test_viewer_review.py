"""R13 local sensitivity controls for the two-revision fixture. No viewer assertions from real users."""
from dataclasses import replace
import unittest

from deploy.windows import viewer_review as review


SERIES = (("A", "90.00", "50.00"), ("B", "80.00", "60.00"), ("C", "70.00", "40.00"),
          ("D", "60.00", "20.00"), ("E", "50.00", "10.00"))


def observations(*, cache):
    """Generate only typed counts and fixed synthetic series. No body content or remote identities."""
    for phase in review.PHASES:
        for route in review.ROUTES:
            allowed = phase in ("owner", "owner_repeat")
            rows = ()
            if route in review.CACHE and cache == "disabled":
                status, size, count = 405, 0, 0
            elif route in review.DISCOVERY:
                found = dict(discover_charts=5, discover_dashboards=2, discover_datasets=1)
                status, size, count = 200, 64, found[route] if allowed else 0
            elif not allowed:
                status, size, count = 403 if route in review.DATA else 404, 0, 0
            elif route in review.DATA + review.CACHE:
                status, size, count = 200, 1024, 5
                rows = SERIES
            else:
                status, size, count = 200, 512, review.DETAIL[route]
            yield review.Read(phase, route, status, True, True, size, count, False, rows)


def change(records, phase, route, **values):
    return tuple(replace(r, **values) if (r.phase, r.route) == (phase, route) else r for r in records)


class ViewerProof(unittest.TestCase):
    def setUp(self):
        self.data = tuple(observations(cache="enabled"))

    def test_positive_excluded_owner_repeat_revoked_no_object_or_query_history(self):
        out = review.compare(self.data, cache="enabled")
        self.assertEqual(out, dict(phases=4, observations=64, cache="enabled",
                                   counts=dict(visible=24, matched_series=8, denied=26, empty_discovery=6)))
        self.assertNotIn("90.00", str(out))

    def test_sealed_cache_cannot_substitute_for_ordinary_approved_queries(self):
        sealed = tuple(observations(cache="disabled"))
        result = review.compare(sealed, cache="disabled")
        self.assertEqual(result["counts"]["closed_cache"], 8)
        for mode, data in (("enabled", sealed), ("disabled", self.data), ("unknown", self.data),
                           ("disabled", change(sealed, "revoked", "cached_table", body_bytes=1)),
                           ("disabled", change(sealed, "excluded", "bar_data", status=405))):
            with self.assertRaises(ValueError):
                review.compare(data, cache=mode)

    def test_every_surface_independently_detects_cached_or_identifying_leaks(self):
        for phase in ("excluded", "revoked"):
            for route in review.ROUTES:
                for edit in (dict(exposed_details=True), dict(items=1), dict(rows=SERIES),
                             dict(private_no_store=False), dict(authenticated=False)):
                    with self.subTest(phase=phase, route=route, field=next(iter(edit))), self.assertRaises(ValueError):
                        review.compare(change(self.data, phase, route, **edit), cache="enabled")

    def test_not_found_is_not_a_positive_and_no_login_or_failure_counts_as_denial(self):
        for phase, route, delta in (("owner", "previous_bar", dict(status=404)),
                                    ("owner_repeat", "current_members", dict(items=1)),
                                    ("owner", "discover_charts", dict(items=3)),
                                    ("excluded", "previous_table", dict(body_bytes=2)),
                                    ("revoked", "previous_dashboard", dict(status=401)),
                                    ("revoked", "current_dashboard", dict(status=304)),
                                    ("revoked", "cached_bar", dict(status=503)),
                                    ("excluded", "dataset", dict(status=200)),
                                    ("excluded", "discover_charts", dict(items=False))):
            with self.subTest(phase=phase, route=route), self.assertRaises(ValueError):
                review.compare(change(self.data, phase, route, **delta), cache="enabled")

    def test_reordered_or_equal_totals_swaps_and_missing_cuts_stop_comparison(self):
        altered = tuple((r[0], r[1], SERIES[-1 - i][2]) for i, r in enumerate(SERIES))
        for phase in ("owner", "owner_repeat"):
            for route in review.DATA + review.CACHE:
                with self.assertRaisesRegex(ValueError, "changed_series"):
                    review.compare(change(self.data, phase, route, rows=altered), cache="enabled")
        for failed in (self.data[:-1], self.data[::-1], (self.data[1], *self.data[1:])):
            with self.assertRaises(ValueError):
                review.compare(failed, cache="enabled")
