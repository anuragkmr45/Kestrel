"""R12. One disposable chart POST. Separate logins and an independent observer inspect it."""

import json
import os
import re
import sys
from contextlib import ExitStack

import httpx
import psycopg

from apps.bi_probe import INDIA, VIEWER, connection, login, transport
from apps.bi_tiles import tiles
from checks.bi_visibility import Unverified, binding, grants, read, require
from src.kestrel.adapters.superset import Tile
from src.kestrel.deployment import PORT, socket_path
from src.kestrel.http.auth import Identity, SyntheticIssuer
from src.kestrel.store import service_pool


class Lost(httpx.ReadError):
    """The test transport discarded a completed write."""


def csrf(client, origin):
    with client.stream("GET", "/api/v1/security/csrf_token/") as reply:
        require(
            reply.status_code == 200 and reply.headers.get("content-encoding", "identity") == "identity",
            "csrf",
        )
        data = bytearray()
        for part in reply.iter_raw(2048):
            require(len(data) + len(part) <= 8192, "csrf_length")
            data.extend(part)
    token = json.loads(data)["result"]
    require(
        type(token) is str and token.isascii() and 20 <= len(token) <= 4096 and len(client.cookies) > 0,
        "csrf_pair",
    )
    client.headers.update({"X-CSRFToken": token, "Origin": origin, "Referer": origin + "/"})


def lose(client, payload):
    with client.stream("POST", "/api/v1/chart/", content=payload) as response:
        require(response.status_code == 201, "post_" + str(response.status_code))
        # Drop the connection at the headers. Never read the response, ID or Location.
        raise Lost("synthetic_response_loss")


def closed(client, path, payload, code=405):
    with client.stream("POST", "/api/v1/" + path, content=payload) as response:
        require(response.status_code == code and not any(response.iter_raw()), "unexpected_write")


def permit(meta, project, state):
    rows = meta.execute(
        """SELECT marker,digest,dataset,actor,native,private
        FROM qa_write.witness WHERE project=%s AND state=%s LIMIT 2""",
        (project, state),
    ).fetchall()
    require(len(rows) == 1, "ambiguous_or_stale")
    marker, digest, dataset, owner, native, private = rows[0]
    tile = Tile(marker, dataset, owner, "bar")
    require(tile.digest == digest, "changed_definition")
    if state == "reserved":
        require(native is None, "unexpected_match")
    else:
        require(private is True and native is not None, "no_private_match")
    return tile, native


def verify(phase):
    require(phase in ("lose", "inspect"), "phase")
    project = os.environ.get("KESTREL_DRAFT_PROJECT", "")
    require(re.fullmatch(r"kestrel-qa-[0-9a-f]{16}", project), "lab_required")
    fixture, ctx, passwords = connection()
    issuer = SyntheticIssuer(environment="development")
    with (
        psycopg.connect(
            host=str(socket_path("k_bi_review")),
            port=PORT,
            user="k_bi_review",
            dbname="kestrel_bi_meta",
            autocommit=True,
            connect_timeout=3,
        ) as meta,
        service_pool("k_api", size=1) as pool,
        ExitStack() as stack,
    ):
        require(
            meta.execute("""SELECT current_user='k_bi_review'
                  AND current_setting('transaction_read_only')='on'
                  AND NOT has_table_privilege(current_user,'public.slices','SELECT')
                  AND NOT has_function_privilege(current_user,'qa_write.consume(text,integer,text)','execute')""").fetchone()
            == (True,),
            "observer",
        )
        stage = "reserved" if phase == "lose" else "unknown"
        tile, native = permit(meta, project, stage)
        require(fixture.dataset == tile.dataset, "source")
        identity = Identity(issuer, pool)
        sessions = {}
        local = {INDIA: issuer.issue("synthetic-india"), VIEWER: issuer.issue("synthetic-viewer")}
        revisions = {}
        for who in (INDIA, VIEWER):
            actor = identity.resolve(local[who], "getDashboard")
            revisions[who] = actor.policy_revision
            username, role = binding(actor, who, revisions[who])
            require(actor.allows("edit_dashboard") == (who == INDIA), "local_role")
            token = login(fixture, ctx, who, passwords.pop(who), transport=transport(ctx))
            c = sessions[who] = stack.enter_context(
                httpx.Client(
                    base_url=fixture.origin,
                    transport=transport(ctx),
                    trust_env=False,
                    timeout=5,
                    headers={
                        "Accept-Encoding": "identity",
                        "Content-Type": "application/json",
                        "Authorization": "Bearer " + token,
                    },
                )
            )
            me, remote = read(c, "me/"), read(c, "me/roles/")
            require(
                me["username"] == username == remote["username"]
                and me["id"] == remote["userId"]
                and (me["id"] == tile.owner) == (who == INDIA)
                and me["is_active"] is True
                and remote["isActive"] is True
                and not me.get("groups")
                and not remote.get("groups"),
                "actor",
            )
            expected = (
                {
                    ("can_write", "Chart"),
                    ("can_read", "SecurityRestApi"),
                    ("datasource_access", f"[KestrelSynthetic].[sales](id:{tile.dataset})"),
                }
                if who == INDIA
                else set()
            )
            require(
                grants(remote["roles"])
                == {
                    "KestrelRead": {("can_read", k) for k in ("Chart", "Dataset", "CurrentUserRestApi")},
                    role: expected,
                },
                "grant",
            )
        owner, excluded = sessions[INDIA], sessions[VIEWER]

        def current():
            for who in local:
                binding(
                    identity.resolve(local[who], "reviseDashboard" if who == INDIA else "getDashboard"),
                    who,
                    revisions[who],
                )
            require(permit(meta, project, stage) == (tile, native), "changed_authority")

        if phase == "lose":
            csrf(owner, fixture.origin)
            for user in (excluded, owner):
                closed(user, "dashboard/", b'{"published":true}')
                closed(user, "sqllab/execute/", b"{}")
                closed(user, "chart/", b'{"permanent":true}')
                closed(user, "chart/", tile.payload.replace(b'"dashboards":[]', b'"dashboards":[1]'))
                closed(user, "chart/", tile.payload.replace(b"India", b"Other"), 403)
            closed(excluded, "chart/", tile.payload, 403)
            current()
            try:
                lose(owner, tile.payload)
            except Lost:
                return {"dropped": True}
            raise Unverified("loss_required")

        for _ in range(5):
            current()
        row = read(owner, f"chart/{native}")
        require(tile.matches(row, native), "changed_chart")
        with excluded.stream("GET", f"/api/v1/chart/{native}") as response:
            direct = response.status_code
            require(direct in (403, 404) and not any(response.iter_raw()), "viewer_detail")
        read(excluded, "chart/", discovery=())
        read(excluded, "dataset/", discovery=())
        denial = tiles(excluded, tile.query, blocked=True)
        observed = tiles(owner, tile.query, blocked=False)
        current()
        return {"direct": direct, "data": denial, "series": observed}


if __name__ == "__main__":
    try:
        (phase,) = sys.argv[1:]
        print(json.dumps(verify(phase), separators=(",", ":")))
    except Exception as exc:
        print(
            "R12 refused",
            type(exc).__name__,
            str(exc) if isinstance(exc, Unverified) else "",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
