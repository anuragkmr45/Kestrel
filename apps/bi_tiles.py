"""K28 read-only observer. Only the two bounded synthetic series may leave this QA container."""

import json
import os
import re
import sys
from decimal import Decimal

import httpx

from apps.bi_probe import INDIA, VIEWER, connection, login, require, transport
from src.kestrel.adapters.bi_query import query


def unique(pairs):
    record = dict(pairs)
    require(len(record) == len(pairs), "duplicate_field")
    return record


def tiles(client, payload, *, blocked):
    with client.stream("POST", "/api/v1/chart/data", content=payload) as response:
        require(response.headers.get("cache-control") == "private, no-store", "tile_cache")
        require(response.headers.get("content-encoding", "identity") == "identity", "tile_encoding")
        if blocked:
            require(
                response.status_code in (403, 404) and not any(response.iter_raw()), "viewer_content"
            )
            return response.status_code
        require(
            response.status_code == 200
            and response.headers.get("content-type", "").split(";")[0] == "application/json",
            "owner_access",
        )
        data = bytearray()
        for part in response.iter_raw(chunk_size=4096):
            require(len(data) + len(part) <= 65536, "tile_limit")
            data.extend(part)
    doc = json.loads(data, parse_float=Decimal, object_pairs_hook=unique)
    (one,) = doc["result"]
    records = one["data"]
    require(
        one["status"] == "success" and type(records) is list and len(records) in (0, 5), "tile_shape"
    )
    result = []
    for row in records:
        require(
            type(row) is dict
            and set(row) == {"product_id", "inr_2025", "inr_2024"}
            and type(row["product_id"]) is str
            and re.fullmatch("[A-F]", row["product_id"]),
            "tile_columns",
        )
        amounts = [row["inr_2025"], row["inr_2024"]]
        require(
            all(
                type(v) in (int, Decimal)
                and Decimal(v).is_finite()
                and abs(v) < 1000
                and Decimal(format(v, ".2f")) == v
                for v in amounts
            ),
            "tile_values",
        )
        result.append([row["product_id"], *[format(v, ".2f") for v in amounts]])
    require(len({row[0] for row in result}) == len(result), "tile_members")
    return result


def observe():
    require(re.fullmatch(r"kestrel-qa-[0-9a-f]{16}", os.environ.get("KESTREL_DRAFT_PROJECT", "")), "qa")
    fixture, ctx, passwords = connection()
    users = {
        who: login(fixture, ctx, who, passwords.pop(who), transport=transport(ctx))
        for who in (INDIA, VIEWER)
    }
    observed = {}
    denied = []
    for who in (INDIA, VIEWER, INDIA):
        with httpx.Client(
            base_url=fixture.origin,
            transport=transport(ctx),
            timeout=5,
            trust_env=False,
            headers={
                "Accept-Encoding": "identity",
                "Authorization": "Bearer " + users[who],
                "Content-Type": "application/json",
            },
        ) as client:
            for kind in ("bar", "table"):
                payload = query(fixture.dataset, kind)
                answer = tiles(client, payload, blocked=who == VIEWER)
                if who == VIEWER:
                    denied.append(answer)
                else:
                    require(observed.setdefault(kind, answer) == answer, "owner_repeat")
                changed = payload.replace(b'"row_limit":6', b'"row_limit":7')
                with client.stream("POST", "/api/v1/chart/data", content=changed) as resp:
                    require(resp.status_code == 405 and not any(resp.iter_raw()), "changed_query")
            for route in ("dashboard/", "chart/", "sqllab/execute/"):
                with client.stream("POST", "/api/v1/" + route, content=b'{"published":true}') as resp:
                    require(resp.status_code == 405 and not any(resp.iter_raw()), "publication")
    return {"series": observed, "denied": denied}


if __name__ == "__main__":
    try:
        print(json.dumps(observe(), separators=(",", ":")))
    except Exception as exc:
        from checks.bi_visibility import Unverified

        print(
            "Tile check refused",
            type(exc).__name__,
            str(exc) if isinstance(exc, Unverified) else "",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
