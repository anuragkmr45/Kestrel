"""Read-only K32 comparison of the Mac CPU browser evidence and the common pilot contract."""
from collections import Counter
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import checks_image as kit, coordination, journey_review, offline_checks, tile_review, viewer_review
from .coordination import require


PEER = "dd4cb9dbae05bb4e5cf64c7e38e78ec4c77a55f6"
SPEC = "contracts/openapi.yaml"
REPORT = "parallel/mac/handoffs/K32.md"
PIN = "4bfd5d6982aa6f482e7f43a71f00c3ab7eb2301c9174f3d45a95f75f1a742081"
BI = {"getDashboard": ("GET", "/v1/dashboards/{}", 200),
      "reviseDashboard": ("POST", "/v1/dashboards/{}/revisions", 202)}


def contract():
    """Only the trusted local spec enters the offline Python 3.12 YAML reader."""
    kit.require_local()
    require(kit.docker("image", "inspect", "--format", "{{.Id}}", kit.IMAGE,
                       capture=True, timeout=10) == offline_checks.CHECKS, "image_drift")
    with TemporaryDirectory(prefix="kestrel-k32-") as temp:
        work = Path(temp).resolve()
        require(not work.is_relative_to(kit.ROOT), "external_only")
        kit.copy_inputs(work, (SPEC,))
        local = (work / SPEC).read_bytes().replace(b"\r\n", b"\n")
        require(local == coordination.git("cat-file", "blob", PEER + ":" + SPEC)
                == coordination.git("cat-file", "blob", "HEAD:" + SPEC), "contract_drift")
        read = ("import yaml,json; d=yaml.safe_load(open('contracts/openapi.yaml', encoding='utf8')); "
                "print(json.dumps({'base':d['servers'][0]['url'],'paths':d['paths']}))")
        output = kit.docker("run", *kit.LIMITS, "--network=none", kit.mount(work, "/work"),
                            offline_checks.CHECKS, "python", "-I", "-B", "-c", read,
                            timeout=30, capture=True)
    return coordination.document(output.encode("ascii"))


def routes(spec):
    """Check whether the method, normalized location and first success uniquely identify operations."""
    require(spec["base"] == "/v1", "api_version")
    result = {}
    for path, methods in spec["paths"].items():
        location = spec["base"] + re.sub(r"\{[a-z_]+\}", "{}", path)
        for method, op in methods.items():
            name = op["operationId"]
            codes = [int(code) for code in op["responses"] if re.fullmatch("2[0-9][0-9]", code)]
            require(method in ("get", "post") and name not in result and codes, "route")
            result[name] = (method.upper(), location, codes[0])
    require(len(result) == len({row[:2] for row in result.values()}) == 15
            and BI.items() <= result.items(), "browser_routes")
    return result


def check_index(wire, raw):
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    require(len(rows) == len(wire) and {row["operation"] for row in rows} == wire.keys(), "missing_route")
    for row in rows:
        name = row["operation"]
        require(None not in row and row["client"] == name and row["test"] == "test_" + row["handler"]
                and row["owner"] == ("BI+BE+UI" if name in BI else "DATA+BE+UI" if name == "getResult" else "BE+UI")
                and row["acceptance"] == ("K32" if name in BI else "K18"), "mapping")
    return dict(Counter(status for method, path, status in wire.values()))


def observed_cases(report, raw):
    require(sha256(report).hexdigest() == PIN, "browser_report")
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    references = {"mac-journey-01": ("sales-critical-v1", REPORT),
                  "mac-workspace-01": ("MAC-K32-001", "docs/deployment/compose-drafts.md")}
    for name, ref in references.items():
        # K05 and K18 have earlier rows with these same run labels.
        found = [row for row in rows if row["case_id"] == "K32" and row["run_id"] == name]
        require(len(found) == 1 and None not in found[0], "case_index")
        row = found[0]
        require(row["role_class"] == "synthetic"
                and (row["fixture_revision"], row["observed_result_ref"]) == ref
                and row["unexpected_effects"] == "0" and row["verdict"].startswith("PASS "), "case_held")


def controls(expected):
    """Compare the frozen expectations only. Never infer a live browser run from these values."""
    months = expected["T2"]["rows"]
    require(expected["T1"]["total"] == "400.00" and len(months) == 12
            and months[:2] == [["2025-01-01", "0.00", "280.00", "-1"], ["2025-02-01", None, None, None]]
            and expected["T7"]["rows"] == months and expected["T7"]["state_from"] == "T2"
            and expected["T7"]["effects"] == ["fork"], "monthly")
    denied = expected["T6"]
    require(denied["outcome"] == "denied" and denied["preserved_state"] == "T5"
            and denied["disclosed_values"] == denied["effects"] == [], "denial")
    retained, fresh = tile_review.series()
    require(expected["T5"]["tile_rows"] == expected["edit"]["tile_rows"] == retained
            and expected["fresh"]["rows"] == fresh, "retention")
    return dict(months=len(months), matched_values=2 * len(retained))


def review():
    # The final K32 gate still needs K25. Only the CPU observations are compared here.
    coordination.require_reviewed(PEER, viewer_review.PEER)
    old = journey_review.review(PEER)
    expected = journey_review.projection(coordination.document(journey_review.read_blob(PEER, "v1/critical.json")))
    observed_cases(coordination.git("cat-file", "blob", PEER + ":" + REPORT),
                   coordination.git("cat-file", "blob", PEER + ":parallel/mac/cases.csv"))
    mapping = routes(contract())
    counts = check_index(mapping, coordination.git("cat-file", "blob", PEER + ":parallel/mac/operations.csv"))
    return dict(peer=PEER, contract_operations=len(mapping), expected_success_codes=counts,
                frozen_fields=old["state_fields"], live_model=False, browser_on_windows=False, **controls(expected))


if __name__ == "__main__":
    try:
        print(json.dumps(review(), sort_keys=True))
    except (ValueError, TypeError, KeyError, OSError, IndexError, csv.Error, subprocess.SubprocessError):
        sys.exit("K32 held. Check the local image, contract, reviewed case records and frozen expectations.")
