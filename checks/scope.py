"""K01 development fixture guard. This check can never approve a pilot."""
from datetime import date
from hashlib import sha256
from pathlib import Path
import json

SOURCE = Path(__file__).resolve().parents[1] / "parallel/mac/scope.synthetic.json"
DECISION = SOURCE.parent / "decisions/D01.md"


def check_example(document: dict, case: dict) -> None:
    """Reject a change of scope before using a synthetic example."""
    if (document["decision"], document["status"], document["approver"], document["data"],
        document["production_approval"]) != (
        "D01", "Approved for synthetic development", "Anurag Kumar", "synthetic_only", "Pending"
    ) or document["real_data_authorized"] is not False or document["production_metric_certified"] is not False:
        raise ValueError("Outside D01 synthetic development")
    if document["metric"]["id"] != "net_revenue@5" or case["metric"] != "net_revenue@5":
        raise ValueError("Undefined metric")
    if case["country"] not in document["roles"].get(case["role"], []):
        raise ValueError("Country outside current scope")
    role = document["test_role_classes"][case["role"]]
    if case["question"] not in document["questions_by_role"][role]:
        raise ValueError("Question outside test role")
    if case["population"] not in document["populations"] or case["population"] != "all_permitted":
        raise ValueError("Annual example needs the full permitted population")
    if (case["unit"], case["question"]) != ("INR", "annual_total"):
        raise ValueError("Unsupported example")
    if (date.fromisoformat(case["start"]), date.fromisoformat(case["end_exclusive"])) != (
        date(2025, 1, 1), date(2026, 1, 1)
    ) or case["amount"] != document["regression_inr"]["T1"]:
        raise ValueError("Wrong K01 period or amount")


def check_record() -> None:
    if sha256(SOURCE.read_bytes()).hexdigest() not in DECISION.read_text():
        raise ValueError("Scope revision differs from the D01 record")


def check(document: dict) -> None:
    check_example(document, document["example"])
    if (document["metric"]["calendar"], document["metric"]["timezone"],
        document["metric"]["unit"]) != ("gregorian", "Asia/Kolkata", "INR"):
        raise ValueError("Wrong sales time basis or currency")
    role_map = document["test_role_classes"]
    if (set(role_map) != set(document["roles"]) or
            set(role_map.values()) != set(document["supported_roles"]) or
            set(document["questions_by_role"]) != set(document["supported_roles"])):
        raise ValueError("Incomplete role mapping")
    if document["workload_status"] != "provisional":
        raise ValueError("Workload awaiting measurement")
    for split in (document["languages_percent"], document["peak"]["traffic_percent"]):
        if not all(type(v) is int and v > 0 for v in split.values()) or sum(split.values()) != 100:
            raise ValueError("Invalid workload split")
    workflow = json.loads((SOURCE.parents[2] / "contracts/workflow.json").read_text())
    peak = document["peak"]
    if (peak["warehouse_sessions"] != workflow["limits"]["warehouse_sessions"]
            or peak["parallel_generations"] != workflow["profiles"]["development"]["parallel_generations"]):
        raise ValueError("Pilot resource mismatch")


if __name__ == "__main__":
    check_record()
    check(json.loads(SOURCE.read_text()))
    print("PASS K01 D01 synthetic scope, example and workload. Production pending.")
