"""Loss immediately after a synthetic private chart create. In-memory only, no BI credentials or writes."""
from dataclasses import replace
import unittest

from deploy.windows import draft_review as d


class LostReply(unittest.TestCase):
    def test_reject_unreviewed_observation_and_unrelated_run(self):
        with self.assertRaisesRegex(ValueError, "loss_report"):
            d.observations(b"unreviewed")
        header = ("run_id,case_id,fixture_revision,role_class,unexpected_effects,"
                  "observed_result_ref,verdict\n")
        row = "mac-draft-loss-01,R12,MAC-R12-001,synthetic,0," + d.REPORT + ",PASS comparison\n"
        reference = dict(compared_values=20, totals=["350.00", "180.00"],
                         independent_total="270.00", writes_enabled=False)
        self.assertEqual(d.compare_case((header + row).encode(), reference), "mac-draft-loss-01")
        for body in ("", row * 2, row.replace("R12", "K28"), row.replace("PASS", "FAIL"),
                     row.replace("synthetic", "other"), row.replace(",0,", ",1,")):
            with self.assertRaises(ValueError):
                d.compare_case((header + body).encode(), reference)
        for drift in (dict(compared_values=10), dict(totals=["350.00", "270.00"]),
                      dict(writes_enabled=True), dict(independent_total="180.00")):
            with self.assertRaisesRegex(ValueError, "retained_series"):
                d.compare_case((header + row).encode(), reference | drift)

    def setUp(self):
        self.key = d.Binding("chart", "6.1.0", "a" * 64, "b" * 64, "c" * 64, "d" * 64)
        self.item = d.Found(self.key, True, 403, 0, 0, 0, False, 0)
        self.events = []
        self.objects = []

    def drop(self):
        self.events.append("dispatching")
        self.objects.append(self.item)
        raise ConnectionAbortedError

    def inspect(self):
        self.events.append("reserved")
        try:
            self.drop()
        except ConnectionAbortedError:
            self.events.append("unknown")
        return d.Inspection(reserved=self.key, dispatched=self.key, phases=tuple(self.events),
                            dispatches=self.events.count("dispatching"), retries=0, durable_writes=0, publications=0,
                            disposable=True, reply_lost=True, owner_authenticated=True, viewer_authenticated=True,
                            authority_current=True, lookup_complete=True, found=tuple(self.objects),
                            independent_lookup=True)

    def test_repeated_inspection_cannot_redispatch_or_publish(self):
        evidence = self.inspect()
        self.assertEqual([d.review(evidence) for _ in range(5)], ["unique_private_match"] * 5)
        self.assertEqual(self.objects, [self.item])
        self.assertEqual(self.events, ["reserved", "dispatching", "unknown"])
        self.assertFalse(self.objects[0].published)

    def test_incomplete_and_duplicate_matches_never_authorize_retry(self):
        row = self.inspect()
        for found in ((), (self.item, self.item), (replace(self.item, owner_read=False),)):
            self.assertEqual(d.review(replace(row, found=found)), "inspect_manually")
        for field in ("marker", "source", "owner", "desired", "version", "kind"):
            candidate = replace(self.item, binding=replace(self.key, **{field: "changed"}))
            self.assertEqual(d.review(replace(row, found=(candidate,))), "inspect_manually")
        for key in ("authority_current", "lookup_complete", "independent_lookup"):
            self.assertEqual(d.review(replace(row, **{key: False})), "inspect_manually")
        with self.assertRaisesRegex(ValueError, "lookup_bound"):
            d.review(replace(row, found=(self.item,) * 3))

    def test_unverified_or_broader_access_never_matches(self):
        row = self.inspect()
        for field, val in (("published", True), ("recipients", 1), ("viewer_status", 401),
                           ("viewer_status", 200), ("viewer_rows", 1), ("viewer_discovery", 1),
                           ("viewer_rows", False), ("viewer_status", 403.0), ("viewer_details", 1)):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "private_visibility"):
                d.review(replace(row, found=(replace(self.item, **{field: val}),)))
        for field in ("viewer_authenticated", "owner_authenticated"):
            with self.assertRaisesRegex(ValueError, "access_unverified"):
                d.review(replace(row, **{field: False}))

    def test_rebinding_duplicate_dispatch_and_durable_effects_are_rejected(self):
        row = self.inspect()
        for change in (dict(dispatched=replace(self.key, marker="e" * 64)), dict(disposable=False),
                       dict(phases=("dispatching", "unknown")), dict(dispatches=True), dict(reply_lost=False),
                       dict(durable_writes=1), dict(publications=1), dict(retries=1), dict(dispatches=2)):
            with self.assertRaisesRegex(ValueError, "write_or_retry"):
                d.review(replace(row, **change))
        with self.assertRaisesRegex(ValueError, "draft_binding"):
            d.review(replace(row, reserved=replace(self.key, marker="title")))
        self.assertEqual(d.controls(), dict(synthetic=True, live_effects=0, matched=1, held=10, rejected=12))
