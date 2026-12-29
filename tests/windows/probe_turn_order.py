"""Independent MAC-K32-007 ordering reference. Only pinned peer documents are read."""
from hashlib import sha256
import json

from deploy.windows import browser_review, coordination as peer, fixture
from deploy.windows.coordination import require

SOURCE = "e501a07294e696851e1b190ed4fa76f14795a6b4"
PRIOR = "4b28d9b5622de3bc67f7a9f315cea34374fb7f7135c0d035590cc2ed56c76744"
ADDITIVE = "9e6f890119ebad9f0aed4268a16834ea7b11abbc2343196679aeb2e78620b0a6"
BASE = tuple((i // 4, i) for i in range(100))
PENDING = (25, 100)  # Already timestamped at first read, invisible until the first continuation.
RESERVE = len(b'{"items":[]}') + 2080
PAGE = 1 << 20


def contract(old, new):
    require(sha256(old).hexdigest() == PRIOR and sha256(new).hexdigest() == ADDITIVE, "unreviewed_contract")
    # Remove just the optional field and its definition, and restore the original summary.
    lines = new.splitlines(keepends=True)
    choice = lines.index(b"    TurnOrder:\n")
    require(lines[choice + 1:choice + 3] == [b"      name: order\n", b"      in: query\n"]
            and lines[choice + 4].strip() == b"schema: {type: string, enum: [oldest, newest], default: oldest}",
            "order_profile")
    del lines[choice:choice + 5]
    ref = lines.index(b"        - $ref: '#/components/parameters/TurnOrder'\n")
    require(lines[ref - 5].strip() == b"operationId: listTurns", "operation")
    lines.pop(ref)
    lines[ref - 4] = b"      summary: Read turns directly on one branch in acceptance order\n"
    require(b"".join(lines) == old, "unrelated_change")


def page(rows, *, newest, through, after=None, limit=25, size=256):
    """The cursor is the last emitted pair. An invisible turn never consumes a slot."""
    require(type(newest) is bool and type(limit) is int and 1 <= limit <= 100 and size > 0, "page")
    result = []
    used = RESERVE
    for pair in sorted(rows, reverse=newest):
        if pair[0] > through or after is not None and (pair >= after if newest else pair <= after):
            continue
        cost = size + int(bool(result))
        if len(result) >= limit or used + cost > PAGE:
            require(bool(result), "unrepresentable")
            return result, result[-1]
        result.append(pair)
        used += cost
    return result, None


def traverse(newest, limit, size, *, through=BASE[-1][0], revoke=None):
    rows, cursor = page(BASE, newest=newest, through=through, limit=limit, size=size)
    current = [row for row in (*BASE, PENDING) if row != revoke]
    counts = [len(rows)]
    while cursor is not None:
        more, cursor = page(current, newest=newest, through=through, after=cursor, limit=limit, size=size)
        require((more or cursor is None) and len(counts) <= len(current), "nonprogress")
        counts.append(len(more))
        rows.extend(more)
    return rows, counts


def review():
    peer.require_reviewed(SOURCE, browser_review.PEER)
    contract(*(peer.git("cat-file", "blob", rev + ":" + browser_review.SPEC)
               for rev in (browser_review.PEER, SOURCE)))
    workflow = "contracts/workflow.json"
    local = (fixture.ROOT / workflow).read_bytes().replace(b"\r\n", b"\n")
    require(local == peer.git("cat-file", "blob", SOURCE + ":" + workflow)
            and peer.document(local)["limits"]["page_bytes"] == PAGE, "page_bytes")
    # Fixed byte lengths isolate the page cutoff from API serialization.
    wide = len(fixture.encode({"input_text": "प" * 8000}))
    for newest in (False, True):
        ordered = sorted(BASE, reverse=newest)
        for count in range(1, 101):
            for size in (256, wide):
                rows, lengths = traverse(newest, count, size)
                require(rows == ordered and max(lengths) <= count, "lost_or_admitted")
        removed = ordered[34]
        rows, _ = traverse(newest, 25, 256, revoke=removed)
        require(rows == [row for row in ordered if row != removed], "withdrawal")
    old, _ = traverse(False, 25, 256, through=26)
    require(old == [*BASE, PENDING], "wall_clock_control")
    latest, _ = page((*BASE, PENDING), newest=True, through=PENDING[0])
    require(latest == [PENDING, *reversed(BASE[-24:])], "refresh")
    return dict(directions=2, traversals=400, withdrawals=2, rollback_counterexample=len(old),
                refreshed=len(latest), wide_pages=traverse(True, 100, wide)[1], peer_executed=False)


if __name__ == "__main__":
    try:
        print(json.dumps(review(), sort_keys=True))
    except (KeyError, OSError, TypeError, ValueError):
        raise SystemExit("Ordering review held. Check reviewed sources, paging and scope.") from None
