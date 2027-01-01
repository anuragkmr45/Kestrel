"""PostgreSQL 17, isolated synthetic QA only. All fixtures roll back together."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4

import psycopg

from apps import migrate
from apps.interactive.api import ask, frozen
from apps.interactive.install import operator_id, profile
from apps.interactive.isolation import Review, isolate
from src.kestrel.http.routes import Problem
from src.kestrel.store import bind


def require(value):
    if not value:
        raise RuntimeError("isolation regression")


def verify():
    require(profile() == "local_test")
    with migrate.admin("control", migrate.CONTROL) as db, db.transaction(force_rollback=True):
        db.execute("SET LOCAL ROLE k_control_owner")
        db.execute("SET LOCAL search_path=pg_catalog")
        db.execute("SELECT pg_advisory_xact_lock(196023,56)")
        tenant, owner = operator_id(db)
        before = db.execute("SELECT count(*) FROM kestrel.retired_dispatch").fetchone()
        run, thread, new, other, release = (uuid4() for _ in range(5))
        start = datetime.now(UTC).replace(microsecond=0) - timedelta(seconds=14)
        until = start + timedelta(hours=6)
        db.execute(
            """INSERT INTO kestrel.threads(tenant_id,owner_id,thread_id,title)
            VALUES(%s,%s,%s,'Temporary isolation check'),(%s,%s,%s,'Separate conversation')""",
            (tenant, owner, thread, tenant, owner, other),
        )
        db.execute(
            """INSERT INTO kestrel.branches(tenant_id,thread_id,branch_id,is_root)
            VALUES(%s,%s,%s,true),(%s,%s,%s,true)""",
            (tenant, thread, uuid4(), tenant, other, uuid4()),
        )
        require(
            db.execute(
                """INSERT INTO kestrel.live_sessions
            (tenant_id,owner_id,runtime_id,mode,expires_at,catalogue_id,available)
            VALUES(%s,%s,%s,'local_test',%s,%s,false)
            ON CONFLICT(tenant_id,owner_id) DO UPDATE SET runtime_id=excluded.runtime_id,
            expires_at=excluded.expires_at WHERE NOT live_sessions.available""",
                (tenant, owner, run, start + timedelta(seconds=13), release),
            ).rowcount
            == 1
        )
        db.execute(
            """INSERT INTO kestrel.live_service
            (tenant_id,owner_id,runtime_id,started_at,ends_at,epoch,state)
            VALUES(%s,%s,%s,%s,%s,2,'connected')""",
            (tenant, owner, run, start, until),
        )

        def receipt(ref, history, position, phase, parent=None):
            ok = phase != "unknown"
            key = uuid4()
            db.execute(
                """INSERT INTO kestrel.live_requests
                (tenant_id,owner_id,thread_id,position,command_id,runtime_id,mode,question,
                 admitted_at,deadline,auth_until,expires_at,policy_revision,scope_version,catalogue_id,
                 dispatched,accounted,input_tokens,output_tokens,model_ms,phase,finished_at,result,parent_id)
                VALUES(%s,%s,%s,%s,%s,%s,'local_test','Synthetic question',%s,%s,%s,%s,%s,%s,%s,
                 true,%s,%s,%s,%s,%s,clock_timestamp(),%s::jsonb,%s)""",
                (
                    tenant,
                    owner,
                    history,
                    position,
                    key,
                    ref,
                    start + timedelta(seconds=2 * position),
                    start + timedelta(seconds=10),
                    until,
                    until,
                    uuid4(),
                    uuid4(),
                    release,
                    ok,
                    220 if ok else None,
                    9 if ok else None,
                    300 if ok else None,
                    phase,
                    '{"state": {}}' if phase == "answered" else None,
                    parent,
                ),
            )
            return key

        accepted = receipt(run, thread, 1, "answered")
        card = uuid4()

        def pin():
            db.execute(
                """INSERT INTO kestrel.live_cards(tenant_id,owner_id,card_id,command_id,board,chart)
                VALUES(%s,%s,%s,%s,'Temporary','table')""",
                (tenant, owner, card, accepted),
            )

        pin()
        receipt(run, thread, 2, "unknown")
        info = {
            "mac": "MAC-RESIDENT-999",
            "gpu": "GPU-CONTINUOUS-999",
            "start": int(start.timestamp()),
            "end": int(until.timestamp()),
            "epoch": 2,
            "proof_scope": sha256(run.bytes).hexdigest(),
            "dispatched_at": int(start.timestamp()) + 9,
            "prefix": [{"phase": "answered", "input": 220, "output": 9, "latency": 300}],
            "outcome": "invalid_plan_not_delivered",
            "gpu_input": 200,
            "gpu_output": 11,
            "gpu_ms": 5000,
        }

        def refused(candidate):
            try:
                with db.transaction():
                    isolate(db, Review.model_validate(candidate))
            except (
                PermissionError,
                ValueError,
                psycopg.errors.RaiseException,
                psycopg.errors.UniqueViolation,
            ):
                return
            raise RuntimeError("unsafe isolation accepted")

        refused(info)
        db.execute(
            "UPDATE kestrel.live_service SET state='unsettled',changed_at=clock_timestamp() WHERE runtime_id=%s",
            (run,),
        )
        for bad in [
            {"epoch": 3},
            {"proof_scope": sha256(new.bytes).hexdigest()},
            {"prefix": [{**info["prefix"][0], "input": 221}]},
            {"outcome": "timeout"},
            {"dispatched_at": info["start"] + 1},
            {"extra": True},
        ]:
            refused({**info, **bad})

        def check_gate(expected):
            db.execute("SET LOCAL ROLE k_worker")
            bind(db, tenant, owner, until)
            require(
                db.execute(
                    """SELECT kestrel.live_attachable(%s,true),
                kestrel.live_attachable(%s,false),kestrel.live_attachable(%s,true)""",
                    (new, new, run),
                ).fetchone()
                == (expected, False, False)
            )
            db.execute("SET LOCAL ROLE k_control_owner")

        check_gate(False)
        db.execute(
            "UPDATE kestrel.threads SET archived_at=clock_timestamp() WHERE thread_id=%s", (thread,)
        )
        check_gate(False)
        db.execute("UPDATE kestrel.threads SET archived_at=NULL WHERE thread_id=%s", (thread,))
        isolate(db, Review.model_validate(info))
        check_gate(True)
        refused(info)
        for role in ("k_api", "k_worker"):
            require(
                not db.execute(
                    """SELECT has_table_privilege(%s,'kestrel.retired_dispatch',
                'SELECT, INSERT, UPDATE, DELETE, TRUNCATE')""",
                    (role,),
                ).fetchone()[0]
            )
        db.execute("SET LOCAL ROLE k_api")
        db.execute("SET LOCAL search_path=kestrel,pg_catalog")
        actor = bind(db, tenant, owner, until)
        require(frozen(db, thread) and not frozen(db, other))
        require(db.execute("SELECT kestrel.live_source_open(%s)", (accepted,)).fetchone() == (False,))
        try:
            ask(
                db,
                actor,
                SimpleNamespace(release=release),
                {
                    "thread": str(thread),
                    "command": str(uuid4()),
                    "version": 2,
                    "question": "Try a different question",
                },
                "local_test",
            )
        except Problem as exc:
            require(exc.status == 409 and exc.code == "unresolved_conversation")
        else:
            raise RuntimeError("frozen conversation reopened")
        db.execute("SET LOCAL ROLE k_control_owner")
        for action in (
            lambda: receipt(new, thread, 3, "clarify"),
            lambda: receipt(run, other, 1, "clarify"),
            lambda: receipt(new, other, 1, "clarify", accepted),
            lambda: db.execute("UPDATE kestrel.live_cards SET revision=2 WHERE card_id=%s", (card,)),
            pin,
            lambda: db.execute("DELETE FROM kestrel.retired_dispatch WHERE runtime_id=%s", (run,)),
        ):
            try:
                with db.transaction():
                    action()
            except psycopg.errors.RaiseException:
                continue
            raise RuntimeError("guarded write succeeded")
        receipt(new, other, 1, "clarify")
        receipt(new, other, 2, "unknown")
        check_gate(False)
        require(
            db.execute(
                "SELECT phase,accounted FROM kestrel.live_requests WHERE runtime_id=%s ORDER BY position",
                (run,),
            ).fetchall()
            == [("answered", True), ("unknown", False)]
        )
    with migrate.admin("control", migrate.CONTROL) as db:
        require(db.execute("SELECT count(*) FROM kestrel.retired_dispatch").fetchone() == before)
    print(
        "PASS owner isolation, serial prefix, archived hold, immutable unknown, blocked branch and card edits, new conversation, second hold and rollback"
    )


if __name__ == "__main__":
    verify()
