"""Rollback-only PostgreSQL evidence for dynamic feedback, reviewer control and scope isolation."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import psycopg

from apps import migrate
from apps.interactive.api import history
from apps.interactive.feedback import CATEGORIES, review, submit
from apps.interactive.install import install, operator_id, profile
from src.kestrel.http.routes import Problem
from src.kestrel.store import bind


def require(value):
    if not value:
        raise AssertionError("feedback check")


def verify():
    require(profile() == "local_test")
    with migrate.admin("control", migrate.CONTROL) as db, db.transaction(force_rollback=True):
        install(db)

        def role(name):
            require(name in ("k_control_owner", "k_api", "k_worker"))
            db.execute("SET LOCAL ROLE " + name)
            db.execute("SET LOCAL search_path=kestrel,pg_catalog")

        role("k_control_owner")
        tenant, owner = operator_id(db)
        now = datetime.now(UTC)
        expiry = now + timedelta(minutes=5)
        thread, command, other, key, scope, release = [uuid4() for _ in range(6)]
        source = SimpleNamespace(scope_version=scope, release=release, inspect=False)
        db.execute(
            "INSERT INTO threads(tenant_id,owner_id,thread_id,title) VALUES (%s,%s,%s,'Scoped QA')",
            (tenant, owner, thread),
        )
        db.execute(
            "INSERT INTO branches(tenant_id,thread_id,branch_id,is_root) VALUES (%s,%s,%s,true)",
            (tenant, thread, uuid4()),
        )
        role("k_api")
        actor = bind(db, tenant, owner, expiry)

        def receipt(id, position, phase):
            role("k_control_owner")
            ok = phase != "unknown"
            db.execute(
                """INSERT INTO live_requests
                 (tenant_id,owner_id,thread_id,position,command_id,runtime_id,mode,question,
                 auth_until,deadline,expires_at,policy_revision,scope_version,catalogue_id,
                 dispatched,accounted,input_tokens,output_tokens,model_ms,phase,finished_at,result,model_rejected,message)
                 VALUES(%s,%s,%s,%s,%s,%s,'local_test','Synthetic request',%s,
                    clock_timestamp()+interval '30 seconds',%s,%s,%s,%s,true,%s,100,20,150,
                    %s,clock_timestamp(),%s::jsonb,%s,'Synthetic response')""",
                (
                    tenant,
                    owner,
                    thread,
                    position,
                    id,
                    uuid4(),
                    expiry,
                    expiry,
                    actor.policy_revision,
                    scope,
                    release,
                    ok,
                    phase,
                    '{"kind":"query","sql":"private","state":{}}' if phase == "answered" else None,
                    phase == "failed",
                ),
            )
            role("k_api")

        receipt(command, 1, "answered")
        receipt(other, 2, "clarify")

        def refused(error, fn):
            try:
                with db.transaction(force_rollback=True):
                    fn()
            except error:
                return
            raise AssertionError("unsafe feedback accepted")

        def send(cmd=command, uid=key, tags=None, note="An input is missing.", access=source):
            return submit(
                db, actor, access, cmd, uid, sorted(CATEGORIES) if tags is None else tags, note
            )

        def visible(access=source):
            return history(db, actor, access, {"thread": str(thread), "before": 0})["items"][0]

        def decide(rev=1, note="Use the approved definition at ticket grain."):
            review(
                db,
                tenant=tenant,
                owner=owner,
                feedback=key,
                revision=rev,
                reference="QA-REPORT-" + str(rev),
                explanation=note,
            )

        for tags in ([], ["wrong_payment"], ["wrong_answer"] * 2, [False]):
            refused(ValueError, lambda tags=tags: send(tags=tags))
        for note in ("sample@example.invalid", "UPDATE notes SET tag", "a" * 301, "<img>", "too\nlong"):
            refused(ValueError, lambda note=note: send(note=note))
        refused(Problem, lambda: send(cmd=uuid4()))
        different = SimpleNamespace(scope_version=scope, release=uuid4(), inspect=True)
        refused(Problem, lambda: send(access=different))
        receipt1 = send()
        require(receipt1 == send(tags=sorted(CATEGORIES, reverse=True)))
        require(set(receipt1["categories"]) == CATEGORIES and len(receipt1) == 3)
        refused(Problem, lambda: send(cmd=other))
        refused(Problem, lambda: send(uid=uuid4()))
        refused(Problem, lambda: send(note="Altered body"))
        refused(ValueError, decide)
        require(visible()["feedback"]["state"] == "recorded" and "An input" not in str(visible()))
        require(visible(different) == {"position": 1, "phase": "withdrawn"})
        require("sql" not in visible()["result"] and "state" not in visible()["result"])
        refused(psycopg.errors.InsufficientPrivilege, lambda: db.execute("DELETE FROM live_feedback"))
        refused(
            psycopg.errors.InsufficientPrivilege,
            lambda: db.execute("INSERT INTO live_correction DEFAULT VALUES"),
        )
        require(
            send(cmd=other, uid=uuid4(), tags=["interpretation"], note="")["categories"]
            == ["interpretation"]
        )
        role("k_worker")
        refused(
            psycopg.errors.InsufficientPrivilege, lambda: db.execute("SELECT comment FROM live_feedback")
        )
        role("k_control_owner")
        refused(psycopg.errors.RaiseException, lambda: decide(note=None))
        refused(psycopg.errors.RaiseException, lambda: decide(2))
        decide()
        refused(psycopg.errors.RaiseException, lambda: decide(1))
        role("k_api")
        require(
            visible()["feedback"]["state"] == "corrected"
            and "grain" in visible()["feedback"]["explanation"]
        )
        with db.transaction(force_rollback=True):
            db.execute("SELECT set_config('kestrel.principal_id',%s,true)", (str(uuid4()),))
            require(db.execute("SELECT count(*) FROM live_feedback").fetchone() == (0,))
            require(db.execute("SELECT count(*) FROM live_correction").fetchone() == (0,))
        role("k_control_owner")
        with db.transaction(force_rollback=True):
            db.execute("UPDATE entitlements SET read_result=false WHERE principal_id=%s", (owner,))
            refused(ValueError, lambda: decide(2, None))
        decide(2, None)
        refused(psycopg.errors.RaiseException, lambda: decide(3, None))
        role("k_api")
        require(
            visible()["feedback"]["state"] == "withdrawn"
            and visible()["feedback"]["explanation"] is None
        )
        failed = uuid4()
        receipt(failed, 3, "failed")
        refused(Problem, lambda: send(cmd=failed, uid=uuid4()))
        refused(
            psycopg.errors.InsufficientPrivilege,
            lambda: db.execute(
                """INSERT INTO live_feedback(tenant_id,owner_id,command_id,feedback_id,categories,comment)
               VALUES (%s,%s,%s,%s,ARRAY['interpretation'],'')""",
                (tenant, owner, failed, uuid4()),
            ),
        )
        receipt(uuid4(), 4, "unknown")
        refused(Problem, send)
        role("k_control_owner")
        refused(ValueError, lambda: decide(3))
        require(
            db.execute("SELECT count(*) FROM live_feedback WHERE command_id=%s", (command,)).fetchone()
            == (1,)
        )
        require(
            db.execute(
                "SELECT phase,result->>'sql' FROM live_requests WHERE command_id=%s", (command,)
            ).fetchone()
            == ("answered", "private")
        )
        db.execute("UPDATE threads SET archived_at=clock_timestamp() WHERE thread_id=%s", (thread,))
        role("k_api")
        require(not db.execute("SELECT 1 FROM live_feedback WHERE feedback_id=%s", (key,)).fetchone())
    print(
        "PASS scoped feedback, eight tags, immutable receipt and correction, duplicate/owner conflicts, policy change, rollback, frozen and archived threads"
    )


if __name__ == "__main__":
    verify()
