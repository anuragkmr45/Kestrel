"""K07 owner-scoped control service. No network calls inside these transactions."""

import asyncio
from uuid import UUID

import psycopg
from psycopg_pool import ConnectionPool

from ..http.contract import MAX_PAGE, OPERATIONS, encode, validate
from ..http.routes import Call, DashboardPresentation, Problem
from ..store import scoped
from . import access, commands, history, questions
from .pages import Cursors, instant
from .results import Results
from .stream import Streams

RELEASE = UUID("40000000-0000-4000-8000-000000000001")


def branch_doc(row):
    created, key, thread_id, version, source, active = row
    doc = dict(
        thread_id=str(thread_id), branch_id=str(key), version=version, created_at=instant(created)
    )
    if source:
        doc["from_turn_id"] = str(source)
    if active:
        doc["active_turn_id"] = str(active)
    return doc


class Control:
    def __init__(
        self,
        pool: ConnectionPool,
        release_id: UUID = RELEASE,
        cursors: Cursors | None = None,
        *,
        warehouse=None,
        dashboards=None,
    ):
        if pool.name != "k_api":
            raise ValueError("API binding required")
        self.pool, self.release_id = pool, release_id
        self.cursors = cursors or Cursors()
        self.results = Results(pool, warehouse, self.cursors) if warehouse is not None else None
        if dashboards is not None and warehouse is None:
            raise ValueError("Private dashboards require result verification")
        self.dashboards = dashboards
        self.streams = Streams(pool, self.results)
        self.actions = {
            "listThreads": self.threads,
            "getThread": lambda c, call: access.thread(c, call.args["thread_id"]),
            "listBranches": self.branches,
            "getTurn": history.snapshot,
            "listTurns": lambda c, call: history.history(c, call, self.cursors),
            "createThread": commands.create_thread,
            "createBranch": commands.create_branch,
            "createTurn": lambda c, call: commands.create_turn(c, call, self.release_id),
            "cancelTurn": commands.cancel,
            "clarifyTurn": questions.reply,
            "submitFeedback": commands.feedback,
        }

    def handlers(self):
        handlers = {operation: self.handle for operation in self.actions} | {
            "getTurnEvents": self.streams.open
        }
        if self.results:
            handlers["getResult"] = self.results.get
        if self.dashboards is not None:
            handlers.update(getDashboard=self.handle, reviseDashboard=self.handle)
        return handlers

    async def handle(self, call: Call):
        return await asyncio.to_thread(self.run, call)

    def run(self, call: Call):
        try:
            if self.results:
                self.results.before(call)
            revision = None
            if self.dashboards is not None and call.operation in ("getDashboard", "reviseDashboard"):
                from .dashboards import checked

                revision = checked(self.pool, self.results.warehouse, self.dashboards, call)
            with scoped(self.pool, call.principal, call.operation) as c:
                if call.operation == "getTurn":
                    questions.expire(c, call.principal, UUID(call.args["turn_id"]))
                if revision is None:
                    doc = self.actions[call.operation](c, call)
                elif call.operation == "getDashboard":
                    doc = revision.public()
                else:
                    doc = commands.create_turn(c, call, self.release_id, revision=revision)
                # An invalid wire representation must roll back the command.
                validate(OPERATIONS[call.operation].response, doc)
                encode(doc, MAX_PAGE)
            if self.results:
                doc = self.results.after(call, doc)
            if call.operation == "getDashboard" and revision is not None:
                return DashboardPresentation(doc, revision.turn, revision.spec.orientation)
            return doc
        except psycopg.errors.UniqueViolation as exc:
            if exc.diag.constraint_name in ("one_open_turn", "one_open_dashboard_edit"):
                raise Problem(
                    409,
                    "branch_busy" if exc.diag.constraint_name == "one_open_turn" else "dashboard_busy",
                ) from None
            raise
        except psycopg.Error as exc:
            if exc.sqlstate == "K0001":
                raise Problem(409, "version_conflict") from None
            if exc.sqlstate in ("55P03", "57014", "40001", "40P01"):
                raise Problem(503, "service_busy", retry_after=2) from None
            raise

    def threads(self, c, call):
        bound = self.cursors.listing(c, call)
        with c.cursor(name="thread_page") as rows:
            rows.itersize = 4
            rows.execute(
                """SELECT h.created_at,h.thread_id,h.title,b.branch_id
                FROM threads h JOIN branches b USING (tenant_id,thread_id)
                WHERE h.tenant_id=%s AND h.owner_id=%s AND h.archived_at IS NULL AND b.is_root
                  AND h.created_at<=%s AND (%s::timestamptz IS NULL OR (h.created_at,h.thread_id)<(%s,%s))
                ORDER BY h.created_at DESC,h.thread_id DESC LIMIT %s""",
                (
                    call.principal.tenant_id,
                    call.principal.principal_id,
                    bound.through,
                    bound.created_at,
                    bound.created_at,
                    bound.key,
                    call.args.get("limit", 25) + 1,
                ),
            )
            return self.cursors.page(call, rows, bound, access.thread_doc)

    def branches(self, c, call):
        key = call.args["thread_id"]
        access.thread(c, key)
        bound = self.cursors.listing(c, call)
        with c.cursor(name="branch_page") as rows:
            rows.itersize = 4
            rows.execute(
                f"""SELECT b.created_at,b.branch_id,b.thread_id,b.version,s.turn_id,a.turn_id
                FROM branches b LEFT JOIN analysis_states s ON s.tenant_id=b.tenant_id
                    AND s.state_id=b.fork_state_id
                LEFT JOIN LATERAL (
                    SELECT t.turn_id FROM turns t WHERE t.branch_id=b.branch_id AND t.tenant_id=b.tenant_id
                    AND t.status IN ('queued','running','needs_input','reconciling') AND {access.VISIBLE}
                    LIMIT 1
                ) a ON true
                WHERE b.tenant_id=%s AND b.thread_id=%s AND b.created_at<=%s
                AND (b.fork_state_id IS NULL OR EXISTS(SELECT FROM turns t
                    WHERE t.tenant_id=b.tenant_id AND t.turn_id=s.turn_id AND {access.VISIBLE}))
                AND (%s::timestamptz IS NULL OR (b.created_at,b.branch_id)>(%s,%s))
                ORDER BY b.created_at,b.branch_id LIMIT %s""",
                (
                    call.principal.tenant_id,
                    key,
                    bound.through,
                    bound.created_at,
                    bound.created_at,
                    bound.key,
                    call.args.get("limit", 25) + 1,
                ),
            )
            return self.cursors.page(call, rows, bound, branch_doc)
