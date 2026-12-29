"""Resolve opaque control references, revalidate the source, and recheck control rights."""

import asyncio
from uuid import UUID

from warehouse.sales import Warehouse

from ..http.routes import Call, Problem
from ..store import scoped
from . import access
from .pages import Cursors


class Results:
    def __init__(self, pool, warehouse: Warehouse, cursors: Cursors):
        self.pool, self.warehouse, self.cursors = pool, warehouse, cursors

    def metadata(self, call: Call, key: UUID):
        with scoped(self.pool, call.principal, call.operation) as c:
            meta, snapshot, valid = access.found(
                c.execute(
                    """SELECT r.manifest,r.snapshot_ref,
                r.expires_at>clock_timestamp() FROM results r
                JOIN operations o USING(tenant_id,thread_id,operation_id)
                JOIN turns t USING(tenant_id,thread_id,turn_id)
                JOIN threads h USING(tenant_id,thread_id)
                WHERE r.tenant_id=%s AND r.result_id=%s AND o.status='succeeded'
                  AND h.archived_at IS NULL AND r.revoked_at IS NULL AND r.scope_ref=%s
                  AND t.admitted_policy=%s AND t.admitted_scope=r.scope_ref
                  AND (r.manifest#>>'{analysis,population}' IS DISTINCT FROM 'fixed'
                    OR EXISTS (SELECT 1 FROM results parent WHERE parent.tenant_id=r.tenant_id
                        AND parent.result_id=(r.manifest#>>'{analysis,cohort,result_id}')::uuid
                        AND parent.thread_id=r.thread_id AND parent.scope_ref=r.scope_ref
                        AND parent.revoked_at IS NULL AND parent.expires_at>clock_timestamp()))""",
                    (
                        call.principal.tenant_id,
                        key,
                        call.principal.scope_ref,
                        call.principal.policy_revision,
                    ),
                ).fetchone()
            )
            if not valid:
                raise Problem(410, "result_expired")
            return meta, snapshot

    async def get(self, call: Call):
        return await asyncio.to_thread(self.page, call)

    def page(self, call: Call):
        key = UUID(call.args["result_id"])
        meta, snapshot = self.metadata(call, key)
        after = 0
        if "cursor" in call.args:
            version, after = self.cursors.unpack(call)
            if version != snapshot or type(after) is not int:
                raise Problem(400, "invalid_cursor")
        try:
            page = self.warehouse.page(
                call.principal,
                key,
                meta,
                after,
                call.args.get("limit", 25),
                lambda n: self.cursors.pack(call, [snapshot, n]),
            )
        except PermissionError:
            raise Problem(404, "not_found") from None
        except ValueError as exc:
            if str(exc) == "invalid_cursor":
                raise Problem(400, "invalid_cursor") from None
            raise Problem(422, "row_too_wide") from None
        if self.metadata(call, key) != (meta, snapshot):
            raise Problem(404, "not_found")
        return page

    def hidden(self, call: Call, turn_ids: list[str]) -> set[str]:
        if not turn_ids:
            return set()
        with scoped(self.pool, call.principal, call.operation) as c:
            records = c.execute(
                """SELECT t.turn_id,s.result_id,s.cohort_result_id,t.referenced_result_id,
                    (t.checkpoint->>'verified_result_id')::uuid
                FROM turns t LEFT JOIN analysis_states s USING(tenant_id,thread_id,turn_id)
                WHERE t.turn_id=ANY(%s::uuid[]) LIMIT 100""",
                (turn_ids,),
            ).fetchall()
        keys = {x for row in records for x in row[1:] if x}
        if not keys:
            return set()
        permitted = self.warehouse.visible(call.principal, keys)
        with scoped(self.pool, call.principal, call.operation) as c:
            active = {
                row[0]
                for row in c.execute(
                    """SELECT result_id FROM results WHERE
                result_id=ANY(%s::uuid[]) AND scope_ref=%s AND revoked_at IS NULL
                AND expires_at>clock_timestamp()""",
                    (list(permitted), call.principal.scope_ref),
                )
            }
        return {str(row[0]) for row in records if any(x and x not in active for x in row[1:])}

    def check(self, call: Call, turn_id: str):
        if self.hidden(call, [turn_id]):
            raise Problem(404, "not_found")

    def before(self, call: Call):
        body = call.args.get("body", {})
        source = body.get("from_turn_id")
        if source:
            self.check(call, source)
        if "turn_id" in call.args and call.operation not in ("getTurn", "cancelTurn"):
            self.check(call, call.args["turn_id"])
        if result := body.get("referenced_result_id"):
            key = UUID(result)
            self.metadata(call, key)
            if key not in self.warehouse.visible(call.principal, {key}):
                raise Problem(404, "not_found")

    def after(self, call: Call, doc):
        if call.operation in ("getTurn", "createTurn"):
            self.check(call, doc["turn_id"])
        elif call.operation == "listTurns":
            hidden = self.hidden(call, [row["turn_id"] for row in doc["items"]])
            doc["items"] = [row for row in doc["items"] if row["turn_id"] not in hidden]
        return doc
