"""A confirmed checkpoint never crosses an unresolved change implicitly."""

import unittest
from contextlib import nullcontext
from dataclasses import replace
from unittest.mock import MagicMock, patch

from apps.interactive.context import memory
from apps.interactive.planning import validated_plan
from apps.interactive.query import Clarify
from tests.contract.test_obligations import candidate, prepare


class InterruptedTests(unittest.TestCase):
    def recall(self, last, recent=(), *, position=3, parent=None):
        db = MagicMock()
        db.execute.return_value.fetchone.side_effect = [
            last,
            ({"summary": "branch"}, 4, 5, 6, True),
        ]
        db.execute.return_value.fetchall.return_value = list(recent)
        claim = {
            "policy_revision": 4,
            "scope_version": 5,
            "catalogue_id": 6,
            "thread_id": "example",
            "position": position,
            "parent_id": parent,
            "focus": None,
        }
        with patch("apps.interactive.context.scoped", return_value=nullcontext(db)):
            result = memory(None, None, claim)
        return result, db.execute.call_count

    def test_stop_before_implicit_branch_or_history_lookup(self):
        for phase in ("clarify", "unsupported", "cancelled", "failed", "unknown"):
            result, calls = self.recall((None, 4, 5, 6, True, phase))
            self.assertEqual(result, (None, "", [], True))
            self.assertEqual(calls, 1)
        for scope in [
            (3, 5, 6, True),
            (4, 3, 6, True),
            (4, 5, 3, True),
            (4, 5, 6, False),
        ]:
            result, _ = self.recall(({"summary": "old"}, *scope, "answered"))
            self.assertEqual(result, (None, "", [], True))

    def test_recovery_and_explicit_branch(self):
        prior = {"summary": "live"}
        for phase in ("clarify", "unsupported", "failed", "cancelled"):
            result, _ = self.recall(
                (prior, 4, 5, 6, True, "answered"),
                [("new", "answered"), ("unresolved", phase), ("old", "answered")],
            )
            self.assertEqual(result, (prior, "live", ["new"], False))
        result, _ = self.recall(None, position=1, parent="accepted")
        self.assertEqual(result, ({"summary": "branch"}, "branch", [], False))

    def test_focus_change_drops_old_checkpoint_and_history(self):
        # The user has moved from one authorized source to another. Even though
        # the old turn was answered under the same policy/catalogue versions,
        # its filters and summary must not leak into the new source context.
        old = {
            "summary": "old source summary",
            "state": {"bindings": {"t1": ["t", 41]}, "plan": {"source": "t1"}},
        }
        db = MagicMock()
        db.execute.return_value.fetchone.return_value = (old, 4, 5, 6, True, "answered")
        db.execute.return_value.fetchall.return_value = [("old source question", "answered")]
        claim = {
            "policy_revision": 4,
            "scope_version": 5,
            "catalogue_id": 6,
            "thread_id": "example",
            "position": 3,
            "parent_id": None,
            "focus": 52,
        }
        with patch("apps.interactive.context.scoped", return_value=nullcontext(db)):
            result = memory(None, None, claim)
        self.assertEqual(result, (None, "", [], False))
        self.assertEqual(db.execute.call_count, 2)

    def test_verify_fresh_intent_after_a_gap(self):
        for text in (
            "Count those claims by division",
            "Same count of claims by division",
            "By division",
        ):
            ctx, frag = prepare(text)
            raw = candidate(ctx, groups=["c3"], measure=("t1", "count"))
            with self.assertRaises(Clarify):
                validated_plan(raw, ctx, replace(frag, interrupted=True))
        ctx, frag = prepare("Count claims by division")
        raw = candidate(ctx, groups=["c3"], measure=("t1", "count"))
        self.assertEqual(
            validated_plan(raw, ctx, replace(frag, interrupted=True))[2].dimensions,
            ["c3"],
        )
