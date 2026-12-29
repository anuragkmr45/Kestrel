"""Validate the Kestrel kit locally, without an API, inference server or live data."""
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
import csv
import json
import re
import sys

# Direct invocation must not expose checks/queue.py as the standard library
# queue module to optional HTTP transports used by the OpenAPI validator.
ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__" and not __package__:
    if sys.path and Path(sys.path[0]).resolve() == ROOT / "checks":
        sys.path.pop(0)
    sys.path.insert(0, str(ROOT))

from jsonschema import Draft202012Validator, FormatChecker
from openapi_spec_validator import validate
import yaml

def unique(pairs):
    obj = {}
    for name, value in pairs:
        if name in obj:
            raise ValueError(f"Duplicate key {name}")
        obj[name] = value
    return obj


class StrictLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        return unique(self.construct_pairs(node, deep=deep))


def load(name):
    return json.loads((ROOT / name).read_text(), object_pairs_hook=unique)


def check(condition, message):
    if not condition:
        raise ValueError(message)


spec = yaml.load((ROOT / "contracts/openapi.yaml").read_text(), Loader=StrictLoader)
schemas = spec["components"]["schemas"]


def validator(name):
    return Draft202012Validator(
        {"components": spec["components"], "$ref": f"#/components/schemas/{name}"},
        format_checker=FormatChecker(),
    )


def dereference(item):
    if "$ref" in item:
        node = spec
        for token in item["$ref"].split("/")[1:]:
            node = node[token]
        return node
    return item


# Independent business expectations for the paired India T4/T5 journey.
R3 = "00000000-0000-4000-8000-000000000013"
R4 = "00000000-0000-4000-8000-000000000014"
PERIOD = {"start": "2024-01-01", "end_exclusive": "2025-01-01"}
ANALYSIS = {
    "metric": "net_revenue", "metric_revision": 5, "calendar": "gregorian",
    "reporting_timezone": "Asia/Kolkata", "currency": "INR", "period": PERIOD,
    "population": "fixed", "cohort": {"result_id": R3, "mode": "fixed"},
    "dimensions": ["product_id"],
    "filters": [{"field": "country", "operator": "eq", "values": ["India"]}],
}
COLUMNS = [{"name": "product_id", "type": "text"},
           {"name": "net_revenue", "type": "decimal", "unit": "INR"}]
ROWS = [["A", "50.00"], ["B", "60.00"], ["C", "40.00"], ["D", "20.00"], ["E", "10.00"]]


def verify_business(exchanges):
    turns = [e["response"]["payload"] for e in exchanges if e["operationId"] == "getTurn"
             and e["response"]["payload"]["status"] == "succeeded"]
    page = next(e["response"]["payload"] for e in exchanges if e["operationId"] == "getResult")
    check([t["committed_version"] for t in turns] == [4, 5], "Expected T4 and T5")
    check(exchanges[0]["request"]["payload"]["referenced_result_id"] == R3, "Wrong T3 source")
    check(all(t["analysis"] == ANALYSIS and t["result_id"] == R4 for t in turns + [page]),
          "T4/T5 business meaning or result changed")
    check(page["columns"] == COLUMNS and page["rows"] == ROWS, "Wrong ordered values or measure")
    check("INR 180" in turns[0]["answer"], "Wrong T4 answer")
    return page


def verify_mutations(exchanges):
    for field, bad in [("period", {"start": "2023-01-01", "end_exclusive": "2024-01-01"}),
                       ("currency", "USD"), ("filters", []), ("metric_revision", 4),
                       ("reporting_timezone", "UTC"), ("calendar", "fiscal")]:
        changed = deepcopy(exchanges)
        for item in changed:
            payload = item["response"]["payload"]
            if "analysis" in payload:
                payload["analysis"][field] = bad
        expect_rejection(changed)
    for field, bad in [("columns", [COLUMNS[0], COLUMNS[1] | {"name": "gross_revenue"}]),
                       ("rows", [["A", "60.00"], ["B", "50.00"], *ROWS[2:]]),
                       ("analysis", ANALYSIS | {"metric": "gross_revenue"})]:
        changed = deepcopy(exchanges)
        page = next(e for e in changed if e["operationId"] == "getResult")
        page["response"]["payload"][field] = bad
        expect_rejection(changed)


def expect_rejection(exchanges):
    try:
        verify_business(exchanges)
    except ValueError:
        return
    raise AssertionError("A wrong business answer passed")


def verify_examples():
    validate(spec)
    operations = {}
    for path in spec["paths"].values():
        for op in path.values():
            if "operationId" in op:
                operations[op["operationId"]] = op
    check(len(operations) == 15, "Unexpected API operation count")
    exchanges = load("examples/api/cohort.json")
    for example in exchanges:
        op = operations[example["operationId"]]
        if "request" in example:
            req = example["request"]
            expected = op["requestBody"]["content"]["application/json"]["schema"]
            check(expected["$ref"].endswith("/" + req["schema"]), "Wrong request contract")
            validator(req["schema"]).validate(req["payload"])
        response = example["response"]
        declared = dereference(op["responses"][str(example["status"])])
        names = [item["schema"].get("$ref", "").split("/")[-1] for item in declared["content"].values()]
        check(response["schema"] in names, "Wrong response contract")
        validator(response["schema"]).validate(response["payload"])
    page = verify_business(exchanges)
    verify_mutations(exchanges)
    check("".join(row[0] for row in page["rows"]) == "ABCDE", "Cohort order changed")
    check(sum(Decimal(row[1]) for row in page["rows"]) == 180, "Expected INR 180")
    check(all(len(row) == len(page["columns"]) for row in page["rows"]), "Row width mismatch")
    first = exchanges[0]["request"]["payload"]
    for mutation in [{"tenant_id": "untrusted"}, {"expected_version": -1}, {"text": ""}]:
        check(not validator("CreateTurn").is_valid(first | mutation), "Bad createTurn accepted")
    print(f"PASS {len(operations)} operations, {len(schemas)} schemas, {len(exchanges)} exchanges")
    return page


def verify_workflow():
    wf = load("contracts/workflow.json")
    check(wf["limits"]["checkpoint_bytes_exclusive"] == 65536
          and wf["limits"]["page_bytes"] == 1048576
          and wf["limits"]["warehouse_submissions_per_analysis"] == 1
          and wf["recovery"]["resume_blockers"] == ["dispatching", "unknown"],
          "Recovery or memory contract changed")
    statuses = set(wf["transitions"]) | set(wf["terminal"])
    check(statuses == set(schemas["TurnStatus"]["enum"]), "Status mismatch")
    sql = (ROOT / "db/001_core.sql").read_text()
    for source, destinations in wf["transitions"].items():
        pattern = rf"WHEN '{source}' THEN NEW.status IN \(([^)]+)\)"
        match = re.search(pattern, sql)
        check(match and set(re.findall("'([a-z_]+)'", match[1])) == set(destinations),
              f"SQL transition drift at {source}")
    for profile in wf["profiles"].values():
        check(sum(profile["allocations"].values()) == profile["input_cap"], "Token budget drift")
        check(profile["input_cap"] + profile["output_cap"] <= profile["max_sequence"], "Overflow")
    events = (ROOT / "examples/api/cohort-events.sse").read_text().strip().split("\n\n")
    prior = None
    for sequence, block in enumerate(events, 1):
        fields = dict(line.split(": ", 1) for line in block.splitlines())
        event = json.loads(fields["data"], object_pairs_hook=unique)
        validator("TurnEvent").validate(event)
        check(fields["event"] == "turn" and int(fields["id"]) == sequence == event["event_id"], "Event ID")
        check(event["stage"] in wf["stages"], "Unknown stage")
        if prior:
            check(event["turn_id"] == prior["turn_id"], "Turn mismatch")
            allowed = {prior["status"], *wf["transitions"][prior["status"]]}
            check(event["status"] in allowed, "Illegal lifecycle")
        prior = event
    check(prior["status"] == "succeeded", "Incomplete replay")
    print(f"PASS {len(events)} SSE frames, SQL transitions, token profiles")


def verify_agent(page):
    contract = load("contracts/agent.schema.json")
    Draft202012Validator.check_schema(contract)
    v = Draft202012Validator(contract, format_checker=FormatChecker())
    cases = load("examples/agent.json")
    for item in cases["accepted"]:
        v.validate(item)
    for item in cases["shape_rejections"]:
        check(not v.is_valid(item), "Unsafe shape")
    # Fixture-specific oracle for the fixed-cohort semantic counterexamples.
    def fixed_cohort_ok(plan):
        aliases = cases["evidence"]
        return (plan["action"] == "analysis"
                and aliases.get(plan["metric"]) == "net_revenue@5"
                and [aliases.get(d) for d in plan["dimensions"]] == ["product_id"]
                and plan["changes"] == [] and plan["comparison"] == "none"
                and plan["population"] == "fixed" and plan["top_n"] is None
                and aliases.get(plan["source"]) == page["analysis"]["cohort"]["result_id"]
                and plan["period"] == PERIOD)

    dashboard = cases["accepted"][1]
    check(cases["evidence"][dashboard["dataset"]] == "sales.product_comparison.v5"
          and [(t["tile"], t["kind"]) for t in dashboard["tiles"]] ==
              [("product_comparison", "bar"), ("values", "table")]
          and all(cases["evidence"][t["measure"]] == "net_revenue@5"
                  and cases["evidence"][t["dimension"]] == "product_id"
                  for t in dashboard["tiles"]), "Dashboard meaning changed")
    check(fixed_cohort_ok(cases["accepted"][0]), "T4 proposal differs from the expected 2024 fixed group")
    for item in cases["semantic_rejections"]:
        v.validate(item)
        check(not fixed_cohort_ok(item), "Semantic counterexample accepted")
    print("PASS agent shapes, semantic negatives, T4/T5 and 9 wire mutations")


def verify_plan():
    from checks.plan60 import verify
    verify(ROOT)


if __name__ == "__main__":
    result = verify_examples()
    verify_workflow()
    verify_agent(result)
    verify_plan()
