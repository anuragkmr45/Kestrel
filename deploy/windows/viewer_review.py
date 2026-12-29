"""R13 and K32. Compare bounded native observations locally. No session, native IDs or access decisions."""
import argparse
import csv
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
import io
import json
import re
import sys

from . import coordination, fixture, pilot_gates, revision_review, tile_review
from .coordination import require


PEER = "c64c798b6817848458268e8aa48b5c784f64c3da"
HANDOFF = "parallel/mac/handoffs/R13.md"
PIN = "271a56a8e9908e19183a23870e13a8fae0813c75c62a29ea2258fce07f23cc62"
PHASES = ("owner", "excluded", "owner_repeat", "revoked")
DETAIL = {"dataset": 1, **{f"{rev}_{kind}": count for rev in ("previous", "current")
                            for kind, count in (("dashboard", 1), ("members", 2), ("bar", 1), ("table", 1))}}
DISCOVERY = ("discover_charts", "discover_dashboards", "discover_datasets")
DATA = ("bar_data", "table_data")
CACHE = ("cached_bar", "cached_table")
LOOKUPS = ("bar_cache_key", "table_cache_key")
ROUTES = (*DETAIL, *DISCOVERY, *DATA, *CACHE)


@dataclass(frozen=True, slots=True, repr=False)
class Read:
    """Counts from a trusted observer. Never represent private IDs, HTTP URLs or response bodies."""
    phase: str
    route: str
    status: int
    authenticated: bool
    private_no_store: bool
    body_bytes: int
    items: int
    exposed_details: bool
    rows: tuple


def check_read(read, expected, cache):
    require(read.authenticated is True and read.private_no_store is True,
            "unproven_identity_or_cache_policy")
    require(type(read.status) is int and type(read.body_bytes) is int and type(read.items) is int
            and read.body_bytes >= 0 and read.items >= 0 and type(read.exposed_details) is bool
            and type(read.rows) is tuple and len(read.rows) <= 5, "invalid_observation")
    # No status code can turn an unexpected detail, stale tile or sensitive header into a denial.
    require(not read.exposed_details, "unexpected_detail")
    empty = read.items == 0 and not read.rows
    if read.route in CACHE + LOOKUPS and cache == "disabled":
        require(read.status in (403, 404, 405) and read.body_bytes == 0 and empty, "cache_route_open")
        return "closed_lookup" if read.route in LOOKUPS else "closed_cache"
    if read.phase in ("excluded", "revoked"):
        if read.route in DISCOVERY and read.status == 200:
            require(empty, "discovery_leak")
            return "empty_discovery"
        require(read.status in (403, 404) and read.body_bytes == 0 and empty, "not_a_denial")
        return "denied"
    require(read.status == 200 and read.body_bytes > 0, "positive_required")
    if read.route in DATA + CACHE:
        require(read.items == len(expected) and read.rows == expected, "changed_series")
        return "matched_series"
    require(not read.rows, "extra_rows")
    if read.route in DISCOVERY:
        # Owner discovery may include the approved baseline chart. Demand both revision copies.
        require(read.items in {"discover_datasets": (1,), "discover_dashboards": (2,),
                               "discover_charts": (4, 5)}[read.route], "discovery_count")
    else:
        require(read.items == DETAIL[read.route], "object_count")
    return "visible"


def compare(reads, *, cache, include_lookups=False):
    """One independent owner, excluded, repeated owner and revoked-owner sequence for both revisions."""
    require(type(include_lookups) is bool and (not include_lookups or cache == "disabled"), "lookup_scope")
    routes = ROUTES + LOOKUPS if include_lookups else ROUTES
    require(type(reads) is tuple and len(reads) == len(PHASES) * len(routes)
            and cache in ("enabled", "disabled"), "incomplete_matrix")
    expected = tuple(tuple(row) for row in tile_review.series()[0])
    counts = {}
    seen = set()
    for position, read in enumerate(reads):
        require(type(read) is Read and read.phase == PHASES[position // len(routes)]
                and read.route in routes and (read.phase, read.route) not in seen, "duplicate_or_missing")
        seen.add((read.phase, read.route))
        disposition = check_read(read, expected, cache)
        counts[disposition] = counts.get(disposition, 0) + 1
    return dict(observations=len(seen), phases=len(PHASES), cache=cache, counts=counts)


def compare_counts(visible, matched, denied, empty, closed_query, closed_lookup):
    """Check reported aggregates, without constructing synthetic HTTP responses from them."""
    # Two owner passes. Excluded discovery was empty. Revoked discovery was refused.
    actual = (visible, matched, denied, empty, closed_query, closed_lookup)
    expected = (2 * (len(DETAIL) + len(DISCOVERY)), 2 * len(DATA),
                2 * (len(DETAIL) + len(DATA)) + len(DISCOVERY), len(DISCOVERY),
                len(PHASES) * len(CACHE), len(PHASES) * len(LOOKUPS))
    require(all(type(v) is int for v in actual) and actual == expected, "viewer_counts")
    return dict(visible=visible, matched_series=matched, denied=denied, empty_discovery=empty,
                closed_cache=closed_query, closed_lookup=closed_lookup)


def compare_values(current, prior, totals, digest):
    """Independently reconstruct retained membership and ordering from the local synthetic fixture."""
    rows, fresh = tile_review.series()
    require(all(type(group) is list and all(type(n) is int for n in group) for group in (current, prior, totals))
            and [current, prior] == [[Decimal(row[i]) for row in rows] for i in (1, 2)]
            and totals == [sum(current), sum(prior)]
            and sha256(fixture.encode(rows)).hexdigest() == digest, "viewer_series")
    return dict(totals=totals, independent_total=int(sum(Decimal(row[1]) for row in fresh)))


def compare_receipt(raw, cases, digest):
    """Read the frozen MAC-R13-001 report only. The independent access review is a separate step."""
    require(sha256(raw).hexdigest() == PIN, "viewer_report_changed")
    index = csv.DictReader(io.StringIO(cases.decode("utf-8-sig")))
    matches = [row for row in index if row["run_id"] == "mac-view-isolation-01"]
    require(len(matches) == 1 and None not in matches[0], "viewer_case_index")
    row = matches[0]
    require(row["case_id"] == "R13" and row["fixture_revision"] == "MAC-R13-001"
            and row["role_class"] == "synthetic" and row["unexpected_effects"] == "0"
            and row["observed_result_ref"] == HANDOFF and row["verdict"].startswith("PASS "), "viewer_case")
    text = raw.decode("utf8")
    counts = re.search(r"(\d+) accepted metadata reads, (\w+) matched data reads, "
                       r"(\d+) denied object, data or discovery reads, and (\w+) empty lists", text)
    stopped = re.search(r"the (\w+) non-forced attempts separately from the (\w+) direct cache-key", text)
    data = re.search(r"current ([\d, ]+) and prior ([\d, ]+) in INR\. Totals (\d+) and (\d+)", text)
    require(counts and stopped and data, "viewer_report")
    words = {"three": 3, "four": 4, "eight": 8}
    result = compare_counts(int(counts[1]), words[counts[2]], int(counts[3]), words[counts[4]],
                            words[stopped[1]], words[stopped[2]])
    values = compare_values([int(x) for x in data[1].split(",")], [int(x) for x in data[2].split(",")],
                            [int(data[3]), int(data[4])], digest)
    return dict(run=row["run_id"], counts=result, observations=sum(result.values()), **values)


def review_mac():
    pilot_gates.check("R13")
    coordination.require_reviewed(PEER, revision_review.JOINT)
    previous = revision_review.joint_series(coordination.git(
        "cat-file", "blob", revision_review.JOINT + ":" + revision_review.HANDOFF))
    report = coordination.git("cat-file", "blob", PEER + ":" + HANDOFF)
    cases = coordination.git("cat-file", "blob", PEER + ":parallel/mac/cases.csv")
    return dict(peer=PEER, native_session_on_windows=False, cache="disabled",
                **compare_receipt(report, cases, previous))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mac-viewer", action="store_true", required=True)
    parser.parse_args()
    try:
        print(json.dumps(review_mac(), sort_keys=True))
    except (OSError, ValueError, KeyError, IndexError, TypeError, csv.Error):
        sys.exit("R13 held. Recheck reviewed revisions, case, viewer evidence and ordered values.")
