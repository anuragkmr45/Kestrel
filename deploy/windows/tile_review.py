"""K28 independent, read-only comparison for the approved synthetic sales fixture."""
import argparse
from decimal import Decimal
from hashlib import sha256
import json
import re
import sys

from . import bi_review, coordination, fixture, journey_review as journey, pilot_gates
from .coordination import require

JOINT = "be05f8b99f5c6fddd5bcfa63f609ddfe5f519a6a"
SALES = "9bd6662ce164c07396e4245b8127de32e785d9cb62d19a820e20d6782f9c619c"
AGENT = "d28b9e47c13c046325df20fc90b0ab3012104cbbb3cba18f6b360275e6ce7b49"
MAX_REPORT = 8192
MAC_TILES = "50e23203ebd5034e801bf2b6f7e8403a0c2b62c5"
REPORT_PIN = "31106e754fe4ed7f3fde1ff52122f93462b59ed979d351573371d632c49d2e50"
HEADER = "| Kestrel tile | 2025 A B C D E | 2024 A B C D E | Totals |"


def data(path, pin):
    raw = (fixture.ROOT / "examples" / path).read_bytes().replace(b"\r\n", b"\n")
    require(sha256(raw).hexdigest() == pin, "source_drift")
    return raw


def series():
    """Parse seven known literal rows as data. Execute no SQL and send no records to inference."""
    sql = data("sales.sql", SALES).decode("ascii")
    insert = sql.split("INSERT INTO annual VALUES\n", 1)[1].split(";", 1)[0]
    rows = re.findall(r"\('([A-Za-z]+)','([A-Z])',(\d+),(\d+)\)", insert)
    india = [(p, Decimal(now), Decimal(previous)) for country, p, now, previous in rows if country == "India"]
    require(len(rows) == 7 and len(india) == len({p for p, *_ in india}) == 6
            and sum(n for _, n, _ in india) == 400, "sales_fixture")
    retained = sorted(india, key=lambda r: (-r[1], r[0]))[:5]
    independent = sorted(india, key=lambda r: (-r[2], r[0]))[:5]
    totals = [sum(r[i] for r in retained) for i in (1, 2)]
    require(totals == [350, 180] and sum(r[2] for r in independent) == 270, "wrong_totals")
    return [[p, f"{left:.2f}", f"{right:.2f}"] for p, left, right in retained], [
        [p, f"{right:.2f}"] for p, _, right in independent]


def reference():
    """Return a local comparison format, never a request to the Mac adapter."""
    examples = fixture.decode(data("agent.json", AGENT))
    definition = examples["accepted"][1]
    aliases = examples["evidence"]
    rows, fresh = series()
    tiles = []
    for tile in definition["tiles"]:
        require(aliases[tile["measure"]] == "net_revenue@5"
                and aliases[tile["dimension"]] == "product_id", "binding")
        tiles.append(dict(key=tile["tile"], kind=tile["kind"], orientation=tile["orientation"],
                          rows=[r[:] for r in rows], totals=["350.00", "180.00"]))
    return dict(fixture="sales-critical-v1", action=definition["action"], dataset=aliases[definition["dataset"]],
                metric="net_revenue@5", country="India", unit="INR", dimension="product_id", years=[2025, 2024],
                population="fixed", members_from="T3", parent="T4", authorized=True, snapshot="original",
                owner_only=True, disposable=True, persistent_writes=0, published=False,
                tiles=tiles, independent_ranking=fresh)


def check_rows(raw):
    """Compare the entire observation, including both separately read tile rows, order and totals."""
    observed = fixture.decode(raw, MAX_REPORT)
    expected = reference()
    require(journey.canonical(observed) == journey.canonical(expected), "tile_mismatch")
    return dict(fixture=expected["fixture"], tiles=2, products=5, years=expected["years"],
                totals=expected["tiles"][0]["totals"], independent_total="270.00",
                fixture_values_match=True, live_access_verified=False)


def frozen(sha):
    coordination.require_reviewed(sha, JOINT)
    journey.review(sha)
    expected = journey.projection(coordination.document(journey.read_blob(sha, "v1/critical.json")))
    draft, state = expected["T5"], expected["T4"]["state"]
    target = reference()
    require(draft["tile_rows"] == target["tiles"][0]["rows"] and draft["private"] is True
            and draft["viewers"] == ["owner"] and draft["state_from"] == target["parent"]
            and draft["series"] == ["T3", "T4"] and draft["tiles"] == [r["kind"] for r in target["tiles"]]
            and state["source"] == target["members_from"] and state["exclusions"] == []
            and state["group_by"] == [target["dimension"]] and state["period"] == ["2024-01-01", "2025-01-01"]
            and all(state[k] == target[k] for k in ("country", "unit", "population", "metric"))
            and expected["fresh"]["rows"] == target["independent_ranking"], "journey_mismatch")
    return target


def review(sha):
    pilot_gates.check("K28")
    bi_review.review()
    target = frozen(sha)
    result = check_rows(fixture.encode(target))
    return dict(result, peer=sha, source="reference_control", live_bi=False, effects=0)


def compare_tiles(raw, target):
    """Read the two reported observations directly. Never infer the table from the bar."""
    require(0 < len(raw) <= MAX_REPORT, "report_size")
    lines = [s for s in raw.decode("utf8").splitlines() if s.startswith("|")]
    require(len(lines) == 4 and lines[:2] == [HEADER, "|---|---|---|---|"], "tile_binding")
    for row, tile, label in zip(lines[2:], target["tiles"], ("Vertical grouped bar", "Table"), strict=True):
        cells = row.split(" | ")
        require(len(cells) == 4 and cells[0] == "| " + label and cells[3].endswith(" |"), "tile_type")
        left, right = [cell.split(" ") for cell in cells[1:3]]
        totals = cells[3][:-2].split(" and ")
        require(len(left) == len(right) == 5 and len(totals) == 2
                and all(re.fullmatch(r"0|[1-9][0-9]{0,2}", n) for n in left + right + totals), "tile_shape")
        observed = [[p, a + ".00", b + ".00"] for p, a, b in zip("ABCDE", left, right, strict=True)]
        require(observed == tile["rows"] and [t + ".00" for t in totals] == tile["totals"]
                and [sum(map(int, amounts)) for amounts in (left, right)] == list(map(int, totals)), "tile_values")
    return 20


def review_mac():
    pilot_gates.check("K28")
    bi_review.review()
    target = frozen(MAC_TILES)
    raw = coordination.git("cat-file", "blob", MAC_TILES + ":parallel/mac/handoffs/K28.md")
    require(sha256(raw).hexdigest() == REPORT_PIN, "report_pin")
    return dict(peer=MAC_TILES, compared_values=compare_tiles(raw, target), totals=target["tiles"][0]["totals"],
                source="mac-tiles-01", independent_total="270.00", windows_bi_session=False, writes_enabled=False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    choice = cli.add_mutually_exclusive_group()
    choice.add_argument("--commit", default=JOINT, help="Full reviewed peer commit with the frozen critical fixture")
    choice.add_argument("--mac-tiles", action="store_true", help="Compare the reviewed MAC-K28-002 observations")
    cli.add_argument("--render", action="store_true", help="Write a local reference chart outside the checkout")
    try:
        options = cli.parse_args()
        report = review_mac() if options.mac_tiles else review(options.commit)
        if options.render:
            from . import tile_preview
            report["preview"] = tile_preview.write()
        print(json.dumps(report, sort_keys=True))
    except (OSError, KeyError, ValueError, IndexError, TypeError, ArithmeticError, RecursionError):
        sys.exit("K28 reference held. Review gates, fixture and series binding.")
