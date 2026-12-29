"""R13. Local QA observer for the two live Superset sessions. No data leaves the adapter."""

import json
import os
import re
import sys
from contextlib import closing
from hashlib import sha256

from apps.bi_tiles import tiles
from apps.board_bi import Native, active, observer
from checks.bi_visibility import LIMIT, Unverified, distinct, require
from src.kestrel.adapters.bi_query import query
from src.kestrel.adapters.superset import encode

EXPECTED = "70a018b7fadd34f2199398ca1ed7a5d669bb76dd70534e65de26eae816bfb1c0"


def response(client, path, *, body=None, deny=False, closed=False):
    with client.stream("GET" if body is None else "POST", "/api/v1/" + path, content=body) as r:
        require(
            r.headers.get("cache-control") == "private, no-store"
            and r.headers.get("content-encoding", "identity") == "identity"
            and not set(r.headers).intersection(
                {
                    "set-cookie",
                    "link",
                    "location",
                    "content-location",
                    "etag",
                    "last-modified",
                    "content-disposition",
                    "x-cache-key",
                    "age",
                }
            ),
            "private_header",
        )
        if deny or closed:
            require(r.status_code in ((403, 404, 405) if closed else (403, 404)), "open_path")
            require(not any(r.iter_raw()), "denial_body")
            return
        require(r.status_code == 200, "owner_read")
        require(r.headers["content-type"].split(";")[0] == "application/json", "media")
        data = bytearray()
        for block in r.iter_raw(4096):
            require(len(data) + len(block) <= LIMIT, "oversize")
            data.extend(block)
    return json.loads(data, object_pairs_hook=distinct)


def keys(items):
    require(type(items) is list, "missing_list")
    out = {item["id"] for item in items}
    require(len(items) == len(out) and all(type(v) is int for v in out), "duplicate")
    return out


def evidence(client, link, memberships, phase):
    excluded = phase == "excluded"
    revoked = phase == "revoked"
    deny = excluded or revoked
    me = response(client, "me/")["result"]
    require(me["is_active"] is True and (me["id"] == link.owner) != excluded, "wrong_identity")
    charts = {key for items in memberships.values() for key in items}
    objects = {"dataset": {link.dataset}, "dashboard": set(memberships), "chart": charts}
    for kind, ids in objects.items():
        for key in sorted(ids):
            doc = response(client, f"{kind}/{key}", deny=deny)
            if not deny:
                row = doc["result"]
                require(row["id"] == key, "wrong_item")
                if kind == "dashboard":
                    require(
                        row["published"] is False
                        and row["roles"] == []
                        and keys(row["owners"]) == {link.owner},
                        "shared",
                    )
                elif kind == "chart":
                    require(
                        row["datasource_id"] == link.dataset
                        and keys(row["dashboards"]) == {d for d, m in memberships.items() if key in m},
                        "attached",
                    )
                else:
                    require(row["schema"] == "bi_fixture" and row["table_name"] == "sales", "dataset")
            if kind == "dashboard":
                members = response(client, f"dashboard/{key}/charts", deny=deny)
                if not deny:
                    require(keys(members["result"]) == memberships[key], "members")
        discovery = response(client, kind + "/", deny=revoked)
        if not revoked:
            visible = keys(discovery["result"])
            require(
                discovery["count"] == len(visible) and set(discovery.get("ids", visible)) == visible,
                "discovery_size",
            )
            if excluded:
                require(not visible and set(discovery) <= {"count", "result", "ids"}, "discovery_detail")
            else:
                require(ids <= visible and len(visible - ids) <= int(kind == "chart"), "discovery_grant")
    for kind in ("bar", "table"):
        body = query(link.dataset, kind)
        if deny:
            response(client, "chart/data", body=body, deny=True)
        else:
            values = tiles(client, body, blocked=False)
            require(sha256(encode(values).encode()).hexdigest() == EXPECTED, "comparison")
        require(b'"force":true' in body, "template")
        response(client, "chart/data", body=body.replace(b'"force":true', b'"force":false'), closed=True)
        response(client, "chart/data/" + sha256(body).hexdigest()[:32], closed=True)
    # The receiver never exposes native UI paths, SQL, screenshots or export.
    for path in ("sqllab/", "dashboard/export/", "chart/export/"):
        response(client, path, closed=True)


def main():
    require(
        os.getuid() == 11001
        and re.fullmatch("kestrel-qa-[0-9a-f]{16}", os.environ.get("KESTREL_DRAFT_PROJECT", "")),
        "lab",
    )
    with observer() as meta:
        link, _, _ = active(meta)
        items = meta.execute(
            "SELECT native,links FROM qa_write.witness WHERE step='layout' AND private ORDER BY native LIMIT 3"
        ).fetchall()
    memberships = {key: set(ids) for key, ids in items}
    require(
        len(memberships) == 2
        and all(len(s) == 2 for s in memberships.values())
        and len(set.union(*memberships.values())) == 4,
        "initial_links",
    )
    with closing(Native()) as native:
        native.sessions(link)
        require(
            native.owner.headers["authorization"] != native.viewer.headers["authorization"],
            "independent",
        )
        for phase in ("owner", "excluded", "owner"):
            evidence(native.viewer if phase == "excluded" else native.owner, link, memberships, phase)
        print("ready", flush=True)
        for message in sys.stdin:
            phase = message.strip()
            if phase == "end":
                print("done", flush=True)
                return
            require(phase in ("revoked", "owner"), "phase")
            evidence(native.owner, link, memberships, phase)
            print(phase, flush=True)
        raise RuntimeError("incomplete")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        tb = exc.__traceback__
        while tb.tb_next and tb.tb_next.tb_frame.f_code.co_filename == "<string>":
            tb = tb.tb_next
        code = (
            str(exc)
            if isinstance(exc, Unverified) and re.fullmatch("[a-z_]{1,36}", str(exc))
            else "observer"
        )
        print("failure", code, tb.tb_lineno, flush=True)
        sys.exit(1)
