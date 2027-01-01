"""Synthetic paging expectations for the Mac browser handoff. No database or peer program."""
from unittest import TestCase

from tests.windows import probe_turn_order as control


class TurnOrder(TestCase):
    def test_pending_write_between_pages_has_to_wait_for_refresh(self):
        ordered = list(control.BASE)
        clock, _ = control.traverse(False, 25, 256, through=26)
        self.assertEqual(clock, ordered + [control.PENDING])
        for newest in (False, True):
            expected = ordered[::-1] if newest else ordered
            kept, sizes = control.traverse(newest, 25, 256)
            self.assertEqual(kept, expected)
            self.assertEqual(sizes, [25] * 4)
            self.assertNotIn(control.PENDING, kept)
            latest, _ = control.page(clock, newest=newest, through=25, limit=1)
            self.assertEqual(latest, [control.PENDING if newest else (0, 0)])

    def test_both_directions_seek_last_emitted_pair_inside_a_tie(self):
        for newest in (False, True):
            ordered = sorted(control.BASE, reverse=newest)
            for limit in range(1, 101):
                observed, sizes = control.traverse(newest, limit, 256)
                self.assertEqual(observed, ordered)
                self.assertEqual(len(sizes), (100 + limit - 1) // limit)
            rows, after = control.page(ordered, newest=newest, through=24)
            self.assertEqual(after, rows[-1])
            self.assertEqual(after[0], ordered[25][0])
            self.assertEqual([p for p in ordered[25:] if p[0] == after[0]], ordered[25:28])

    def test_utf8_bytes_can_cut_before_the_item_limit(self):
        cost = len(control.fixture.encode({"input_text": "प" * 8000}))
        self.assertGreater(cost, 24000)
        for newest in (False, True):
            recovered, sizes = control.traverse(newest, 100, cost)
            self.assertEqual(sizes, [43, 43, 14])
            self.assertEqual(recovered, sorted(control.BASE, reverse=newest))
            for count in sizes:
                self.assertLessEqual(control.RESERVE + cost * count + count - 1, control.PAGE)
        item = control.PAGE - control.RESERVE
        self.assertEqual(control.page(control.BASE, newest=False, through=24, size=item), ([(0, 0)], (0, 0)))
        with self.assertRaisesRegex(ValueError, "unrepresentable"):
            control.page(control.BASE, newest=False, through=24, size=item + 1)

    def test_recheck_access_even_if_only_one_item_remains(self):
        for newest in (False, True):
            ordered = sorted(control.BASE, reverse=newest)
            for i in (25, 27, 52, 99):
                kept, _ = control.traverse(newest, 25, 256, revoke=ordered[i])
                self.assertEqual(kept, ordered[:i] + ordered[i+1:])
            kept, sizes = control.traverse(newest, 99, 256, revoke=ordered[-1])
            self.assertEqual(kept, ordered[:-1])
            self.assertEqual(sizes, [99, 0])

    def test_unknown_or_invalid_scope_never_becomes_a_page(self):
        for direction, count in ((None, 1), (0, 2), ("newest", 1), (True, 101), (False, 0), (False, True)):
            with self.assertRaisesRegex(ValueError, "page"):
                control.page(control.BASE, newest=direction, through=24, limit=count)
        with self.assertRaisesRegex(ValueError, "unreviewed_contract"):
            control.contract(b"old", b"unreviewed")
