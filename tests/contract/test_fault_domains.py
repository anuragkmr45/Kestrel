"""Offline R15 design checks. No provisioning or outage action."""

import unittest
from dataclasses import replace
from unittest.mock import patch

from scripts.validation.failover import Outcome, Placement, loss_matrix, pilot, reconcile


class FailureExposure(unittest.TestCase):
    def test_single_host_failure_has_no_second_gpu_or_app(self):
        view = loss_matrix(pilot())
        self.assertEqual(view["q7"], "open")
        self.assertFalse(view["every_route_has_a_survivor"])
        self.assertEqual(view["largest_model_losses"], ["inference-host"])
        matrix = view["single_domain_loss"]
        self.assertEqual(matrix["inference-host"]["lost_paths"], ["assisted"])
        self.assertEqual(matrix["inference-host"]["surviving_model_replicas"], 0)
        self.assertEqual(
            matrix["application-host"]["lost_paths"], ["assisted", "direct", "private_draft"]
        )
        with (
            patch("scripts.validation.failover.VARIANTS", {"boards": {"web": "web"}}),
            self.assertRaises(ValueError),
        ):
            pilot()

    def test_common_switch_defeats_otherwise_distinct_hosts(self):
        copies = [
            Placement(p.role, p.role + side, frozenset({side}))
            for side in ("one", "two")
            for p in pilot()
        ]
        both = loss_matrix(copies)
        self.assertTrue(both["every_route_has_a_survivor"])
        self.assertEqual(both["largest_model_losses"], ["one", "two"])
        self.assertEqual(both["q7"], "open")
        shared = [
            replace(p, domains=p.domains | {"switch"}) if p.role in {"model", "gateway"} else p
            for p in copies
        ]
        blocked = loss_matrix(shared)
        self.assertEqual(blocked["largest_model_losses"], ["switch"])
        self.assertFalse(blocked["every_route_has_a_survivor"])
        self.assertEqual(blocked["single_domain_loss"]["switch"]["lost_paths"], ["assisted"])

    def test_gateway_loss_matters_with_model_remaining(self):
        original = pilot()
        view = loss_matrix(original + (Placement("model", "second", frozenset({"independent"})),))
        lost = view["single_domain_loss"]["inference-host"]
        self.assertEqual(lost["surviving_model_replicas"], 1)
        self.assertEqual(lost["missing_roles"], ["gateway"])
        self.assertEqual(lost["lost_paths"], ["assisted"])

    def test_duplicate_unplaced_or_absent_replica(self):
        original = pilot()
        for wrong in (
            original[:-1],
            original + original[:1],
            original + (Placement("model", "unplaced", frozenset()),),
        ):
            with self.assertRaises(ValueError):
                loss_matrix(wrong)


class Reconciliation(unittest.TestCase):
    def test_sorted_streams_support_many_positions(self):
        n = 100000
        receipts = (f"t{i:06}" for i in range(n))
        observations = (Outcome(f"t{i:06}", 1, 0, 0) for i in range(n))
        self.assertEqual(reconcile(receipts, observations), n)

    def test_missing_foreign_or_multiple_settlements_hold(self):
        one = Outcome("1", 1, 0, 0)
        two = replace(one, accepted_id="2")
        for offered, outcomes in (
            ([], []),
            (["1"], []),
            ([], [one]),
            (["2"], [one]),
            (["1", "2"], [one, one]),
            (["2", "1"], [two, one]),
            (["1", "1"], [one, one]),
            (["1"], [replace(one, terminal_count=True)]),
            (["1"], [replace(one, terminal_count=2)]),
            (["1"], [replace(one, unresolved=1)]),
            (["1"], [replace(one, duplicate_effects=1)]),
        ):
            with self.assertRaises(ValueError):
                reconcile(offered, outcomes)
