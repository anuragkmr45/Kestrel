"""R13 and K32. Compare bounded native observations locally. No session, native IDs or access decisions."""
from dataclasses import dataclass

from . import tile_review
from .coordination import require


PHASES = ("owner", "excluded", "owner_repeat", "revoked")
DETAIL = {"dataset": 1, **{f"{rev}_{kind}": count for rev in ("previous", "current")
                            for kind, count in (("dashboard", 1), ("members", 2), ("bar", 1), ("table", 1))}}
DISCOVERY = ("discover_charts", "discover_dashboards", "discover_datasets")
DATA = ("bar_data", "table_data")
CACHE = ("cached_bar", "cached_table")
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
    if read.route in CACHE and cache == "disabled":
        require(read.status in (403, 404, 405) and read.body_bytes == 0 and empty, "cache_route_open")
        return "closed_cache"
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


def compare(reads, *, cache):
    """One independent owner, excluded, repeated owner and revoked-owner sequence for both revisions."""
    require(type(reads) is tuple and len(reads) == len(PHASES) * len(ROUTES)
            and cache in ("enabled", "disabled"), "incomplete_matrix")
    expected = tuple(tuple(row) for row in tile_review.series()[0])
    counts = {}
    seen = set()
    for position, read in enumerate(reads):
        require(type(read) is Read and read.phase == PHASES[position // len(ROUTES)]
                and read.route in ROUTES and (read.phase, read.route) not in seen, "duplicate_or_missing")
        seen.add((read.phase, read.route))
        disposition = check_read(read, expected, cache)
        counts[disposition] = counts.get(disposition, 0) + 1
    return dict(observations=len(seen), phases=len(PHASES), cache=cache, counts=counts)
