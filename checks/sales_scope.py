"""Check K10 source or K37 pilot eligibility. Never grants rollout approval."""
import argparse
import json
from pathlib import Path

from src.kestrel.domain.sales import SyntheticSales

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "analytics/sales/restriction.json"


def check(manifest: dict, *, dataset: str, environment: str) -> SyntheticSales:
    scope = json.loads((ROOT / "parallel/mac/scope.synthetic.json").read_text())
    metric = scope["metric"]
    policy = SyntheticSales(manifest["snapshot_hours"], manifest["result_hours"])
    policy.require_scope(dataset=dataset, environment=environment, metric=manifest["metric"])
    if manifest != {
        "id": "R01-sales-v1", "owner": scope["approver"], "decision": "D02",
        "data_class": dataset, "metric": metric["id"], "currency": metric["unit"],
        "calendar": metric["calendar"], "timezone": metric["timezone"], "grain": metric["grain"],
        "late_refund": "original_business_day_new_snapshot",
        "scope_by_role": {r: markets for r, markets in scope["roles"].items() if markets},
        "snapshot_hours": policy.snapshot_hours, "result_hours": policy.result_hours,
    }:
        raise PermissionError("Sales manifest differs from D01/D02")
    return policy


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--dataset", required=True)
    args.add_argument("--environment", required=True)
    options = args.parse_args()
    try:
        check(json.loads(MANIFEST.read_text()), dataset=options.dataset, environment=options.environment)
    except (KeyError, TypeError, ValueError, PermissionError):
        args.error("Outside R01 synthetic restriction")
    print("PASS R01 synthetic restriction only. Production approval pending.")
