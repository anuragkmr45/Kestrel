"""Reproduce the MAC-K18-001 review using Git data alone. No imports from the peer."""
import argparse
from decimal import Decimal
import hashlib
import json
import sys

from . import coordination as peer
from .coordination import Invalid, require

JOURNEY = "275d66bdfd96fa5b15283c85744cc1daec482fec"
FIXTURE_SHA = "5ead7df263c1ae0d3f21b7ede309418d22eac8a9a9e99d435eb0a6dce478b235"


def projection(frozen):
    """Independently expand the compact sales fixture, including inherited states and rows."""
    records = frozen["turns"] + frozen["paired"]
    expected = {entry["id"]: dict(entry["expected"]) for entry in records}
    require(len(records) == len(expected) == 10, "unexpected_cases")
    for key in ("T1", "T2", "T3", "T4", "fresh"):
        expected[key]["state"] = frozen["context"] | expected[key]["state"]
    for key in ("T5", "edit"):
        item = expected[key]
        left, right = (expected[label]["rows"] for label in item["series"])
        require([r[0] for r in left] == [r[0] for r in right], "changed_membership")
        item.update(state=expected["T4"]["state"], rows=right,
                    tile_rows=[[a[0], a[1], b[1]] for a, b in zip(left, right, strict=True)])
    expected["T7"].update({key: expected["T2"][key] for key in ("state", "columns", "rows")})
    return expected


def canonical(value):
    # JSON distinguishes booleans, strings, floating point and integers even when Python == does not.
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def compare(expected, report):
    require(report.keys() == {"expected", "observed", "score", "scope", "fixture"}
            and report["fixture"] == "sales-critical-v1"
            and report["scope"] == "Synthetic Chrome and API. Private BI fixture only.", "wrong_scope")
    reference = canonical(expected)
    require(canonical(report["expected"]) == reference, "changed_expectation")
    require(canonical(report["observed"]) == reference, "changed_observation")
    fields = sum(len(item.get("state", {})) for item in expected.values())
    score = dict(failed=[], unexpected_cases=0, state_matched=fields, state_total=fields, passed=True)
    require(canonical(report["score"]) == canonical(score), "score_mismatch")
    return fields


def read_blob(sha, name):
    key = sha + ":eval/sales/" + name
    size = int(peer.git("cat-file", "-s", key))
    require(0 < size <= peer.LIMIT, "invalid_evidence_size")
    return peer.git("cat-file", "blob", key)


def review(sha):
    require(peer.OID.fullmatch(sha), "full_commit_required")
    require(peer.git("branch", "--show-current").strip() == b"dev/gpu", "wrong_branch")
    approved = peer.local_json(peer.ROOT / peer.CACHE).get("reviewed")
    require(isinstance(approved, str) and peer.OID.fullmatch(approved), "review_required")
    for old, new in ((peer.BASELINE, JOURNEY), (JOURNEY, sha), (sha, approved), (approved, peer.PEER)):
        peer.git("merge-base", "--is-ancestor", old, new)
    raw = read_blob(sha, "v1/critical.json")
    require(hashlib.sha256(raw).hexdigest() == FIXTURE_SHA, "fixture_pin_mismatch")
    expected = projection(peer.document(raw))
    report = peer.document(read_blob(sha, "observed.k18.json"))
    fields = compare(expected, report)
    require(fields == 87, "unexpected_state_count")
    for label, total in (("T3", 350), ("T4", 180), ("fresh", 270)):
        rows = report["observed"][label]["rows"]
        require(sum(Decimal(row[1]) for row in rows) == total, "wrong_sales_total")
    return {"peer": sha, "cases": len(expected), "state_fields": fields,
            "projection_matches": True, "live_model": False, "live_bi": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", default=JOURNEY, help="Reviewed K18 revision or descendant")
    args = parser.parse_args()
    try:
        print(json.dumps(review(args.commit), sort_keys=True))
    except (OSError, KeyError, IndexError, TypeError, ValueError, RecursionError, ArithmeticError) as error:
        sys.exit("Journey review stopped " + (str(error) if isinstance(error, Invalid) else "invalid_evidence"))


if __name__ == "__main__":
    main()
