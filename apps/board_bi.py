"""Single-dispatch private Superset 6.1.0 adapter for the synthetic comparison project."""

import json
import os
import time
from contextlib import ExitStack, contextmanager
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

import httpx

from apps.bi_loss import csrf
from apps.bi_probe import INDIA, SHARED, VIEWER, connection, login, transport
from apps.bi_tiles import tiles
from checks.bi_visibility import BINDINGS, grants, read, require
from src.kestrel.adapters.layout import positions, request
from src.kestrel.adapters.superset import Tile, encode
from src.kestrel.deployment import PORT, socket_path
from src.kestrel.domain.dashboard import TITLE, Binding, Conflict, Pending, Receipt
from src.kestrel.store import LocalAdmission

PERMIT = Path("/run/kestrel/bi-approvals/current")


def observer():
    return LocalAdmission.connect(
        host=str(socket_path("k_bi_review")),
        port=PORT,
        user="k_bi_review",
        dbname="kestrel_bi_meta",
        autocommit=True,
        connect_timeout=2,
    )


def active(meta):
    rows = meta.execute(
        "SELECT actor,dataset,instance,source,ranked,fixed FROM qa_write.active LIMIT 2"
    ).fetchall()
    if len(rows) != 1:
        raise PermissionError
    actor, dataset, instance, source, ranked, fixed = rows[0]
    return Binding(instance=instance, dataset=dataset, owner=actor, source=source), ranked, fixed


def identity(client, who, link):
    username, role = BINDINGS[who][2:]
    me, remote = read(client, "me/"), read(client, "me/roles/")
    require(
        me["username"] == username == remote["username"]
        and me["id"] == remote["userId"]
        and (me["id"] == link.owner) == (who == INDIA)
        and me["is_active"] is True
        and remote["isActive"] is True
        and not me.get("groups")
        and not remote.get("groups"),
        "identity",
    )
    extra = (
        {
            ("can_write", "Chart"),
            ("can_write", "Dashboard"),
            ("can_read", "SecurityRestApi"),
            ("datasource_access", f"[KestrelSynthetic].[sales](id:{link.dataset})"),
        }
        if who == INDIA
        else set()
    )
    require(
        grants(remote["roles"])
        == {
            "KestrelRead": {
                ("can_read", k) for k in ("Chart", "Dataset", "Dashboard", "CurrentUserRestApi")
            },
            role: extra,
        },
        "grants",
    )


def target(intent, history):
    return history["draft"].intent.marker if intent.step == "layout" else intent.marker


@contextmanager
def permit(intent, history):
    """One short-lived exact-body permit. The server consumes its marker durably before writing."""
    link = intent.spec.binding
    data = dict(
        project=os.environ["KESTREL_DRAFT_PROJECT"],
        actor=link.owner,
        source=link.source,
        wire=intent.wire,
        step=intent.step,
        marker=str(intent.marker),
        target=str(target(intent, history)),
        previous=history["draft"].receipt.version if intent.step == "layout" else None,
        expires=time.time() + 6,
    )
    temp = PERMIT.with_suffix(".new")
    with open(temp, "xb", opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW, 0o600)) as f:
        f.write(encode(data).encode())
        os.fchmod(f.fileno(), 0o640)
    os.replace(temp, PERMIT)
    try:
        yield
    finally:
        PERMIT.unlink(missing_ok=True)


def preview(client, wire, saved, binding):
    rows = tiles(client, wire.body, blocked=False)
    saved.match([dict(product_id=p, inr_2025=Decimal(a), inr_2024=Decimal(b)) for p, a, b in rows])
    return Receipt(native=binding.dataset, version=sha256(encode(rows).encode()).hexdigest())


def witness(meta, intent, history, *, attached=False):
    rows = meta.execute(
        """SELECT step,digest,target,native,private,links,version
        FROM qa_write.witness WHERE marker=%s LIMIT 2""",
        (intent.marker,),
    ).fetchall()
    if len(rows) != 1:
        raise Pending
    step, wire, object_id, native, private, links, version = rows[0]
    if (step, wire, object_id) != (
        intent.step,
        intent.wire,
        target(intent, history),
    ) or private is not True:
        raise Conflict
    if step == "layout":
        if native != history["draft"].receipt.native or links != sorted(
            history[k].receipt.native for k in ("chart_bar", "chart_table")
        ):
            raise Conflict
    elif links != ([history["draft"].receipt.native] if attached else []):
        raise Conflict
    return Receipt(native=native, version=version)


def match_chart(found, intent, native, history, attached):
    link = intent.spec.binding
    kind = (
        "table"
        if intent.step == "chart_table"
        else ("horizontal_bar" if intent.spec.orientation == "horizontal" else "bar")
    )
    tile = Tile(intent.marker, link.dataset, link.owner, kind)
    if attached:
        refs = found.get("dashboards")
        if not (
            type(refs) is list
            and len(refs) == 1
            and type(refs[0]) is dict
            and refs[0].get("id") == history["draft"].receipt.native
        ):
            raise Conflict
        found = found | {"dashboards": []}
    if not tile.matches(found, native):
        raise Conflict


def match_dashboard(found, intent, native, history):
    key = target(intent, history)
    if not (
        found.get("id") == native
        and found.get("uuid") == str(key)
        and found.get("slug") == "kestrel-" + key.hex
        and found.get("dashboard_title") == TITLE
        and found.get("roles") == []
        and found.get("published") is False
        and [owner["id"] for owner in found["owners"]] == [intent.spec.binding.owner]
    ):
        raise Conflict
    if intent.step == "layout" and json.loads(found["position_json"]) != positions(
        intent.marker, history
    ):
        raise Conflict


def denied(client, path):
    with client.stream("GET", "/api/v1/" + path) as response:
        require(
            response.status_code in (403, 404)
            and response.headers.get("cache-control") == "private, no-store"
            and not any(response.iter_raw()),
            "viewer_direct",
        )


class Native:
    """Two in-memory mTLS sessions. Every operation rechecks the complete assignment graph."""

    def __init__(self):
        self.stack = ExitStack()
        self.stamp = None

    def close(self):
        self.stack.close()
        self.stamp = None

    def sessions(self, link):
        info = (SHARED / "binding").lstat()
        stamp = link, info.st_ino, info.st_mtime_ns
        if stamp == self.stamp and time.monotonic() < self.until:
            return
        self.close()
        fixture, ctx, passwords = connection()
        require(fixture.dataset == link.dataset, "source")
        clients = []
        for who in (INDIA, VIEWER):
            token = login(fixture, ctx, who, passwords.pop(who), transport=transport(ctx))
            client = self.stack.enter_context(
                httpx.Client(
                    base_url=fixture.origin,
                    transport=transport(ctx),
                    trust_env=False,
                    timeout=3,
                    headers={
                        "Accept-Encoding": "identity",
                        "Content-Type": "application/json",
                        "Authorization": "Bearer " + token,
                    },
                )
            )
            identity(client, who, link)
            clients.append(client)
        self.owner, self.viewer = clients
        csrf(self.owner, fixture.origin)
        self.stamp = stamp
        self.until = time.monotonic() + 90

    def issue(self, intent, history, wire):
        if intent.read:
            return  # Observation itself runs the read-only preview.
        with (
            permit(intent, history),
            self.owner.stream(wire.method, wire.path, content=wire.body) as response,
        ):
            require(
                response.status_code == (201 if wire.method == "POST" else 200),
                "native_write_" + str(response.status_code),
            )
            # Operator-only transport fault in the disposable container. No response ID is trusted.
            drop = Path("/tmp/drop-" + intent.step)
            if drop.exists():
                drop.unlink()
                raise Pending

    def observe(self, meta, intent, history, saved, *, attached=False):
        if intent.step not in history and Path("/tmp/hold-" + intent.step).exists():
            raise Pending
        if intent.read:
            wire = request(intent.spec, intent.step, intent.marker, history)
            receipt = preview(self.owner, wire, saved, intent.spec.binding)
            tiles(self.viewer, wire.body, blocked=True)
            return receipt
        proof = witness(meta, intent, history, attached=attached)
        path = f"{intent.kind}/{proof.native}"
        found = read(self.owner, path)
        if intent.kind == "chart":
            match_chart(found, intent, proof.native, history, attached)
        else:
            match_dashboard(found, intent, proof.native, history)
        denied(self.viewer, path)
        if witness(meta, intent, history, attached=attached) != proof:
            raise Conflict
        return proof

    def verify(self, meta, history, saved):
        for step in ("preview_bar", "preview_table", "chart_bar", "chart_table", "layout"):
            entry = history[step]
            current = self.observe(
                meta, entry.intent, history, saved, attached=step.startswith("chart_")
            )
            if current != entry.receipt:
                raise Conflict
        for kind in ("chart/", "dataset/", "dashboard/"):
            read(self.viewer, kind, discovery=())
        saved.current()
