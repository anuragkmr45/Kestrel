"""Windows K30 comparison of redacted observations. Never create, edit or promote a BI object."""
import argparse
import csv
from dataclasses import dataclass
from hashlib import sha256
import io
import json
import re
import sys

from . import coordination, fixture, journey_review as journey, pilot_gates, tile_preview, tile_review
from .coordination import require

APP = "017d81545b6673ae904e6447fc059d16a0be1c1c"
PEER = "6f08ed251315fffcba92f5b7c1193a3ae5057b06"
JOINT = "00f6536a06e1ab6f00b910aeef8c112caa133e34"
HANDOFF = "parallel/mac/handoffs/K30.md"
PIN = "84d3e2af76592dce2c7596d186863d1e538dd9e72873e5facad7e688acf5e1d3"


@dataclass(frozen=True, repr=False)
class View:
    """Local comparison only. Compare independent opaque identity tags in each native namespace."""
    logical: str
    dashboard: str
    chart: str
    table: str
    scope: str
    digest: str
    values: bytes
    owner_read: bool = True
    viewer_read: bool = False
    current_grant: bool = True

    def verify(self, *, edited):
        tags = (self.logical, self.dashboard, self.chart, self.table, self.scope, self.digest)
        require(all(type(s) is str and re.fullmatch("[a-f0-9]{64}", s) for s in tags)
                and self.chart != self.table, "ambiguous_objects")
        require(self.owner_read is True and self.viewer_read is False and self.current_grant is True,
                "view_withdrawn")
        require(type(self.values) is bytes and 0 < len(self.values) <= tile_review.MAX_REPORT, "tile_size")
        report = fixture.decode(self.values, tile_review.MAX_REPORT)
        if edited:
            tiles = report.get("tiles") if type(report) is dict else None
            require(type(tiles) is list and len(tiles) == 2 and type(tiles[0]) is dict
                    and tiles[0].get("orientation") == "horizontal", "edit_not_applied")
            tiles[0]["orientation"] = "vertical"
        tile_review.check_rows(fixture.encode(report))


@dataclass(frozen=True, repr=False)
class Observation:
    before: View
    candidate: View
    source_at_check: str
    source_on_refresh: str
    candidate_on_refresh: str
    branch_after: int
    revision_after: int
    promotions: int
    isolated: bool
    conflict_reported: bool


def review(row):
    """One T5 edit from branch version 5, revision 1. No state change or resolution authority."""
    require(type(row) is Observation and type(row.before) is View and type(row.candidate) is View,
            "observation")
    old, new = row.before, row.candidate
    old.verify(edited=False)
    new.verify(edited=True)
    require(old.logical == new.logical and old.scope == new.scope and old.dashboard != new.dashboard
            and {old.chart, old.table}.isdisjoint({new.chart, new.table})
            and old.digest != new.digest, "shared_or_rebound")
    require(all(type(s) is str and re.fullmatch("[a-f0-9]{64}", s)
                for s in (row.source_at_check, row.source_on_refresh, row.candidate_on_refresh))
            and row.candidate_on_refresh == new.digest, "candidate_changed")
    require(all(type(v) is int for v in (row.branch_after, row.revision_after, row.promotions)), "version_type")
    outcome = row.branch_after, row.revision_after, row.promotions
    if row.source_at_check != old.digest:
        require(outcome == (5, 1, 0) and row.isolated is True and row.conflict_reported is True
                and row.source_on_refresh == row.source_at_check, "native_edit_lost")
        return "isolated_conflict"
    require(outcome == (6, 2, 1) and row.isolated is False, "promotion_count")
    if row.source_on_refresh != old.digest:
        require(row.conflict_reported is True, "silent_divergence")
        return "owner_review"
    require(row.conflict_reported is False, "unexpected_conflict")
    return "preserved_copy"


def references():
    """Build static T5 comparison media. The previous immutable output must be untouched."""
    original = tile_preview.render()
    require(sha256(original).hexdigest() == "f577550ffff27adcc8f9f7324f87e0b0f95c1e514b92ce49b33ae69c59830798",
            "original_changed")
    first = tile_preview.write()
    second = tile_preview.write(edited=True)
    require(first != second and tile_preview.write() == first, "changed_previous")
    return dict(synthetic=True, original=first, edited=second, native_session=False, writes=0)


def compare_edit(edit, totals):
    """Use the K18 frozen projection for the edit and the independent K28 fixture for each series."""
    expected = tile_review.reference()
    require(edit["private"] is True and edit["previous_unchanged"] is True
            and edit["effects"] == ["private_copy"] and edit["viewers"] == ["owner"]
            and edit["state_from"] == expected["parent"] and edit["series"] == ["T3", "T4"]
            and edit["tiles"] == ["horizontal_bar", "table"] and type(edit["revision"]) is int
            and edit["revision"] == 2 and edit["outcome"] == "succeeded", "copy_contract")
    require(all(edit["tile_rows"] == tile["rows"] and totals == tile["totals"]
                for tile in expected["tiles"]), "copy_values")


def compare_cuts(before, after, branch, revisions, conflicts, counts):
    """Reported native counts are per disposable project. The baseline chart is outside the ledger."""
    require(all(type(v) is int for v in (before, after, *branch, *revisions, *conflicts, *counts)), "count_type")
    require(branch == (5, 6) and revisions == (1, 2) and (before, after) == revisions, "pointer_changed")
    require(conflicts == (503, 409), "silent_divergence")
    markers, charts, baseline, boards, steps = counts
    require(boards == 2 and baseline == 1 and charts == 2 * boards and markers == charts + 2 * boards
            and steps == markers + 2 * boards, "effect_count")
    return dict(before_pointer=before, after_pointer=after, private_charts=charts, private_dashboards=boards,
                native_markers=markers, ledger_steps=steps, refused_read=conflicts[0], refused_edit=conflicts[1])


def read_copy(raw, cases, edit):
    require(sha256(raw).hexdigest() == PIN, "copy_pin")
    index = csv.DictReader(io.StringIO(cases.decode("utf-8-sig")))
    matching = [row for row in index if row["run_id"] == "mac-copy-01"]
    require(len(matching) == 1 and None not in matching[0], "copy_index")
    row = matching[0]
    require(row["case_id"] == "K30" and row["fixture_revision"] == "MAC-K30-001"
            and row["role_class"] == "synthetic" and row["unexpected_effects"] == "0"
            and row["observed_result_ref"] == HANDOFF and row["verdict"].startswith("PASS "), "copy_case")
    text = raw.decode("utf8")
    blocks = dict(re.findall(r"^\| ([^|]+) \| ([^|]+) \|$", text, re.M))
    ordinary, both, changed = (blocks[k] for k in ("Ordinary edit", "Both private copies", "Both changes"))
    require(APP in text and "Both cuts passed twice." in text and "same ticket" in ordinary
            and "Original vertical, new horizontal" in both and "Ordered A through E" in both
            and "No rebase or new operation" in changed, "copy_report")

    def fields(pattern, source):
        match = re.search(pattern, source)
        require(match, "missing_comparison")
        return match.groups()

    versions = tuple(map(int, fields(r"Branch (\d+) → (\d+), revision (\d+) → (\d+)", ordinary)))
    totals = fields(r"2025 total (\d+), 2024 total (\d+)", both)
    compare_edit(edit, [s + ".00" for s in totals])
    pointers = [int(fields(r"[Pp]ointer (\d+)\.", blocks[f"Change {cut} promotion"])[0])
                for cut in ("before", "after")]
    status = tuple(map(int, re.findall(r"(\d+) revision_conflict", changed)))
    words = fields(r"Exactly (\w+) native write markers, (\w+) private charts plus (\w+) baseline, "
                   r"(\w+) private dashboards and (\w+) recorded steps", changed)
    counts = tuple({"one": 1, "two": 2, "four": 4, "eight": 8, "twelve": 12}[w] for w in words)
    return compare_cuts(*pointers, versions[:2], versions[2:], status, counts)


def joint_series(report):
    """Check the four native preview receipts against the independently computed ordered values."""
    block = report.decode("utf8").partition("## MAC-K30-002")[2]
    digest = sha256(fixture.encode(tile_review.series()[0])).hexdigest()
    require("four matches" in block and "two chart types on each revision" in block
            and re.findall(r"`([0-9a-f]{64})`", block) == [digest], "ordered_receipts")
    return digest


def review_mac():
    pilot_gates.check("K30")
    coordination.require_reviewed(PEER, APP)
    coordination.require_reviewed(JOINT, PEER)
    tile_review.frozen(PEER)
    edit = journey.projection(coordination.document(journey.read_blob(PEER, "v1/critical.json")))["edit"]
    source = coordination.git("cat-file", "blob", PEER + ":" + HANDOFF)
    cases = coordination.git("cat-file", "blob", PEER + ":parallel/mac/cases.csv")
    cuts = read_copy(source, cases, edit)
    tiles = tile_review.review_mac()
    digest = joint_series(coordination.git("cat-file", "blob", JOINT + ":" + HANDOFF))
    return dict(peer=PEER, joint=JOINT, ordered_rows_sha256=digest, reported=cuts,
                run="mac-copy-01", k28_reference_values=tiles["compared_values"],
                totals=tiles["totals"], native_session_on_windows=False, writes_on_windows=0)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--mac-copy", action="store_true")
    try:
        print(json.dumps(review_mac() if cli.parse_args().mac_copy else references(), sort_keys=True))
    except (ValueError, KeyError, IndexError, OSError, TypeError, ArithmeticError, csv.Error):
        sys.exit("K30 comparison held. Check reviewed receipts, copies and source revisions.")
