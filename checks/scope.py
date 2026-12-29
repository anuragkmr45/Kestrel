"""K01 development fixture guard. This check can never approve a pilot."""
from datetime import date
from pathlib import Path
import json

SOURCE = Path(__file__).resolve().parents[1] / "parallel/mac/scope.synthetic.json"


def check_example(document: dict, case: dict) -> None:
    """Reject a change of scope before using a synthetic example."""
    if (document["status"], document["approver"], document["data"]) != (
        "proposed", None, "synthetic_only"
    ):
        raise ValueError("The development fixture cannot grant approval")
    if document["metric"]["id"] != "net_revenue@5" or case["metric"] != "net_revenue@5":
        raise ValueError("Undefined metric")
    if case["country"] not in document["roles"].get(case["role"], []):
        raise ValueError("Country outside current scope")
    if case["question"] not in document["questions"]:
        raise ValueError("Unknown question")
    if case["population"] not in document["populations"] or case["population"] != "all_permitted":
        raise ValueError("Annual example needs the full permitted population")
    if (case["unit"], case["question"]) != ("INR", "annual_total"):
        raise ValueError("Unsupported example")
    if date.fromisoformat(case["start"]) >= date.fromisoformat(case["end_exclusive"]):
        raise ValueError("Invalid half-open period")


def check(document: dict) -> None:
    check_example(document, document["example"])
    for split in (document["languages_percent"], document["peak"]["traffic_percent"]):
        if not all(type(v) is int and v > 0 for v in split.values()) or sum(split.values()) != 100:
            raise ValueError("Invalid workload split")
    workflow = json.loads((SOURCE.parents[2] / "contracts/workflow.json").read_text())
    peak = document["peak"]
    if (peak["warehouse_sessions"] != workflow["limits"]["warehouse_sessions"]
            or peak["parallel_generations"] != workflow["profiles"]["development"]["parallel_generations"]):
        raise ValueError("Pilot resource mismatch")


if __name__ == "__main__":
    check(json.loads(SOURCE.read_text()))
    print("PASS K01 development example and workload. D01 still requires a named PM.")
