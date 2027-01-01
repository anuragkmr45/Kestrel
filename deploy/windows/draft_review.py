"""R12 read-only review of a lost response in a disposable BI test. No writer or settlement API."""
import argparse
import csv
from dataclasses import dataclass
from hashlib import sha256
import io
import json
import re
import sys

from . import coordination, pilot_gates, tile_review
from .coordination import require

HEX = re.compile("[0-9a-f]{64}")
PEER = "d20e48e90be5306491f0348b7077f081bcfd9f43"
REPORT = "parallel/mac/handoffs/R12.md"
PIN = "63967cc974b8604579d9a31439a19f0bb7dfa2de21c96e1e4f47a7c3f52bb146"


@dataclass(frozen=True, repr=False)
class Binding:
    """Opaque comparison keys only. The BI operator retains the actual references."""
    kind: str
    version: str
    marker: str
    owner: str
    desired: str
    source: str

    def validate(self):
        require(self.kind in ("chart", "dashboard") and self.version == "6.1.0"
                and all(type(v) is str and HEX.fullmatch(v) for v in
                        (self.marker, self.owner, self.desired, self.source)), "draft_binding")


@dataclass(frozen=True, repr=False)
class Found:
    binding: Binding
    owner_read: bool
    viewer_status: int
    viewer_rows: int
    viewer_discovery: int
    recipients: int
    published: bool
    viewer_details: int


@dataclass(frozen=True, repr=False)
class Inspection:
    """Local evidence model, independent of the Mac transport and database."""
    reserved: Binding
    dispatched: Binding
    phases: tuple
    dispatches: int
    retries: int
    durable_writes: int
    publications: int
    disposable: bool
    reply_lost: bool
    owner_authenticated: bool
    viewer_authenticated: bool
    authority_current: bool
    lookup_complete: bool
    found: tuple
    independent_lookup: bool


def number(n, allowed):
    return type(n) is int and n in allowed


def review(row):
    """Only a single, fully matched private observation can support the operator review."""
    require(type(row) is Inspection and type(row.reserved) is Binding and type(row.dispatched) is Binding,
            "draft_shape")
    row.reserved.validate()
    require(row.dispatched == row.reserved and row.phases == ("reserved", "dispatching", "unknown")
            and row.disposable is True and row.reply_lost is True and number(row.dispatches, {1})
            and all(number(v, {0}) for v in (row.retries, row.durable_writes, row.publications)),
            "write_or_retry")
    require(row.owner_authenticated is True and row.viewer_authenticated is True, "access_unverified")
    require(type(row.found) is tuple and len(row.found) <= 2, "lookup_bound")
    for obj in row.found:
        require(type(obj) is Found and type(obj.binding) is Binding and obj.published is False
                and number(obj.recipients, {0}) and number(obj.viewer_rows, {0})
                and number(obj.viewer_discovery, {0}) and number(obj.viewer_details, {0})
                and number(obj.viewer_status, {403, 404}),
                "private_visibility")
    if (row.authority_current is not True or row.lookup_complete is not True
            or row.independent_lookup is not True or len(row.found) != 1
            or row.found[0].binding != row.reserved or row.found[0].owner_read is not True):
        return "inspect_manually"
    return "unique_private_match"


def controls():
    """Exercise uncertainty without network access. No live verdict can be generated here."""
    from dataclasses import replace

    def pin(label):
        return sha256(("fixture:" + label).encode("ascii")).hexdigest()

    b = Binding("chart", "6.1.0", pin("marker"), pin("owner"), pin("chart"), pin("source"))
    item = Found(b, True, 403, 0, 0, 0, False, 0)
    lost = Inspection(b, b, ("reserved", "dispatching", "unknown"), 1, 0, 0, 0, True, True, True, True,
                      True, True, (item,), True)
    require(review(lost) == "unique_private_match", "positive")
    ambiguous = [replace(lost, found=()), replace(lost, found=(item, item)), replace(lost, lookup_complete=False),
                 replace(lost, authority_current=False), replace(lost, independent_lookup=False),
                 replace(lost, found=(replace(item, owner_read=False),))]
    for attr in ("owner", "source", "marker", "desired"):
        changed = replace(b, **{attr: pin("changed")})
        ambiguous.append(replace(lost, found=(replace(item, binding=changed),)))
    require(all(review(row) == "inspect_manually" for row in ambiguous), "uncertain")
    unsafe = [replace(lost, retries=1), replace(lost, durable_writes=1), replace(lost, publications=1),
              replace(lost, dispatches=2), replace(lost, disposable=False), replace(lost, viewer_authenticated=False)]
    for change in (dict(viewer_rows=1), dict(viewer_discovery=1), dict(viewer_details=1),
                   dict(viewer_status=200), dict(recipients=1),
                   dict(published=True)):
        unsafe.append(replace(lost, found=(replace(item, **change),)))
    for row in unsafe:
        try:
            review(row)
        except ValueError:
            continue
        raise ValueError("negative")
    return dict(synthetic=True, live_effects=0, matched=1, held=len(ambiguous), rejected=len(unsafe))


def compare_case(cases, reference):
    """Join the reviewed report with the run index and independent retained-series calculation."""
    index = csv.DictReader(io.StringIO(cases.decode("utf-8-sig")))
    runs = [r for r in index if r["run_id"] == "mac-draft-loss-01"]
    require(len(runs) == 1 and None not in runs[0], "loss_index")
    row = runs[0]
    require(row["case_id"] == "R12" and row["fixture_revision"] == "MAC-R12-001"
            and row["role_class"] == "synthetic" and row["unexpected_effects"] == "0"
            and row["observed_result_ref"] == REPORT and row["verdict"].startswith("PASS "), "loss_case")
    require(reference["compared_values"] == 20 and reference["totals"] == ["350.00", "180.00"]
            and reference["independent_total"] == "270.00" and reference["writes_enabled"] is False,
            "retained_series")
    return row["run_id"]


def observations(report):
    """Extract only the reported counters used for the pinned R12 comparison."""
    require(sha256(report).hexdigest() == PIN, "loss_report")
    fields = dict(re.findall(r"^\| (\w+) \| ([^|]+) \|$", report.decode("utf8"), re.MULTILINE))
    codes = re.search(r"Direct chart (\d+) and data (\d+) with zero-byte bodies", fields["Excluded"])
    require(codes and "zero items" in fields["Excluded"]
            and "Unknown" in fields and "201 response at its headers" in fields["Unknown"]
            and "Five checks" in fields["Lookup"] and "unique independent" in fields["Lookup"]
            and "totals 350 and 180" in fields["Owner"]
            and "One new chart, zero retries, zero durable BI writes and no settlement" in fields["Counts"]
            and "intent remained unknown" in fields["Drift"] and "zero remaining" in fields["Cleanup"],
            "loss_observation")
    return dict(excluded_direct=int(codes[1]), excluded_data=int(codes[2]), denied_bytes=0, state="unknown")


def review_mac():
    """The exact peer tree pins the reviewed implementation. No runnable imports or invented IDs."""
    pilot_gates.check("R12")
    coordination.require_reviewed(PEER, tile_review.MAC_TILES)
    report = coordination.git("cat-file", "blob", PEER + ":" + REPORT)
    counts = observations(report)
    cases = coordination.git("cat-file", "blob", PEER + ":parallel/mac/cases.csv")
    run = compare_case(cases, tile_review.review_mac())
    return dict(peer=PEER, run=run, reported=counts, windows_bi_session=False, local_controls=controls())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--mac-loss", action="store_true")
    args = cli.parse_args()
    try:
        if args.mac_loss:
            result = review_mac()
        else:
            pilot_gates.check("R12")
            tile_review.review_mac()
            result = controls()
        print(json.dumps(result, sort_keys=True))
    except (ValueError, OSError, TypeError, KeyError, csv.Error):
        sys.exit("R12 review held. Keep the read-only profile and manual reconciliation.")
