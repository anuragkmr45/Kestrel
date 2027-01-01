"""K35. Previous readers must never inherit the entire current source inventory."""

from unittest import TestCase
from unittest.mock import patch

from scripts.portable import source_check as audit


class SourceSelection(TestCase):
    def setUp(self):
        self.doc = audit.release()
        self.current = self.doc["inputs"].copy()
        self.prior = self.current.copy()
        for name in (audit.ABSENT, audit.ADDITION):
            del self.prior[name]
        for name in audit.ORIGINALS | set(self.doc["rollback_overlay"]):
            if name in self.prior:
                self.prior[name] = "prior"

    def test_current_and_prior_have_independent_rules(self):
        self.current["apps/web/app/page.tsx"] = "earlier"
        self.assertEqual(audit.compare(self.doc, self.current, self.prior), (77, 4, 7))
        same = "scripts/validation/project.py"
        for a, b in (
            (self.current, self.current),
            (self.current, self.prior | {audit.ABSENT: "prior"}),
            (self.current, self.prior | {audit.ADDITION: "prior"}),
            (self.current, self.prior | {same: "unexpected"}),
            (self.current | {same: "unexpected"}, self.prior),
            (self.current | {"other": "new"}, self.prior),
        ):
            with self.assertRaises(ValueError):
                audit.compare(self.doc, a, b)
        for name in audit.ORIGINALS:
            with self.subTest(original=name), self.assertRaises(ValueError):
                audit.compare(self.doc, self.current, self.prior | {name: self.doc["inputs"][name]})
        for path in self.prior:
            with self.subTest(missing=path), self.assertRaises(ValueError):
                audit.compare(self.doc, self.current, {k: v for k, v in self.prior.items() if k != path})

    def test_metadata_and_content_limits_hold_before_use(self):
        revision = "a" * 40
        good = b"100644 blob " + b"b" * 40 + b" 4\tchecked\0"
        with patch.object(audit, "git", side_effect=[b"commit\n", good, b"data"]):
            self.assertEqual(audit.tree(revision, {"checked"}), {"checked": audit.sha(b"data")})
        for response in (
            [b"tag\n"],
            [b"commit\n", good.replace(b"100644", b"120000")],
            [b"commit\n", good.replace(b" 4", b" 8388609")],
            [b"commit\n", good.replace(b"checked", b"other")],
            [b"commit\n", good, b"short"],
            [b"commit\n", good * 2, b"data"],
        ):
            with (
                self.subTest(case=len(response)),
                patch.object(audit, "git", side_effect=response),
                self.assertRaises(ValueError),
            ):
                audit.tree(revision, {"checked"})
        with patch.object(audit, "git") as git, self.assertRaises(ValueError):
            audit.tree("HEAD", {"checked"})
        git.assert_not_called()
