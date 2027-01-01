"""K36. Keep nineteen other accepted owners behind the K24 original.

Only the designated operator can start the original sender. This module has
no endpoint or credential input and never creates a second model worker.
"""

import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from time import monotonic_ns
from uuid import UUID, uuid4

import httpx

from checks.drill import Drill
from checks.identities import INDIA, TENANT, add_subject
from checks.install import CONTROL, WAREHOUSE, connect
from checks.model_turn import _attempts, _readback
from checks.ordered import require
from checks.paired_application import Admission
from checks.paired_command import Prebind
from src.kestrel.control.service import Control
from src.kestrel.domain.plan import SalesPlan
from src.kestrel.http.auth import Identity, SyntheticIssuer
from src.kestrel.http.generated.client import KestrelClient
from src.kestrel.http.routes import create_api
from src.kestrel.worker.leases import Leases
from src.kestrel.worker.pilot import PilotWorker

OTHERS = tuple(
    (UUID(f"40000000-0000-4000-8000-{i:012d}"), f"synthetic-load-{i:02d}") for i in range(1, 20)
)
OWNERS = ((TENANT, INDIA),) + tuple((TENANT, owner) for owner, _ in OTHERS)
INITIAL = "Show India net revenue in 2025 excluding product F."
FOLLOW = "Keep these filters for 2024."


def install_owners():
    """Use the same analysis-only profiles as the staged Chrome fixture."""
    with (
        connect(CONTROL) as control,
        connect(WAREHOUSE) as warehouse,
        control.transaction(),
        warehouse.transaction(),
    ):
        control.execute("SET LOCAL ROLE k_control_owner")
        warehouse.execute("SET LOCAL ROLE k_warehouse_owner")
        require(not control.execute("SELECT FROM kestrel.turns LIMIT 1").fetchall())
        require(not warehouse.execute("SELECT FROM kestrel_jobs.receipts LIMIT 1").fetchall())
        for owner, name in OTHERS:
            add_subject(control, name, principal=owner, rights=(True, True, False, False))
            warehouse.execute(
                """INSERT INTO sales_source.grants
             (tenant_id,principal_id,scope_ref,country) VALUES (%s,%s,'india:v1','India')""",
                (TENANT, owner),
            )


@dataclass(slots=True, repr=False)
class Position:
    api: KestrelClient
    owner: UUID
    thread: UUID
    branch: UUID
    initial: Admission | None = None
    result: UUID | None = None
    pending: Admission | None = None

    async def submit(self, version):
        require(self.pending is None and version == int(self.initial is not None))
        ticket = await self.api.createTurn(
            thread_id=str(self.thread),
            idempotency_key=str(uuid4()),
            body={
                "text": FOLLOW if version else INITIAL,
                "branch_id": str(self.branch),
                "expected_version": version,
            },
        )
        return UUID(ticket["turn_id"])

    def associate(self, admin, turn, version):
        (key,) = admin.execute(
            """SELECT t.correlation_id FROM kestrel.turns t
             JOIN kestrel.threads h USING(tenant_id,thread_id)
             JOIN kestrel.branches b USING(tenant_id,thread_id,branch_id)
             WHERE (t.tenant_id,h.owner_id,t.turn_id,t.thread_id,t.branch_id)=(%s,%s,%s,%s,%s)
               AND t.status='queued' AND t.attempt=0 AND t.expected_version=b.version
               AND b.version=%s AND t.cancel_requested_at IS NULL""",
            (TENANT, self.owner, turn, self.thread, self.branch, version),
        ).fetchone()
        require(len({turn, self.thread, self.branch, key}) == 4)
        if version == 0:
            self.initial = Admission(turn, key, self.branch)
        else:
            self.pending = Admission(turn, key, self.branch)

    async def verify(self, app, *, first):
        original = await self.api.getTurn(turn_id=str(self.initial.turn))
        page = await self.api.getResult(result_id=original["result_id"])
        require(
            page["rows"] == [["350.00"]]
            and page["analysis"] == SalesPlan(year=2025, excluded=("F",)).analysis()
        )
        if first:
            operations = app.owner.execute(
                """SELECT o.kind,o.status,r.result_id FROM kestrel.operations o
             JOIN kestrel.results r USING(tenant_id,operation_id)
             WHERE (o.tenant_id,o.turn_id)=(%s,%s) LIMIT 2""",
                (TENANT, self.initial.turn),
            ).fetchall()
            _readback(
                original,
                page,
                operations,
                app.events.report(self.initial.correlation),
                version=1,
                year=2025,
                amount="350.00",
            )
            require(not _attempts(app.owner, self.initial.turn))
            self.result = UUID(page["result_id"])
        else:
            require(str(self.result) == page["result_id"] == original["result_id"])


@asynccontextmanager
async def prepared(app):
    """Complete setup before the one live operator exchange, on the existing pools."""
    issuer = SyntheticIssuer(environment="development")
    svc = Control(app.pool, warehouse=app.worker.warehouse)
    local = create_api(Identity(issuer, app.pool), svc.handlers(), tracer=app.events)
    async with AsyncExitStack() as stack:
        clients = [app.api]
        for _, name in OTHERS:
            session = issuer.issue(name)
            clients.append(
                await stack.enter_async_context(
                    KestrelClient(
                        "http://localhost",
                        lambda value=session: value,
                        transport=httpx.ASGITransport(app=local),
                    )
                )
            )
        positions = []
        worker = PilotWorker(
            Leases(app.worker.jobs.pool, OWNERS, tracer=app.events), app.worker.warehouse
        )
        for (_, owner), client in zip(OWNERS, clients, strict=True):
            thread = await client.createThread(body={"title": "Retail"}, idempotency_key=str(uuid4()))
            p = Position(client, owner, UUID(thread["thread_id"]), UUID(thread["root_branch_id"]))
            p.associate(app.owner, await p.submit(0), 0)
            require(await worker.once() == "succeeded")
            await p.verify(app, first=True)
            positions.append(p)
        require(len({p.result for p in positions}) == 20 and app.worker.model is None)
        yield Queue(app, tuple(positions))


class Queue:
    def __init__(self, app, positions):
        self.app = app
        self.positions = positions
        self.phase = "prepared"
        self.elapsed = {}

    async def admit(self, grant):
        require(self.phase == "prepared")
        self.phase = "held"
        grant.check()
        self.start = monotonic_ns()
        tickets = await asyncio.gather(*(p.submit(1) for p in self.positions))
        self.elapsed["offer_ms"] = (monotonic_ns() - self.start) // 1_000_000
        for p, turn in zip(self.positions, tickets, strict=True):
            p.associate(self.app.owner, turn, 1)
        require(len(set(tickets)) == len({p.pending.correlation for p in self.positions}) == 20)
        require(
            self.app.owner.execute("""SELECT count(*),
            count(DISTINCT h.owner_id), (SELECT count(*) FROM kestrel.inference_attempts)
            FROM kestrel.turns t JOIN kestrel.threads h USING(tenant_id,thread_id)
            WHERE t.expected_version=1 AND t.attempt=0 AND t.status='queued'
            AND t.cancel_requested_at IS NULL""").fetchone()
            == (20, 20, 0)
        )
        lead = self.positions[0]
        require(lead.owner == INDIA and grant.check())
        pending = lead.pending
        self.drill = Drill(self.app, lead.initial, lead.result, pending, Prebind(pending.turn, grant))
        self.phase = "queued"
        return self.drill

    async def withdraw(self, bound, *, fenced):
        """No effect or second dispatch is allowed for the remaining nineteen owners."""
        require(fenced is True and self.phase == "queued")
        self.phase = "held"
        self.drill.outstanding(bound)
        require(
            self.app.owner.execute("""SELECT count(*) FROM kestrel.turns
           WHERE status='queued' AND expected_version=1 AND attempt=0 AND cancel_requested_at IS NULL""").fetchone()
            == (19,)
        )
        self.elapsed["fence_ms"] = (monotonic_ns() - self.start) // 1_000_000
        await asyncio.gather(
            *(
                p.api.cancelTurn(turn_id=str(p.pending.turn), idempotency_key=str(uuid4()))
                for p in self.positions[1:]
            )
        )
        self.elapsed["cancel_ms"] = (monotonic_ns() - self.start) // 1_000_000
        self.drill.outstanding(bound)
        self.phase = "withdrawn"

    async def reconcile(self, status):
        require(self.phase == "withdrawn" and status in ("failed", "expired"))
        self.phase = "held"
        admin = self.app.owner
        for n, p in enumerate(self.positions):
            actual = await p.api.getTurn(turn_id=str(p.pending.turn))
            target = "cancelled" if n else status
            require(actual["status"] == target and "answer" not in actual and "result_id" not in actual)
            await p.verify(self.app, first=False)
            row = admin.execute(
                """SELECT t.status,b.version,s.result_id,
              (SELECT count(*) FROM kestrel.operations o
               WHERE (o.tenant_id,o.turn_id)=(t.tenant_id,t.turn_id)),
              (SELECT count(*) FROM kestrel.turn_events ev
               WHERE (ev.tenant_id,ev.turn_id)=(t.tenant_id,t.turn_id)
               AND ev.status IN ('succeeded','failed','expired','denied','cancelled')),
              (SELECT count(*) FROM kestrel.inference_attempts a
               WHERE (a.tenant_id,a.turn_id)=(t.tenant_id,t.turn_id))
              FROM kestrel.turns t JOIN kestrel.threads h USING(tenant_id,thread_id)
              JOIN kestrel.branches b USING(tenant_id,thread_id,branch_id)
              JOIN kestrel.analysis_states s ON (s.tenant_id,s.state_id)=(b.tenant_id,b.head_state_id)
              WHERE t.tenant_id=%s AND t.turn_id=%s AND h.owner_id=%s AND s.turn_id=%s
                AND t.correlation_id=%s AND t.expected_version=1""",
                (TENANT, p.pending.turn, p.owner, p.initial.turn, p.pending.correlation),
            ).fetchone()
            require(row == (target, 1, p.result, 0, 1, 0 if n else 2))
        require(admin.execute("SELECT count(*) FROM kestrel.inference_attempts").fetchone() == (2,))
        self.elapsed["readback_ms"] = (monotonic_ns() - self.start) // 1_000_000
        self.phase = "reconciled"
        return dict(self.elapsed)
