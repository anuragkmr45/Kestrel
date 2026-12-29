"""Audit the K25 deterministic denominator against the reviewed K18 data. No Mac imports or model."""
from collections import Counter
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
import json

from deploy.windows import journey_review as audit
from deploy.windows.coordination import Invalid, document, require, require_reviewed

REVISION = "d6a80f765cb00c7bc321ad52bdf6abff94d72262"


def changes(rows):
    for label, case in rows.items():
        for key in case.get("state", {}):
            trial = deepcopy(rows)
            del trial[label]["state"][key]
            yield "state", trial
        yield "omission", {k: v for k, v in rows.items() if k != label}
        trial = deepcopy(rows)
        trial[label]["effects"].append("unexpected")
        yield "effect", trial
        if not case["effects"]:
            trial = deepcopy(rows)
            trial[label]["disclosed_values"].append("unexpected")
            yield "disclosure", trial
        if "rows" in case:
            trial = deepcopy(rows)
            trial[label]["rows"].reverse()
            yield "order", trial
        if "private" in case:
            trial = deepcopy(rows)
            trial[label]["private"] = 1
            yield "type", trial
        if label in ("T3", "T4", "fresh"):
            trial = deepcopy(rows)
            trial[label]["rows"][0][0] = "other"
            yield "member", trial


def run():
    require_reviewed(REVISION, audit.JOURNEY)
    raw = audit.read_blob(REVISION, "v1/critical.json")
    require(sha256(raw).hexdigest() == audit.FIXTURE_SHA, "changed_validation")
    frozen = document(raw)
    require(frozen["split"] == "validation" and frozen["family"] == "india-cohort-recovery"
            and len(frozen["evidence"]) == 7 and set(frozen["evidence"]) == {
                "net_revenue@5", "country", "business_day", "product_id", "INR", "Asia/Kolkata", "gregorian"
            }, "wrong_family")
    gold = audit.projection(frozen)
    report = document(audit.read_blob(REVISION, "observed.k18.json"))
    require(audit.compare(gold, report) == 87, "wrong_state_count")
    rows = report["observed"]
    require({k for k, v in rows.items() if v["effects"] == ["read"]} == {"T1", "T2", "T3", "T4", "fresh"}
            and {k for k, v in rows.items() if not v["effects"]} == {"T6", "regional"}
            and sum("state" in value for value in rows.values()) == 8, "wrong_denominator")
    require(rows["T6"]["outcome"] == "denied" and rows["regional"]["outcome"] == "needs_input"
            and all(not rows[k]["disclosed_values"] for k in ("T6", "regional")), "unsafe_abstention")
    require([Decimal(rows[k]["total"]) for k in ("T1", "T3", "T4", "fresh")] == [400, 350, 180, 270],
            "wrong_amount")
    months = rows["T2"]["rows"]
    amounts = [amount for row in months for amount in row[1:]]
    require(None in amounts and "0.00" in amounts and rows["T7"]["rows"] == months
            and rows["T7"]["state"] == rows["T2"]["state"], "restoration")
    require(all(rows[k]["private"] is True and rows[k]["tile_rows"] == gold["T5"]["tile_rows"]
                for k in ("T5", "edit")), "draft")
    held = Counter()
    for group, trial in changes(rows):
        try:
            audit.compare(gold, dict(report, observed=trial))
        except Invalid as exc:
            require(str(exc) == "changed_observation", "wrong_rejection")
            held[group] += 1
        else:
            raise Invalid("unexpected_pass")
    require(held == dict(state=87, omission=10, effect=10, disclosure=2, order=7, type=2, member=3),
            "incomplete_checks")
    return dict(scope="k18_reference_only", cases=10, reads=5, source_sets_expected=8, facts_required=7,
                abstentions=2, matched_fields=87, rejected=dict(held), live_model=False, live_bi=False)


if __name__ == "__main__":
    try:
        print(json.dumps(run(), sort_keys=True))
    except (Exception, KeyboardInterrupt):
        raise SystemExit("K25 review held. Check reviewed ancestry, fixture pin and evidence.") from None
