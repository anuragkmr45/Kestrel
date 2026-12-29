"""MAC-R15-001. Read-only, synthetic Windows serving placements. No service or outage."""
from unittest import TestCase

from checks import capacity
from deploy.windows import fixture
from deploy.windows.gpu_kit import require


def survivors(gateways, workers):
    """Count only intact bindings. A Windows gateway uses its own worker's private pipe."""
    require(type(gateways) is dict and type(workers) is dict and 0 < len(workers) <= 512
            and gateways.keys() == workers.keys(), "missing_binding")
    pairs = []
    for name, worker in workers.items():
        gateway = gateways[name]
        require(all(type(group) is frozenset and 1 <= len(group) <= 16 for group in (gateway, worker))
                and all(type(tag) is str and 0 < len(tag) <= 64 and tag.strip() == tag
                        for tag in (name, *worker, *gateway)), "missing_dependencies")
        # One loss can remove both halves of the same replica. Count it once.
        pairs.append(worker | gateway)
    dependencies = frozenset.union(*pairs)
    require(len(dependencies) <= 256, "domain_bound")
    return {d: sum(d not in pair for pair in pairs) for d in dependencies}


class ServiceExposure(TestCase):
    def test_only_planned_worker_has_no_surviving_gateway_or_model(self):
        local = frozenset({"inference-host"})
        result = survivors({"one": local | {"route", "trust"}}, {"one": local | {"storage", "gpu"}})
        self.assertEqual(result, dict.fromkeys(("inference-host", "route", "trust", "storage", "gpu"), 0))

    def test_roles_can_survive_with_no_usable_binding(self):
        # Losing a common dependency isolates the first gateway and the second worker.
        # The two components left have never been paired to one another.
        gates = {"a": frozenset({"A", "shared"}), "b": frozenset({"B"})}
        models = {"a": frozenset({"A"}), "b": frozenset({"B", "shared"})}
        self.assertEqual(sum("shared" not in s for s in gates.values()), 1)
        self.assertEqual(sum("shared" not in s for s in models.values()), 1)
        self.assertEqual(survivors(gates, models), {"A": 1, "B": 1, "shared": 0})

    def test_overlapping_dependencies_can_change_every_worst_loss(self):
        sample = capacity.read(fixture.ROOT / "examples" / "capacity.json")
        sized = capacity.calculate(sample)
        self.assertEqual(sized["minimum_healthy_replicas"], 3)
        hosts = {f"{rack}-{n}": frozenset({rack, f"{rack}-{n}"})
                 for rack, count in sample["replicas_by_fault_domain"].items() for n in range(count)}
        original = survivors(hosts, hosts)
        self.assertEqual({k for k, n in original.items() if n == min(original.values())}, {"rack-a", "rack-b"})
        self.assertEqual(min(original.values()), sized["minimum_healthy_replicas"])
        routed = {name: domains | {"route"} for name, domains in hosts.items()}
        changed = survivors(routed, hosts)
        self.assertEqual([k for k, n in changed.items() if n == 0], ["route"])
        self.assertEqual({k: changed[k] for k in original}, original)

    def test_incomplete_or_unbounded_dependency_maps_hold(self):
        valid = {"one": frozenset({"domain"})}
        for invalid in ({}, {"other": valid["one"]}, {"one": frozenset()}, {"one": "domain"},
                        {"one": frozenset({" "})}, {"one": frozenset(str(i) for i in range(17))}):
            with self.assertRaises(ValueError):
                survivors(valid, invalid)
            with self.assertRaises(ValueError):
                survivors(invalid, valid)
