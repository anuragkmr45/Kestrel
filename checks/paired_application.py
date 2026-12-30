"""Mac-only, synthetic application for separately authorized operator trials.

The operator owns a fresh socket-only PG17 cluster. The model worker and
the remote host do not receive its owner connection. No network entry point.
"""

from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from uuid import UUID, uuid4

import httpx
from psycopg import Connection
from psycopg_pool import ConnectionPool

from checks.identities import INDIA, TENANT
from checks.install import CONTROL, connect
from checks.ordered import require
from src.kestrel.control.service import Control
from src.kestrel.http.auth import Identity, SyntheticIssuer
from src.kestrel.http.generated.client import KestrelClient
from src.kestrel.http.routes import create_api
from src.kestrel.observations import Observations
from src.kestrel.store import service_pool
from src.kestrel.worker.leases import Leases
from src.kestrel.worker.pilot import PilotWorker
from warehouse.sales import Warehouse

OWNERS = ((TENANT, INDIA),)


@contextmanager
def sender():
    """API and operator keep their pools. Only worker and executor roles here."""
    with service_pool("k_worker", size=2) as workers, service_pool("k_executor", size=1) as readers:
        events = Observations()
        yield PilotWorker(Leases(workers, OWNERS, tracer=events), Warehouse(readers)), events


@dataclass(frozen=True, slots=True, repr=False)
class Admission:
    turn: UUID
    correlation: UUID
    branch: UUID


@dataclass(frozen=True, slots=True, repr=False)
class Application:
    owner: Connection
    pool: ConnectionPool
    api: KestrelClient
    worker: PilotWorker
    events: Observations

    async def branch(self):
        topic = await self.api.createThread(idempotency_key=str(uuid4()), body={"title": "Retail"})
        return UUID(topic["thread_id"]), UUID(topic["root_branch_id"])

    async def submit(self, topic: tuple[UUID, UUID], version: int, text: str) -> Admission:
        thread, branch = topic
        ticket = await self.api.createTurn(
            thread_id=str(thread),
            idempotency_key=str(uuid4()),
            body={"branch_id": str(branch), "expected_version": version, "text": text},
        )
        turn = UUID(ticket["turn_id"])
        # Never trust a correlation supplied by a sender or a service.
        (correlation,) = self.owner.execute(
            """SELECT t.correlation_id FROM kestrel.turns t
                 JOIN kestrel.threads h USING (tenant_id,thread_id)
                 JOIN kestrel.branches b USING (tenant_id,thread_id,branch_id)
               WHERE (t.tenant_id,h.owner_id,t.turn_id,t.thread_id,t.branch_id)=(%s,%s,%s,%s,%s)
                 AND t.status='queued' AND t.attempt=0 AND t.expected_version=b.version
                 AND b.version=%s AND t.cancel_requested_at IS NULL""",
            (TENANT, INDIA, turn, thread, branch, version),
        ).fetchone()
        require(len({turn, correlation, thread, branch}) == 4)
        return Admission(turn, correlation, branch)


@asynccontextmanager
async def application():
    with connect(CONTROL) as owner, service_pool("k_api") as pool, sender() as (worker, events):
        owner.execute("SET ROLE k_control_owner")
        issuer = SyntheticIssuer(environment="development")
        token = issuer.issue("synthetic-india")
        service = Control(pool, warehouse=worker.warehouse)
        app = create_api(Identity(issuer, pool), service.handlers(), tracer=events)
        async with KestrelClient(
            "http://localhost", lambda: token, transport=httpx.ASGITransport(app=app)
        ) as api:
            yield Application(owner, pool, api, worker, events)
