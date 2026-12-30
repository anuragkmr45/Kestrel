"""Same-origin interactive extension to the Kestrel API, with separate scoped receipts."""

import asyncio
import os
import unicodedata
from datetime import UTC, datetime, timedelta
from threading import BoundedSemaphore
from uuid import UUID

import psycopg
import uvicorn
from fastapi import Request
from fastapi.responses import JSONResponse, Response

from apps.health import HTTP
from apps.interactive import feedback
from apps.interactive.catalogue import browse, domains, snapshot
from apps.interactive.catalogue import source as access_source
from apps.interactive.install import profile
from apps.interactive.planning import charts
from apps.interactive.service import OperatorIssuer, detail
from apps.interactive.wire import clean
from apps.runtime import connected
from apps.session import operator
from src.kestrel.control import access
from src.kestrel.control.service import Control
from src.kestrel.deployment import require_runtime
from src.kestrel.http.auth import Identity
from src.kestrel.http.body import body
from src.kestrel.http.contract import encode
from src.kestrel.http.routes import PRIVATE, Problem, _token, create_api
from src.kestrel.store import scoped, service_pool
from warehouse.sales import Warehouse

ACTIONS = {
    "status": "listThreads",
    "browse": "listThreads",
    "revise": "reviseDashboard",
    "history": "listTurns",
    "ask": "createTurn",
    "cancel": "cancelTurn",
    "pin": "reviseDashboard",
    "cards": "getDashboard",
    "feedback": "submitFeedback",
}


def check(ok, code="invalid_input", status=422):
    if not ok:
        raise Problem(status, code)


def uid(value):
    check(type(value) is str and len(value) == 36)
    result = UUID(value)
    check(result.version == 4 and str(result) == value)
    return result


def text(value, cap):
    check(
        type(value) is str
        and 0 < len(value) <= cap
        and value == value.strip()
        and not any(unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Co", "Zp", "Zl") for ch in value)
    )
    return value


def visible(result, source):
    if not result:
        return result
    hidden = {"state"}
    if not source.inspect:
        hidden.update(("sql", "parameters"))
    view = {k: v for k, v in result.items() if k not in hidden}
    if result.get("kind") == "query" and result.get("rows"):
        width = len(result["types"]) - result["dimensions"]
        if width > 1 and result["dimensions"]:
            view["series"] = [charts(result, i) for i in range(width)]
    return view


def current(c, mode, source):
    return c.execute(
        """SELECT a.runtime_id,a.expires_at,a.catalogue_id FROM kestrel.live_sessions a
        LEFT JOIN kestrel.live_service s USING(tenant_id,owner_id,runtime_id)
        WHERE a.mode=%s AND a.available AND a.seen_at>clock_timestamp()-interval '12 seconds'
          AND a.expires_at>clock_timestamp()+interval '25 seconds'
          AND a.catalogue_id=%s AND (s.runtime_id IS NULL OR
          (s.state='connected' AND s.started_at<=clock_timestamp() AND a.expires_at<=s.ends_at))""",
        (mode, source.release),
    ).fetchone()


def at_version(c, thread):
    access.thread(c, thread)
    row = c.execute(
        """SELECT position FROM kestrel.live_requests WHERE thread_id=%s
                     ORDER BY position DESC LIMIT 1""",
        (thread,),
    ).fetchone()
    return row[0] if row else 0


def ask(c, actor, source, data, mode):
    check(
        {"thread", "command", "version", "question"}
        <= set(data)
        <= {"thread", "command", "version", "question", "focus", "parent"}
    )
    focus = data.get("focus") or None
    check(focus is None or type(focus) is int and 0 < focus < 2**32)
    parent = uid(data["parent"]) if data.get("parent") else None
    check(not parent or data["version"] == 0)
    if parent:
        check(
            c.execute(
                """SELECT 1 FROM kestrel.live_requests
            WHERE command_id=%s AND phase='answered' AND kestrel.live_source_open(command_id) AND result ? 'state' AND expires_at>clock_timestamp()
            AND policy_revision=%s AND scope_version=%s AND catalogue_id=%s""",
                (parent, actor.policy_revision, source.scope_version, source.release),
            ).fetchone(),
            "result_unavailable",
            404,
        )
    thread, command = uid(data["thread"]), uid(data["command"])
    question = clean(text(data["question"], 500))
    version = data["version"]
    check(type(version) is int and 0 <= version < 10000)
    c.execute("SELECT pg_advisory_xact_lock(196023,56)")
    row = c.execute(
        """SELECT position,thread_id,question,scope_version,policy_revision,focus,parent_id,
        expires_at>clock_timestamp() AND catalogue_id=%s
        FROM kestrel.live_requests WHERE command_id=%s""",
        (source.release, command),
    ).fetchone()
    if row:
        check(
            row
            == (
                version + 1,
                thread,
                question,
                source.scope_version,
                UUID(str(actor.policy_revision)),
                focus,
                parent,
                True,
            ),
            "key_conflict",
            409,
        )
        return {"position": version + 1}
    check(at_version(c, thread) == version, "stale_history", 409)
    check(not frozen(c, thread), "unresolved_conversation", 409)
    active = current(c, mode, source)
    check(active, "model_offline", 503)
    runtime, end, release = active
    check(
        not c.execute(
            """SELECT 1 FROM kestrel.live_requests WHERE finished_at IS NULL
          OR (runtime_id=%s AND phase='unknown') LIMIT 1""",
            (runtime,),
        ).fetchone(),
        "busy",
        429,
    )
    now = datetime.now(UTC)
    deadline = min(actor.expires_at, source.expires_at, end, now + timedelta(seconds=55))
    check(deadline - now > timedelta(seconds=25), "session_ending", 401)
    c.execute(
        """INSERT INTO kestrel.live_requests
        (tenant_id,owner_id,thread_id,position,command_id,runtime_id,mode,question,auth_until,
         deadline,policy_revision,scope_version,catalogue_id,expires_at,focus,parent_id)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (
            actor.tenant_id,
            actor.principal_id,
            thread,
            version + 1,
            command,
            runtime,
            mode,
            question,
            actor.expires_at,
            deadline,
            actor.policy_revision,
            source.scope_version,
            release,
            min(source.expires_at, now + timedelta(days=7)),
            focus,
            parent,
        ),
    )
    return {"position": version + 1}


def frozen(c, thread):
    return (
        c.execute(
            "SELECT 1 FROM kestrel.live_requests WHERE thread_id=%s AND phase='unknown' LIMIT 1",
            (thread,),
        ).fetchone()
        is not None
    )


def history(c, actor, source, data):
    check(set(data) == {"thread", "before"})
    thread = uid(data["thread"])
    version = at_version(c, thread)
    before = data["before"]
    check(type(before) is int and 0 <= before <= 10001)
    # Select narrow rows first. Each payload and full response has its own byte cap.
    with c.cursor(name="private_history") as cursor:
        cursor.itersize = 2
        cursor.execute(
            """SELECT position,command_id,question,
              CASE WHEN model_rejected THEN 'rejected' ELSE phase END,cancel_requested,
              result,message,input_tokens,output_tokens,model_ms,mode,hold_code,
              expires_at>clock_timestamp() AND policy_revision=%s AND scope_version=%s
              AND catalogue_id=%s,
              (SELECT jsonb_build_object('categories', f.categories,
                         'revision',coalesce(rev.revision,0),'explanation',rev.explanation)
               FROM kestrel.live_feedback f LEFT JOIN LATERAL (
                 SELECT revision,explanation FROM kestrel.live_correction z
                  WHERE z.feedback_id=f.feedback_id ORDER BY revision DESC LIMIT 1
               ) rev ON true WHERE f.command_id=r.command_id)
              FROM kestrel.live_requests r WHERE thread_id=%s AND position<%s
              ORDER BY position DESC LIMIT 13""",
            (actor.policy_revision, source.scope_version, source.release, thread, before or 10001),
        )
        rows = []
        used = 0
        more = False
        for (
            position,
            command,
            question,
            phase,
            cancelled,
            result,
            message,
            inp,
            out,
            elapsed,
            mode,
            hold_code,
            valid,
            report,
        ) in cursor:
            if not valid:
                item = {"position": position, "phase": "withdrawn"}
            else:
                item = {
                    "position": position,
                    "command": str(command),
                    "question": question,
                    "phase": phase,
                    "cancelling": cancelled,
                    "result": visible(result, source),
                    "message": message,
                    "input": inp,
                    "output": out,
                    "latency": elapsed,
                    "mode": mode,
                }
                if hold_code is not None:
                    item["hold_code"] = hold_code
                if report:
                    item["feedback"] = feedback.projection(report)
            size = len(encode(item, 45000))
            if len(rows) >= 12 or used + size > 60000:
                more = True
                break
            used += size
            rows.append(item)
    return {
        "version": version,
        "items": rows[::-1],
        "before": rows[-1]["position"] if more else 0,
        "locked": frozen(c, thread),
    }


def pin(c, actor, source, data):
    check(
        set(data) - {"measure"}
        in ({"board", "card", "command", "chart"}, {"board", "card", "command", "chart", "revision"})
    )
    board = text(data["board"], 64)
    command, card = uid(data["command"]), uid(data["card"])
    chart = data["chart"]
    measure = data.get("measure", 0)
    check(type(chart) is str and type(measure) is int and 0 <= measure <= 8)
    c.execute("SELECT pg_advisory_xact_lock(196023,57)")
    answer = c.execute(
        """SELECT result FROM kestrel.live_requests WHERE command_id=%s
        AND phase='answered' AND kestrel.live_source_open(command_id)
        AND expires_at>clock_timestamp() AND policy_revision=%s
        AND scope_version=%s AND catalogue_id=%s""",
        (command, actor.policy_revision, source.scope_version, source.release),
    ).fetchone()
    check(answer and answer[0].get("rows") and answer[0].get("plan"), "result_unavailable", 404)
    check(chart in charts(answer[0], measure))
    if "revision" in data:
        revision = data["revision"]
        check(type(revision) is int and 0 < revision < 1000000)
        current = c.execute(
            """SELECT a.board,a.command_id,a.chart,a.revision,a.measure
            FROM kestrel.live_cards a JOIN kestrel.live_requests r USING(tenant_id,owner_id,command_id)
            WHERE a.card_id=%s AND kestrel.live_source_open(a.command_id)
              AND r.expires_at>clock_timestamp() AND r.policy_revision=%s
              AND r.scope_version=%s AND r.catalogue_id=%s FOR UPDATE OF a""",
            (card, actor.policy_revision, source.scope_version, source.release),
        ).fetchone()
        if current == (board, command, chart, revision + 1, measure):
            return {"saved": True}
        check(current and current[3] == revision, "stale_dashboard", 409)
        check(
            not c.execute(
                """SELECT 1 FROM kestrel.live_cards
                WHERE command_id=%s AND board=%s AND card_id<>%s""",
                (command, board, card),
            ).fetchone(),
            "already_pinned",
            409,
        )
        c.execute(
            """UPDATE kestrel.live_cards SET chart=%s,board=%s,command_id=%s,measure=%s,
                   revision=revision+1 WHERE card_id=%s AND revision=%s""",
            (chart, board, command, measure, card, revision),
        )
        return {"saved": True}
    existing = c.execute(
        """SELECT card_id,board,command_id,chart,measure FROM kestrel.live_cards
                        WHERE card_id=%s OR (command_id=%s AND board=%s) LIMIT 2""",
        (card, command, board),
    ).fetchall()
    if existing:
        check(existing == [(card, board, command, chart, measure)], "already_pinned", 409)
    else:
        check(
            not c.execute("SELECT 1 FROM kestrel.live_cards OFFSET 19 LIMIT 1").fetchone(),
            "board_full",
            409,
        )
        c.execute(
            """INSERT INTO kestrel.live_cards(tenant_id,owner_id,card_id,command_id,board,chart,measure)
                    VALUES(%s,%s,%s,%s,%s,%s,%s)""",
            (actor.tenant_id, actor.principal_id, card, command, board, chart, measure),
        )
    return {"saved": True}


def cards(c, actor, source, data):
    check(set(data) == {"offset"} and type(data["offset"]) is int and 0 <= data["offset"] <= 20)
    rows = c.execute(
        """SELECT a.board,a.chart,a.measure,r.question,r.result,r.message,r.command_id,a.card_id,a.revision,r.mode,
               NOT kestrel.live_source_open(r.command_id)
        FROM kestrel.live_cards a JOIN kestrel.live_requests r USING(tenant_id,owner_id,command_id)
        WHERE r.phase='answered' AND r.expires_at>clock_timestamp() AND r.policy_revision=%s
          AND r.scope_version=%s AND r.catalogue_id=%s
        ORDER BY a.created_at DESC,a.card_id DESC LIMIT 4 OFFSET %s""",
        (actor.policy_revision, source.scope_version, source.release, data["offset"]),
    ).fetchall()
    items = []
    size = 0
    for name, chart, measure, q, result, message, command, card, revision, mode, locked in rows:
        check(chart in charts(result, measure), "result_unavailable", 404)
        item = {
            "measure": measure,
            "board": name,
            "chart": chart,
            "question": q,
            "result": visible(result, source),
            "card": str(card),
            "revision": revision,
            "locked": locked,
            "mode": mode,
            "message": message,
            "command": str(command),
        }
        size += len(encode(item, 45000))
        if size > 60000 or len(items) >= 3:
            break
        items.append(item)
    return {"items": items, "more": len(rows) > len(items)}


class Workspace:
    def __init__(self, control, warehouse):
        self.control = control
        self.source = Warehouse(warehouse)
        self.mode = profile()

    def handle(self, actor, action, data):
        check(
            actor.role == "business_analyst" and actor.allows("analyze"),
            "denied",
            403,
        )
        source = access_source(self.source, actor)
        if action == "ask" and data.get("focus"):
            focus = data["focus"]
            check(type(focus) is int and 0 < focus < 2**32)
            with self.source.session(actor) as db:
                snapshot(db, source)
                check(
                    db.execute(
                        "SELECT 1 FROM insight.document WHERE relation=%s AND category='table'", (focus,)
                    ).fetchone(),
                    "denied",
                    403,
                )
        with scoped(self.control, actor, ACTIONS[action]) as c:
            if action == "status":
                check(not data)
                active = current(c, self.mode, source)
                with self.source.session(actor) as db:
                    snapshot(db, source)
                    available = domains(db)
                extra = detail(c, source, bool(active))
                ready = bool(active) and extra.get("service_state", "connected") == "connected"
                return {
                    **extra,
                    "mode": self.mode,
                    "ready": ready,
                    "database": "Synthetic warehouse",
                    "domains": available,
                    "revision": source.release.hex,
                    "can_inspect": source.inspect,
                    "edit_dashboard": actor.allows("edit_dashboard"),
                    "expires": int(actor.expires_at.timestamp()),
                    "model_until": (extra.get("service_until") or int(active[1].timestamp())) - 25
                    if ready
                    else None,
                    "model": "Qwen3.5-4B BF16" if active and self.mode == "live" else None,
                }
            if action == "ask":
                return ask(c, actor, source, data, self.mode)
            if action == "cancel":
                check(set(data) == {"command"})
                key = uid(data["command"])
                cancelled = c.execute(
                    """UPDATE kestrel.live_requests SET cancel_requested=true
                    WHERE command_id=%s AND finished_at IS NULL RETURNING position""",
                    (key,),
                ).fetchone()
                return {"requested": bool(cancelled)}
            if action == "browse":
                check(set(data) == {"query", "domain", "after", "table", "category"})
                with self.source.session(actor) as db:
                    snapshot(db, source)
                    value = browse(db, **data)
            elif action == "history":
                value = history(c, actor, source, data)
            elif action == "feedback":
                check(set(data) == {"command", "feedback", "categories", "comment"})
                value = feedback.submit(
                    c,
                    actor,
                    source,
                    uid(data["command"]),
                    uid(data["feedback"]),
                    data["categories"],
                    data["comment"],
                )
            elif action == "cards":
                value = cards(c, actor, source, data)
            elif action in ("pin", "revise"):
                check(("revision" in data) == (action == "revise"))
                value = pin(c, actor, source, data)
            else:
                raise Problem(404, "not_found")
        if access_source(self.source, actor) != source:
            raise Problem(403, "access_changed")
        with scoped(self.control, actor, ACTIONS[action]):
            return value


def build(identity, control, warehouse):
    workspace = Workspace(control, warehouse)
    service = Control(control)
    handlers = service.handlers()
    api = create_api(identity, {k: handlers[k] for k in ("listThreads", "createThread", "getThread")})
    slots = BoundedSemaphore(8)

    @api.get("/readyz", include_in_schema=False)
    def ready():
        ok = connected(control, warehouse)
        return JSONResponse(
            {"ready": ok, "synthetic": True, "inference": "interactive"},
            headers=PRIVATE,
            status_code=200 if ok else 503,
        )

    @api.post("/v1/interactive/{action}", include_in_schema=False)
    async def interactive(action: str, request: Request):
        if not slots.acquire(blocking=False):
            return JSONResponse({"code": "busy"}, status_code=429, headers=PRIVATE)
        try:
            check(action in ACTIONS and not request.query_params, "not_found", 404)
            actor = await identity(_token(request), ACTIONS[action])
            data = await body(request, required=True)
            check(type(data) is dict)
            raw = await asyncio.to_thread(workspace.handle, actor, action, data)
            return Response(encode(raw), media_type="application/json", headers=PRIVATE)
        except Problem as exc:
            return JSONResponse({"code": exc.code}, status_code=exc.status, headers=PRIVATE)
        except (ValueError, TypeError):
            return JSONResponse({"code": "invalid_input"}, status_code=422, headers=PRIVATE)
        except PermissionError:
            return JSONResponse({"code": "access_changed"}, status_code=403, headers=PRIVATE)
        except (psycopg.Error, RuntimeError):
            return JSONResponse({"code": "store_unavailable"}, status_code=503, headers=PRIVATE)
        finally:
            slots.release()

    return api


async def run():
    require_runtime(11001)
    with service_pool("k_api", size=3) as control, service_pool("k_results") as warehouse:
        identity = Identity(OperatorIssuer(control), control)
        service = build(identity, control, warehouse)
        server = uvicorn.Server(
            uvicorn.Config(
                service,
                uds=HTTP,
                access_log=False,
                server_header=False,
                proxy_headers=False,
                ws="none",
                limit_concurrency=32,
                timeout_graceful_shutdown=10,
                log_level="critical",
            )
        )
        async with operator(identity):
            await server.serve()


if __name__ == "__main__":
    os.umask(0o077)
    asyncio.run(run())
