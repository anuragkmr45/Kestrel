"""Serializable command keys and compact, transactionally durable HTTP receipts."""

import json
from dataclasses import dataclass
from hashlib import sha256
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.types.json import Jsonb

from ..http.contract import OPERATIONS, validate
from ..http.routes import Call, Problem
from . import access
from .pages import instant


def normalized(call: Call) -> dict:
    return {k: str(UUID(v)) if k.endswith("_id") else v for k, v in call.args.get("body", {}).items()}


def fingerprint(call: Call) -> str:
    op = OPERATIONS[call.operation]
    path = op.path
    for name, field, where in op.params:
        if where == "path":
            path = path.replace("{" + field + "}", str(UUID(call.args[name])))
    document = [op.method, path, normalized(call) if "body" in call.args else None]
    raw = json.dumps(
        document, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )
    return sha256(raw.encode("utf-8")).hexdigest()


def ticket(thread_id, branch_id, turn_id):
    url = "/v1/turns/" + str(turn_id)
    return dict(
        thread_id=str(thread_id),
        branch_id=str(branch_id),
        turn_id=str(turn_id),
        status_url=url,
        events_url=url + "/events",
    )


@dataclass(frozen=True, slots=True)
class Reservation:
    receipt: dict
    won: bool


def reserve(c: Connection, call: Call, doc: dict) -> Reservation:
    op = OPERATIONS[call.operation]
    validate(op.response, doc)
    key = (
        call.principal.tenant_id,
        call.principal.principal_id,
        op.name,
        UUID(call.args["idempotency_key"]),
    )
    digest = fingerprint(call)
    # The title can be reconstructed from the identical command, so it is not stored twice.
    saved = {k: v for k, v in doc.items() if k != "title"}
    inserted = c.execute(
        """INSERT INTO idempotency
        (tenant_id,principal_id,action,request_key,request_digest,receipt,http_status,retain_until)
        VALUES (%s,%s,%s,%s,%s,%s,%s,CASE WHEN %s THEN clock_timestamp()+interval '168 hours' END)
        ON CONFLICT DO NOTHING RETURNING request_key""",
        (*key, digest, Jsonb(saved), op.status, op.status != 202),
    ).fetchone()
    if inserted:
        return Reservation(doc, True)
    # READ COMMITTED takes a fresh snapshot after any contested unique-key wait.
    old = access.found(
        c.execute(
            """SELECT request_digest,receipt,http_status FROM idempotency
        WHERE tenant_id=%s AND principal_id=%s AND action=%s AND request_key=%s""",
            key,
        ).fetchone()
    )
    if old[0] != digest:
        raise Problem(409, "idempotency_conflict")
    if old[2] != op.status:
        raise Problem(503, "receipt_unavailable")
    prior = old[1]
    if op.name == "createThread":
        try:
            access.thread(c, prior["thread_id"])
        except Problem:
            raise Problem(403, "action_denied") from None
        prior["title"] = doc["title"]
    if "turn_id" in prior:
        access.turn(c, prior["turn_id"])
    validate(op.response, prior)
    return Reservation(prior, False)


def audit(c: Connection, call: Call, *, turn_id=None, decision="accepted"):
    p = call.principal
    c.execute(
        """INSERT INTO audit(tenant_id,audit_id,principal_id,turn_id,action,decision,policy_revision,trace_ref)
       VALUES(%s,gen_random_uuid(),%s,%s,%s,%s,%s,%s)""",
        (
            p.tenant_id,
            p.principal_id,
            turn_id,
            call.operation,
            decision,
            p.policy_revision,
            str(call.request_id),
        ),
    )


def create_thread(c: Connection, call: Call):
    p = call.principal
    title = call.args["body"]["title"]
    created = c.execute("SELECT clock_timestamp()").fetchone()[0]
    key, root = uuid4(), uuid4()
    r = reserve(c, call, access.thread_doc((created, key, title, root)))
    if r.won:
        c.execute(
            """INSERT INTO threads(tenant_id,thread_id,owner_id,title,created_at,updated_at)
           VALUES(%s,%s,%s,%s,%s,%s)""",
            (p.tenant_id, key, p.principal_id, title, created, created),
        )
        c.execute(
            """INSERT INTO branches(tenant_id,thread_id,branch_id,is_root,created_at)
           VALUES(%s,%s,%s,true,%s)""",
            (p.tenant_id, key, root, created),
        )
        audit(c, call)
    return r.receipt


def create_branch(c: Connection, call: Call):
    thread_id = str(UUID(call.args["thread_id"]))
    access.thread(c, thread_id)
    body = normalized(call)
    state = access.parent(c, thread_id, body.get("from_turn_id"))
    created = c.execute("SELECT clock_timestamp()").fetchone()[0]
    key = uuid4()
    r = reserve(
        c,
        call,
        dict(thread_id=thread_id, branch_id=str(key), created_at=instant(created), version=0, **body),
    )
    if r.won:
        c.execute(
            """INSERT INTO branches(tenant_id,thread_id,branch_id,fork_state_id,head_state_id,created_at)
           VALUES(%s,%s,%s,%s,%s,%s)""",
            (call.principal.tenant_id, thread_id, key, state, state, created),
        )
        audit(c, call)
    return r.receipt


def create_turn(c: Connection, call: Call, release_id: UUID, *, revision=None):
    p = call.principal
    body = normalized(call)
    if revision:
        if not p.allows("analyze") or not p.allows("edit_dashboard"):
            raise Problem(403, "action_denied")
        thread_id = UUID(body["thread_id"])
        if revision.thread != thread_id:
            raise Problem(404, "not_found")
        body["dashboard_id"] = call.args["dashboard_id"]
        body["referenced_result_id"] = revision.spec.result
    else:
        thread_id = UUID(call.args["thread_id"])
    branch_id = UUID(body["branch_id"])
    access.thread(c, thread_id)
    access.evidence(c, thread_id, body.get("referenced_result_id"))
    access.dashboard(c, thread_id, body.get("dashboard_id"))
    r = reserve(c, call, ticket(thread_id, branch_id, uuid4()))
    if not r.won:
        return r.receipt
    if revision:
        from ..worker.revisions import pointer

        latest, version_hash, _ = access.found(pointer(c, thread_id, revision.spec.dashboard, lock=True))
        if latest != body["base_revision"] or version_hash != revision.digest:
            raise Problem(409, "revision_conflict", current_revision=latest)
        if c.execute(
            """SELECT 1 FROM turns WHERE dashboard_id=%s AND base_revision IS NOT NULL
           AND status IN ('queued','running','needs_input','reconciling') LIMIT 1""",
            (revision.spec.dashboard,),
        ).fetchone():
            raise Problem(409, "dashboard_busy", current_revision=latest)
    version, head = access.found(
        c.execute(
            """SELECT version,head_state_id FROM branches
        WHERE thread_id=%s AND branch_id=%s FOR UPDATE""",
            (thread_id, branch_id),
        ).fetchone()
    )
    if version != body["expected_version"]:
        raise Problem(409, "version_conflict", current_version=version)
    if head is not None:
        head_turn = access.found(
            c.execute(
                "SELECT turn_id FROM analysis_states WHERE state_id=%s AND thread_id=%s",
                (head, thread_id),
            ).fetchone()
        )[0]
        # Expiry is resolved by the reducer. Lost ownership and policy drift block admission.
        access.found(
            c.execute(
                """SELECT 1 FROM turns WHERE turn_id=%s AND admitted_scope=%s
            AND admitted_policy=%s""",
                (head_turn, p.scope_ref, p.policy_revision),
            ).fetchone()
        )
    if c.execute(
        """SELECT 1 FROM turns WHERE branch_id=%s AND
        status IN ('queued','running','needs_input','reconciling') LIMIT 1""",
        (branch_id,),
    ).fetchone():
        raise Problem(409, "branch_busy", current_version=version)
    if not c.execute("SELECT kestrel.capacity_available()").fetchone()[0]:
        raise Problem(429, "admission_limited", retry_after=2)
    key = r.receipt["turn_id"]
    c.execute(
        """INSERT INTO turns(tenant_id,turn_id,thread_id,branch_id,expected_version,input_text,
        release_id,referenced_result_id,dashboard_id,correlation_id,admitted_scope,admitted_policy,base_revision)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (
            p.tenant_id,
            key,
            thread_id,
            branch_id,
            version,
            body["text"],
            release_id,
            body.get("referenced_result_id"),
            body.get("dashboard_id"),
            call.request_id,
            p.scope_ref,
            p.policy_revision,
            body["base_revision"] if revision else None,
        ),
    )
    c.execute("SELECT append_event(%s,%s)", (p.tenant_id, key))
    audit(c, call, turn_id=key)
    return r.receipt


def cancel(c: Connection, call: Call):
    key = UUID(call.args["turn_id"])
    thread, branch, *_ = access.turn(c, key)
    r = reserve(c, call, ticket(thread, branch, key))
    if not r.won:
        return r.receipt
    _, _, status, requested = access.turn(c, key, lock=True)
    if status not in ("queued", "running", "needs_input", "reconciling"):
        raise Problem(409, "already_terminal")
    if not requested:
        if status in ("queued", "needs_input"):
            c.execute(
                """UPDATE turns SET status='cancelled',stage='cancel',cancel_requested_at=clock_timestamp(),
                         finished_at=clock_timestamp(),reason_code='cancelled' WHERE turn_id=%s""",
                (key,),
            )
        else:
            c.execute(
                """UPDATE turns SET stage='cancel',cancel_requested_at=clock_timestamp()
                      WHERE turn_id=%s""",
                (key,),
            )
        c.execute("SELECT append_event(%s,%s)", (call.principal.tenant_id, key))
    audit(c, call, turn_id=key)
    return r.receipt


def feedback(c: Connection, call: Call):
    key = UUID(call.args["turn_id"])
    _, _, status, _ = access.turn(c, key)
    r = reserve(c, call, dict(feedback_id=str(uuid4()), turn_id=str(key)))
    if not r.won:
        return r.receipt
    if status in ("queued", "running", "needs_input", "reconciling"):
        raise Problem(409, "not_terminal")
    body = call.args["body"]
    c.execute(
        """INSERT INTO feedback(tenant_id,feedback_id,turn_id,category,comment)
                 VALUES(%s,%s,%s,%s,%s)""",
        (call.principal.tenant_id, r.receipt["feedback_id"], key, body["category"], body.get("comment")),
    )
    audit(c, call, turn_id=key)
    return r.receipt
