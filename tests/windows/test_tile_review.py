"""Compare synthetic tile data and actual rendered geometry without a BI session."""
from copy import deepcopy
from decimal import Decimal
from itertools import permutations
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

from deploy.windows import fixture, tile_preview, tile_review as review


class Tiles(unittest.TestCase):
    def test_each_mac_series_is_compared_independently(self):
        payload = (review.HEADER + "\n|---|---|---|---|\n"
                   "| Vertical grouped bar | 90 80 70 60 50 | 50 60 40 20 10 | 350 and 180 |\n"
                   "| Table | 90 80 70 60 50 | 50 60 40 20 10 | 350 and 180 |\n")
        target = review.reference()
        self.assertEqual(review.compare_tiles(payload.encode(), target), 20)
        for old, new in (("A B C D E", "A B C D F"), ("2025", "2024"), ("Vertical", "Horizontal"),
                         ("Table | 90 80", "Table | 80 90"), ("50 60", "60 50"), ("20 10", "30"),
                         ("350 and 180", "350 and 270"), ("90 80", "90.0 80"), ("50 60", "50 NaN")):
            with self.subTest(old=old), self.assertRaises(ValueError):
                review.compare_tiles(payload.replace(old, new, 1).encode(), target)
        for bad in (payload + payload, payload[:-10], "x" * (review.MAX_REPORT + 1)):
            with self.assertRaises(ValueError):
                review.compare_tiles(bad.encode(), target)

    def test_pinned_mac_observation_is_required(self):
        with (patch.object(review.pilot_gates, "check"), patch.object(review.bi_review, "review"),
              patch.object(review, "frozen"), patch.object(review.coordination, "git", return_value=b"changed"),
              self.assertRaisesRegex(ValueError, "report_pin")):
            review.review_mac()

    def test_two_series_and_fresh_counterexample(self):
        control = review.reference()
        result = review.check_rows(fixture.encode(control))
        self.assertFalse(result["live_access_verified"])
        self.assertEqual(result["totals"], ["350.00", "180.00"])
        self.assertEqual(control["independent_ranking"][0], ["F", "100.00"])
        self.assertEqual(control["tiles"][0]["rows"][-1], ["E", "50.00", "10.00"])
        self.assertEqual([row["kind"] for row in control["tiles"]], ["bar", "table"])

    def test_binding_and_privacy(self):
        for field, changed in (("owner_only", False), ("published", True), ("disposable", 1),
                               ("authorized", False), ("persistent_writes", 1), ("persistent_writes", False),
                               ("country", "other"), ("unit", "other"), ("metric", "net_revenue@6"),
                               ("years", [2024, 2025]), ("years", [2024, 2024]), ("parent", "T3"),
                               ("population", "rank"), ("snapshot", "changed"), ("members_from", "fresh"),
                               ("dataset", "another"), ("raw", "unexpected")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                review.check_rows(fixture.encode({**review.reference(), field: changed}))

    def test_aligned_reorder_in_every_tile_cannot_change_the_inspected_rank(self):
        """MAC-K32-006. Two mutually consistent views can still show the wrong cohort order."""
        report = review.reference()
        rows = report["tiles"][0]["rows"]
        product, current, prior = rows[2]
        self.assertEqual((product, current, prior, Decimal(current) - Decimal(prior)),
                         ("C", "70.00", "40.00", Decimal("30.00")))
        refused = 0
        for order in permutations(rows):
            for tile in report["tiles"]:
                tile["rows"] = list(order)
            if list(order) == rows:
                review.check_rows(fixture.encode(report))
            else:
                with self.assertRaisesRegex(ValueError, "tile_mismatch"):
                    review.check_rows(fixture.encode(report))
                refused += 1
        self.assertEqual(refused, 119)

    def test_equal_totals_do_not_allow_reordered_or_reassigned_values(self):
        for index in (0, 1):
            for variant in ("swap", "value", "duplicate", "missing", "totals", "shape", "type", "third", "tie"):
                report = review.reference()
                tile = report["tiles"][index]
                rows = tile["rows"]
                if variant == "swap":
                    rows[1], rows[2] = rows[2], rows[1]
                elif variant == "value":
                    rows[0][2], rows[1][2] = rows[1][2], rows[0][2]
                elif variant == "duplicate":
                    rows[1][0] = rows[0][0]
                elif variant == "missing":
                    rows.pop()
                elif variant == "totals":
                    tile["totals"][1] = "270.00"
                elif variant == "shape":
                    tile["orientation"] = "horizontal"
                elif variant == "type":
                    rows[1][2] = 60
                elif variant == "third":
                    report["tiles"].append(deepcopy(tile))
                else:
                    rows[4][0] = "F"
                with self.subTest(index=index, variant=variant), self.assertRaises(ValueError):
                    review.check_rows(fixture.encode(report))

    def test_unknown_media_and_duplicate_json_rejected(self):
        for raw in (b"[]", b"{" + b" " * review.MAX_REPORT + b"}", b'{"k":1,"k":2}', b'{"k":NaN}'):
            with self.assertRaises(ValueError):
                review.check_rows(raw)
        with patch.object(review, "SALES", "0" * 64), self.assertRaisesRegex(ValueError, "source_drift"):
            review.reference()
        with (patch.object(review.pilot_gates, "check", side_effect=ValueError("held")) as gate,
              self.assertRaisesRegex(ValueError, "held")):
            review.review(review.JOINT)
        gate.assert_called_once_with("K28")

    def test_rendered_positions_table_and_totals(self):
        root = ElementTree.fromstring(tile_preview.render())
        self.assertEqual(len(root.findall(".//table")), 1)
        self.assertEqual(len(root.findall(".//{*}svg")), 1)
        self.assertIn("Synthetic reference only", "".join(root.itertext()))
        self.assertIsNone(root.find(".//script"))
        self.assertFalse(any(set(node.attrib) & {"src", "href"} for node in root.iter()))
        chart = root.findall(".//{*}rect")
        expected = review.reference()["tiles"][0]["rows"]
        rows = [[cell.text for cell in line] for line in root.findall(".//tbody/tr")]
        self.assertEqual(rows, expected)
        self.assertEqual([cell.text for cell in root.findall(".//tfoot/tr/td")], ["350.00", "180.00"])
        self.assertEqual(len(chart), 10)
        self.assertEqual([r.text for r in root.findall(".//{*}text[@class='product']")], list("ABCDE"))
        for i, row in enumerate(rows):
            for yr, css in enumerate(("current", "previous")):
                rect = chart[2 * i + yr]
                height = int(rect.get("height"))
                self.assertEqual(height + int(rect.get("y")), 256)
                self.assertEqual(rect.get("class"), css)
                self.assertEqual(f"{height/2:.2f}", row[yr + 1])

    def test_preview_never_overwrites_changed_content(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(tile_preview.runtime_log, "evidence",
                                                               return_value=Path(tmp).resolve()):
            name = tile_preview.write()
            self.assertEqual(tile_preview.write(), name)
            path = Path(tmp) / name
            path.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "preview_mismatch"):
                tile_preview.write()
            self.assertEqual(path.read_bytes(), b"changed")
