"""R15. Read-only topology and receipt checks. Never change a running service."""

import argparse
import json
from dataclasses import dataclass
from itertools import zip_longest

from scripts.portable.images import VARIANTS
from scripts.validation.load_report import read_series
from scripts.validation.project import ROOT

CORE = frozenset(("web", "api", "worker", "control", "warehouse"))
DASHBOARD = frozenset(("bi-adapter", "superset", "bi-db"))
SERVING = frozenset(("gateway", "model"))
PATHS = {
    "direct": CORE,
    "assisted": CORE | SERVING,
    "private_draft": CORE | DASHBOARD,
}
ROLES = CORE | DASHBOARD | SERVING
PROVISIONING = {"migrate", "bi-init", "bi-grants", "bi-check", "mock"}


def require(condition, label):
    if not condition:
        raise ValueError(label)


@dataclass(frozen=True)
class Placement:
    """One replica can depend on several overlapping failure domains."""

    role: str
    replica: str
    domains: frozenset[str]
    target: str | None = None  # Private model replica bound to this gateway.


def pilot():
    # Count the two physical hosts. Treat the intended gateway and model as
    # placed, even though their actual serving qualification is outstanding.
    local = set(VARIANTS["boards"]) - PROVISIONING
    require(local == CORE | DASHBOARD, "review changed application inventory")
    return tuple(
        Placement(role, role, frozenset({host}), "model" if role == "gateway" else None)
        for host, roles in (("application-host", local), ("inference-host", SERVING))
        for role in sorted(roles)
    )


def loss_matrix(placements):
    require(0 < len(placements) <= 1024, "bounded placement")
    names, domains = set(), set()
    targets = set()
    for p in placements:
        require(
            type(p.role) is str
            and p.role in ROLES
            and type(p.replica) is str
            and p.replica not in names
            and isinstance(p.domains, frozenset)
            and 0 < len(p.domains) <= 16
            and all(
                type(k) is str and k.strip() == k and 0 < len(k) <= 64 for k in (p.replica, *p.domains)
            ),
            "invalid or duplicate placement",
        )
        names.add(p.replica)
        domains.update(p.domains)
        if p.role == "gateway":
            require(type(p.target) is str and p.target not in targets, "missing or shared worker")
            targets.add(p.target)
        else:
            require(p.target is None, "only gateways can bind a model")
    require({p.role for p in placements} == ROLES, "missing service")
    require(len(domains) <= 256, "domain bound")
    require(targets <= {p.replica for p in placements if p.role == "model"}, "unknown worker")
    losses = {}
    for domain in sorted(domains):
        remaining = {p.replica: p for p in placements if domain not in p.domains}
        roles = {p.role for p in remaining.values()}
        # A model without its own surviving gateway cannot accept work. The
        # local private pipe offers no cross-pair failover or shared routing.
        intact = sum(p.target in remaining for p in remaining.values() if p.role == "gateway")
        usable = roles if intact else roles - SERVING
        losses[domain] = {
            "surviving_model_replicas": sum(p.role == "model" for p in remaining.values()),
            "intact_pairs": intact,
            "missing_roles": sorted(ROLES - roles),
            "lost_paths": sorted(name for name, need in PATHS.items() if not need <= usable),
        }

    def worst_losses(measure):
        worst = min(row[measure] for row in losses.values())
        return [domain for domain, row in losses.items() if row[measure] == worst]

    return {
        "single_domain_loss": losses,
        "largest_model_losses": worst_losses("surviving_model_replicas"),
        "largest_serving_losses": worst_losses("intact_pairs"),
        "every_route_has_a_survivor": all(not v["lost_paths"] for v in losses.values()),
        "q7": "open",
    }


@dataclass(frozen=True, repr=False)
class Outcome:
    accepted_id: str
    terminal_count: int
    unresolved: int
    duplicate_effects: int


def reconcile(accepted, observed):
    """Compare two independent, sorted streams. Never load a full receipt catalogue."""
    last, total = "", 0
    for key, outcome in zip_longest(accepted, observed):
        require(
            type(key) is str
            and 0 < len(key) <= 128
            and key > last
            and isinstance(outcome, Outcome)
            and key == outcome.accepted_id,
            "missing, extraneous or duplicate admission",
        )
        counts = (outcome.terminal_count, outcome.unresolved, outcome.duplicate_effects)
        require(
            all(type(n) is int for n in counts) and counts == (1, 0, 0),
            "unresolved work or duplicate effect",
        )
        last, total = key, total + 1
    require(total > 0, "missing observations")
    return total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--series")
    parser.add_argument("--expected-sha256")
    args = parser.parse_args()
    report = loss_matrix(pilot())
    if args.series is not None or args.expected_sha256 is not None:
        from re import fullmatch

        require(
            args.series and fullmatch("cpu-load-[a-z0-9_]{8}", args.series) and args.expected_sha256,
            "reviewed CPU series required",
        )
        _, stages = read_series(ROOT / ".private" / args.series, args.expected_sha256)
        report["cpu_only_p95_ms"] = {
            str(users): {k: v["timings"]["complete_ms"]["p95_ms"] for k, v in stats.items()}
            for users, stats, _, _ in stages
        }
    report["independence_unverified"] = ["power", "rack", "network", "storage"]
    report["qualified_model_rate"] = None
    report["drill"] = "not_performed"
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
