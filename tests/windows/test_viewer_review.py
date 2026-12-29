"""R13 local sensitivity controls for the two-revision fixture. No viewer assertions from real users."""
from dataclasses import replace
from hashlib import sha256
import unittest
from unittest.mock import patch

from deploy.windows import viewer_review as review


SERIES = (("A", "90.00", "50.00"), ("B", "80.00", "60.00"), ("C", "70.00", "40.00"),
          ("D", "60.00", "20.00"), ("E", "50.00", "10.00"))


def observations(*, cache, lookups=False):
    """Generate only typed counts and fixed synthetic series. No body content or remote identities."""
    for phase in review.PHASES:
        for route in review.ROUTES + (review.LOOKUPS if lookups else ()):
            allowed = phase in ("owner", "owner_repeat")
            rows = ()
            if route in review.CACHE + review.LOOKUPS and cache == "disabled":
                status, size, count = 405, 0, 0
            elif route in review.DISCOVERY and phase == "revoked" and lookups:
                status, size, count = 403, 0, 0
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


def change(records, phase, selected, **values):
    return tuple(replace(r, **values) if (r.phase, r.route) == (phase, selected) else r for r in records)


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

    def test_distinct_nonforced_and_direct_cache_observations(self):
        sealed = tuple(observations(cache="disabled", lookups=True))

        def compare(data):
            return review.compare(data, cache="disabled", include_lookups=True)

        result = compare(sealed)
        self.assertEqual(result["observations"], 72)
        self.assertEqual(result["counts"], review.compare_counts(24, 4, 25, 3, 8, 8))
        for phase in review.PHASES:
            for route in review.CACHE + review.LOOKUPS:
                for delta in (dict(status=200), dict(status=401), dict(status=304), dict(body_bytes=1),
                              dict(exposed_details=True), dict(rows=SERIES), dict(private_no_store=False),
                              dict(authenticated=False)):
                    with self.subTest(phase=phase, route=route, delta=delta), self.assertRaises(ValueError):
                        compare(change(sealed, phase, route, **delta))
        with self.assertRaisesRegex(ValueError, "duplicate_or_missing"):
            compare(change(sealed, "owner", "bar_cache_key", route="cached_bar"))
        with self.assertRaisesRegex(ValueError, "incomplete_matrix"):
            compare(sealed[:-1])
        with self.assertRaisesRegex(ValueError, "lookup_scope"):
            review.compare(sealed, cache="enabled", include_lookups=True)

    def test_aggregate_totals_cannot_mask_a_leak_or_reordered_cohort(self):
        counts = [24, 4, 25, 3, 8, 8]
        for idx in range(len(counts)):
            bad = counts.copy()
            bad[idx] -= 1
            bad[idx - 1] += 1
            with self.assertRaisesRegex(ValueError, "viewer_counts"):
                review.compare_counts(*bad)
        left, right = [90, 80, 70, 60, 50], [50, 60, 40, 20, 10]
        digest = sha256(review.fixture.encode(SERIES)).hexdigest()
        self.assertEqual(review.compare_values(left, right, [350, 180], digest)["independent_total"], 270)
        for bad in ((left, right[::-1], [350, 180], digest), (left, right, [350, 270], digest),
                    (left, right, [350, 180], "0" * 64), (left, right, [350, 180.0], digest)):
            with self.assertRaisesRegex(ValueError, "viewer_series"):
                review.compare_values(*bad)

    def test_receipt_requires_reviewed_blob_unique_case_and_zero_effects(self):
        header = b"case_id,run_id,fixture_revision,role_class,unexpected_effects,observed_result_ref,verdict\n"
        case = b"R13,mac-view-isolation-01,MAC-R13-001,synthetic,0,parallel/mac/handoffs/R13.md,PASS ok\n"
        sample = (b"24 accepted metadata reads, four matched data reads, 25 denied object, data or discovery "
                  b"reads, and three empty lists. Count the eight non-forced attempts separately from the "
                  b"eight direct cache-key attempts. current 90, 80, 70, 60, 50 and prior 50, 60, 40, 20, 10 "
                  b"in INR. Totals 350 and 180")
        digest = sha256(review.fixture.encode(SERIES)).hexdigest()
        with patch.object(review, "PIN", sha256(sample).hexdigest()):
            self.assertEqual(review.compare_receipt(sample, header + case, digest)["observations"], 72)
            with self.assertRaisesRegex(ValueError, "viewer_report_changed"):
                review.compare_receipt(sample + b" extra", header + case, digest)
            for wrong in (b"", case * 2, case.replace(b",0,", b",1,"), case.replace(b"PASS", b"HOLD")):
                with self.assertRaisesRegex(ValueError, "viewer_case"):
                    review.compare_receipt(sample, header + wrong, digest)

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
