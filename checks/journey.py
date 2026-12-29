"""K04 frozen oracle. No application imports or model calls."""
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "eval/sales/v1"


def frozen(directory: Path = ROOT) -> dict:
    digests = (directory / "SHA256SUMS").read_text().splitlines()

    def read(name):
        raw = (directory / name).read_bytes()
        if f"{sha256(raw).hexdigest()}  {name}" not in digests:
            raise ValueError("Fixture digest mismatch")
        return json.loads(raw)

    data = read("critical.json")
    splits = read("families.json")
    if set(splits) != {"development", "validation", "holdout"} or not all(splits.values()):
        raise ValueError("Missing split")
    names = [item["family"] for group in splits.values() for item in group]
    if len(names) != len(set(names)) or data["family"] not in {
        item["family"] for item in splits["validation"]
    }:
        raise ValueError("Family overlap or misassignment")
    return data


def expected(data: dict) -> dict:
    """Resolve reference labels without following any observed links."""
    out = {}
    for case in data["turns"] + data["paired"]:
        value = deepcopy(case["expected"])
        if "state" in value:
            value["state"] = data["context"] | value["state"]
        if "state_from" in value:
            parent = out[value["state_from"]]
            for key in ("state", "columns", "rows"):
                if key in parent:
                    value[key] = deepcopy(parent[key])
        if "series" in value:
            value["tile_rows"] = [
                [line[0], line[1], other[1]]
                for line, other in zip(out["T3"]["rows"], out["T4"]["rows"], strict=True)
            ]
        if case["id"] in out:
            raise ValueError("Duplicate case")
        out[case["id"]] = value
    return out


def score(reference: dict, observed: dict) -> dict:
    """Exact projected JSON. Return IDs and counters only, never output rows or prompts."""
    def same(a, b):
        return json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(b, sort_keys=True, allow_nan=False)

    matched = total = 0
    failed = []
    for case, gold in reference.items():
        actual = observed.get(case)
        if not same(gold, actual):
            failed.append(case)
        state = actual.get("state") if isinstance(actual, dict) else None
        for field, expected_value in gold.get("state", {}).items():
            total += 1
            if isinstance(state, dict) and field in state and same(expected_value, state[field]):
                matched += 1
    extra = len(set(observed) - set(reference))
    return {"failed": failed, "unexpected_cases": extra, "state_matched": matched,
            "state_total": total, "passed": not failed and not extra}


def verify() -> None:
    reference = expected(frozen())
    if list(reference) != ["T1", "T2", "T3", "T4", "T5", "T6", "T7", "fresh", "regional", "edit"]:
        raise ValueError("Journey case list")
    for key, total in (("T1", 400), ("T3", 350), ("T4", 180), ("fresh", 270)):
        case = reference[key]
        if Decimal(case["total"]) != total or (
            key != "T1" and sum(Decimal(row[1]) for row in case["rows"]) != total
        ):
            raise ValueError("Fixture total")
    print("PASS K04 frozen critical journey and three paired cases. No application run.")


if __name__ == "__main__":
    verify()
