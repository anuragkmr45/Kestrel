"""Offline R15 design checks. No provisioning or outage action."""

import json
import unittest
from dataclasses import replace
from unittest.mock import patch

from scripts.validation.failover import Outcome, Placement, loss_matrix, pilot, reconcile
from scripts.validation.project import ROOT


class FailureExposure(unittest.TestCase):
    def test_single_host_failure_has_no_second_gpu_or_app(self):
        view = loss_matrix(pilot())
        self.assertEqual(view["q7"], "open")
        self.assertFalse(view["every_route_has_a_survivor"])
        self.assertEqual(view["largest_model_losses"], ["inference-host"])
        self.assertEqual(view["largest_serving_losses"], ["inference-host"])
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
            Placement(
                p.role, p.role + side, frozenset({side}), "model" + side if p.role == "gateway" else None
            )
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
        self.assertEqual(lost["intact_pairs"], 0)
        self.assertEqual(lost["missing_roles"], ["gateway"])
        self.assertEqual(lost["lost_paths"], ["assisted"])

    def test_crossed_loss_keeps_each_role_but_no_bound_pair(self):
        copies = []
        for side, blocked in (("a", "gateway"), ("b", "model")):
            for p in pilot():
                dependencies = {side, "shared"} if p.role == blocked else {side}
                copies.append(
                    Placement(
                        p.role,
                        p.role + side,
                        frozenset(dependencies),
                        "model" + side if p.role == "gateway" else None,
                    )
                )
        view = loss_matrix(copies)
        self.assertEqual(view["largest_model_losses"], ["a", "b", "shared"])
        self.assertEqual(view["largest_serving_losses"], ["shared"])
        self.assertFalse(view["every_route_has_a_survivor"])
        lost = view["single_domain_loss"]["shared"]
        self.assertEqual(lost["missing_roles"], [])
        self.assertEqual(lost["intact_pairs"], 0)
        self.assertEqual(lost["lost_paths"], ["assisted"])

    def test_capacity_example_needs_the_gateway_too(self):
        ranks = json.loads((ROOT / "examples/capacity.json").read_bytes())["replicas_by_fault_domain"]
        fleet = [p for p in pilot() if p.role not in ("gateway", "model")]
        for rack, count in ranks.items():
            for n in range(count):
                name = f"{rack}-{n}"
                domains = frozenset({name, rack})
                fleet.append(Placement("model", name, domains))
                fleet.append(Placement("gateway", name + "-gw", domains, name))
        view = loss_matrix(fleet)
        self.assertEqual(view["largest_serving_losses"], ["rack-a", "rack-b"])
        self.assertEqual(view["single_domain_loss"]["rack-a"]["intact_pairs"], 3)
        routed = [replace(p, domains=p.domains | {"route"}) if p.role == "gateway" else p for p in fleet]
        view = loss_matrix(routed)
        self.assertEqual(view["largest_serving_losses"], ["route"])
        self.assertEqual(view["single_domain_loss"]["route"]["surviving_model_replicas"], 5)
        self.assertEqual(view["single_domain_loss"]["route"]["intact_pairs"], 0)

    def test_missing_misdirected_and_duplicate_binding_hold(self):
        original = list(pilot())
        gateway = next(p for p in original if p.role == "gateway")
        for target in (None, "unknown", "worker", "gateway"):
            case = [replace(p, target=target) if p is gateway else p for p in original]
            with self.assertRaises(ValueError):
                loss_matrix(case)
        with self.assertRaises(ValueError):
            loss_matrix(original + [replace(gateway, replica="second-gateway")])
        with self.assertRaises(ValueError):
            loss_matrix(original + [Placement("api", "misplaced", frozenset({"site"}), "model")])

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
