"""Isolated PostgreSQL card checks. Install extensions and exercise revocation inside a rollback."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb

from apps import migrate
from apps.interactive.api import cards, pin
from apps.interactive.install import install, operator_id, profile
from src.kestrel.http.routes import Problem
from src.kestrel.store import bind


def require(value):
    if not value:
        raise AssertionError("dashboard contract")


def verify():
    require(profile() == "local_test")
    with migrate.admin("control", migrate.CONTROL) as db, db.transaction(force_rollback=True):
        install(db)
        db.execute("SET LOCAL ROLE k_control_owner")
        db.execute("SET LOCAL search_path=pg_catalog")
        tenant, owner = operator_id(db)
        expiry = datetime.now(UTC) + timedelta(minutes=5)
        source = SimpleNamespace(scope_version=uuid4(), release=uuid4(), inspect=False)
        thread, command, newer = uuid4(), uuid4(), uuid4()
        db.execute(
            """INSERT INTO kestrel.threads(tenant_id,owner_id,thread_id,title)
            VALUES (%s,%s,%s,'Private card check')""",
            (tenant, owner, thread),
        )
        db.execute(
            "INSERT INTO kestrel.branches(tenant_id,thread_id,branch_id,is_root) VALUES (%s,%s,%s,true)",
            (tenant, thread, uuid4()),
        )
        db.execute("SET LOCAL ROLE k_api")
        actor = bind(db, tenant, owner, expiry)
        require(actor.allows("edit_dashboard"))

        def turn(position, identity, scope, answered=True):
            data = {
                "kind": "query",
                "dimensions": 1,
                "types": ["text", "number", "integer", "number"],
                "columns": ["Team", "Time", "People", "Distance"],
                "units": ["", "hours", "staff", "km"],
                "rows": [["A", "4", "2", None], ["B", "3", "7", None]],
                "plan": {"rank": "none", "order": "auto", "calculation": "none"},
                "state": {},
                "sql": "private",
            }
            db.execute("SET LOCAL ROLE k_control_owner")
            db.execute(
                """INSERT INTO kestrel.live_requests
                (tenant_id,owner_id,thread_id,position,command_id,runtime_id,mode,question,
                auth_until,deadline,expires_at,policy_revision,scope_version,catalogue_id,
                dispatched,accounted,input_tokens,output_tokens,model_ms,phase,finished_at,result)
                VALUES (%s,%s,%s,%s,%s,%s,'local_test','Synthetic card',%s,
                clock_timestamp()+interval '30 seconds',%s,%s,%s,%s,true,%s,20,5,30,
                %s,clock_timestamp(),%s)""",
                (
                    tenant,
                    owner,
                    thread,
                    position,
                    identity,
                    uuid4(),
                    expiry,
                    expiry,
                    actor.policy_revision,
                    scope.scope_version,
                    scope.release,
                    answered,
                    "answered" if answered else "unknown",
                    Jsonb(data) if answered else None,
                ),
            )
            db.execute("SET LOCAL ROLE k_api")

        def save(payload, access=source):
            require(pin(db, actor, access, payload) == {"saved": True})

        def refused(code, payload, access=source):
            try:
                with db.transaction(force_rollback=True):
                    save(payload, access)
            except Problem as exc:
                require(exc.code == code)
                return
            raise AssertionError("invalid card accepted")

        def listing(access=source):
            page = cards(db, actor, access, {"offset": 0})
            require(not page["more"])
            return page["items"]

        turn(1, command, source)
        card = {
            "command": str(command),
            "card": str(uuid4()),
            "board": "Work",
            "chart": "bar",
            "measure": 1,
        }
        for bad in (True, 1.0, -1, "1", None, 2, 3, 9):
            refused("invalid_input", dict(card, measure=bad))
        for bad in ("table", "kpi", "histogram", "line", "stacked", "pie"):
            refused("invalid_input", dict(card, chart=bad))
        save(card)
        save(card)
        (first,) = listing()
        require(first["measure"] == 1 and first["revision"] == 1)
        require(first["result"]["series"] == [["table", "bar"], ["bar"], []])
        require("sql" not in first["result"] and "state" not in first["result"])
        refused("already_pinned", dict(card, measure=0))
        edit = dict(card, revision=1)
        del edit["measure"]
        save(edit)
        save(edit)
        require(listing()[0]["measure"] == 0 and listing()[0]["revision"] == 2)
        refused("stale_dashboard", dict(card, revision=1))
        save(dict(card, card=str(uuid4()), board="Another"))
        refused("already_pinned", dict(card, board="Another", revision=2))
        save(dict(card, revision=2))
        require(any(r["measure"] == 1 and r["revision"] == 3 for r in listing()))

        # Changing the catalogue revokes both reads and edits from an earlier result.
        changed = SimpleNamespace(scope_version=source.scope_version, release=uuid4(), inspect=False)
        turn(2, newer, changed)
        require(not listing(changed))
        refused("result_unavailable", card, changed)
        refused("stale_dashboard", dict(card, command=str(newer), revision=3), changed)
        with db.transaction(force_rollback=True):
            db.execute("SELECT set_config('kestrel.view_dashboard','false',true)")
            require(not listing())
        try:
            with db.transaction(force_rollback=True):
                db.execute("UPDATE kestrel.live_cards SET measure=9 WHERE card_id=%s", (card["card"],))
        except psycopg.errors.CheckViolation:
            pass
        else:
            raise AssertionError("out-of-range measure accepted by storage")
        turn(3, uuid4(), changed, False)
        require(len(listing()) == 2 and all(item["locked"] for item in listing()))
        refused("result_unavailable", dict(card, revision=3))
    print(
        "PASS series, duplicate and stale edits, dashboard withdrawal, catalogue drift and locked sources"
    )


if __name__ == "__main__":
    verify()
