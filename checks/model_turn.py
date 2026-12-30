"""One MAC-K21-002 application trial on a local, socket-only synthetic PG17.

Only the Mac operator calls this function. No remote text, SQL, database
address or user identity is accepted. Only the period correction uses a model.
The caller retains the cluster and the one-shot claim even on interruption.
"""

from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID, uuid4

import httpx

from checks.identities import INDIA, TENANT
from checks.install import CONTROL, connect
from checks.model_meter import FROZEN
from checks.ordered import OrderedClient, TrialGrant, require
from checks.paired_model import match_delivery
from src.kestrel.adapters.inference.analysis import AnalysisClient
from src.kestrel.adapters.inference.private import Credential
from src.kestrel.control.service import Control
from src.kestrel.domain.plan import SalesPlan
from src.kestrel.http.auth import Identity, SyntheticIssuer
from src.kestrel.http.generated.client import KestrelClient
from src.kestrel.http.routes import create_api
from src.kestrel.observations import Observations
from src.kestrel.store import service_pool
from src.kestrel.telemetry import Tracer
from src.kestrel.worker.leases import Leases
from src.kestrel.worker.model import ModelRoute, Reservation
from src.kestrel.worker.pilot import PilotWorker
from warehouse.sales import Warehouse


@dataclass(frozen=True, repr=False)
class Delivery:
    reserved: Reservation
    attempts: list[tuple]
    spans: list[str]

    def matches(self, run: UUID, span: bytes) -> bool:
        return match_delivery(
            self.reserved, attempts=self.attempts, worker=self.spans, peer_run=run, execution=span
        )


def _attempts(admin, turn):
    return admin.execute(
        """SELECT attempt_id,runtime_id,correlation_id,transport,call_kind,status
           FROM kestrel.inference_attempts WHERE turn_id=%s ORDER BY transport LIMIT 3""",
        (turn,),
    ).fetchall()


def _readback(result, page, operations, report, *, version, year, amount):
    """Check the actual result and the server's own admission, without exporting any spans."""
    expected = SalesPlan(year=year, excluded=("F",)).analysis()
    require(
        result["status"] == "succeeded"
        and result["committed_version"] == version
        and result["answer"] == f"India net revenue in {year} excluding F was INR {amount}."
        and result["analysis"] == page["analysis"] == expected
        and result["result_id"] == page["result_id"]
        and page["rows"] == [[amount]]
        and "next_cursor" not in page
        and operations == [("query", "succeeded", UUID(result["result_id"]))]
    )
    required = (
        "authorize",
        "accepted",
        "queue",
        "graph.resolve",
        "graph.retrieve",
        "graph.plan",
        "checkpoint.validate",
        "graph.preflight",
        "warehouse.execute",
        "graph.verify",
        "graph.compose",
        "graph.complete",
    )
    require(
        report["dropped"] == report["evicted"] == 0
        and report["http"] == {"createTurn.2xx": 1}
        and report["outcomes"] == {"ok": report["selected"]}
        and all(report["timings"].get(stage, {}).get("samples") == 1 for stage in required)
    )


async def run(
    grant: TrialGrant,
    identity: Callable[[], Credential],
) -> Delivery:
    """A match still requires a separate protected Windows span after the response."""
    require(type(grant) is TrialGrant)
    runtime = grant.check()
    with (
        connect(CONTROL) as admin,
        service_pool("k_api") as api_pool,
        service_pool("k_worker") as workers,
        service_pool("k_executor", size=1) as readers,
    ):
        # The operator already consumed the one-use grant. Also refuse any
        # previous transport on the same resident, before even the challenge.
        require(
            not admin.execute(
                "SELECT 1 FROM kestrel.inference_attempts WHERE runtime_id=%s LIMIT 1",
                (runtime.run_id,),
            ).fetchone()
        )
        warehouse = Warehouse(readers)
        events = Observations()
        jobs = Leases(workers, ((TENANT, INDIA),), tracer=events)
        worker = PilotWorker(jobs, warehouse)
        issuer = SyntheticIssuer(environment="development")
        token = issuer.issue("synthetic-india")
        service = Control(api_pool, warehouse=warehouse)
        app = create_api(Identity(issuer, api_pool), service.handlers(), tracer=events)
        async with KestrelClient(
            "http://localhost", lambda: token, transport=httpx.ASGITransport(app=app)
        ) as api:
            topic = await api.createThread(idempotency_key=str(uuid4()), body={"title": "Retail"})

            async def submit(text, version):
                ticket = await api.createTurn(
                    thread_id=topic["thread_id"],
                    idempotency_key=str(uuid4()),
                    body={
                        "branch_id": topic["root_branch_id"],
                        "expected_version": version,
                        "text": text,
                    },
                )
                turn = UUID(ticket["turn_id"])
                (correlation,) = admin.execute(
                    "SELECT correlation_id FROM kestrel.turns WHERE turn_id=%s", (turn,)
                ).fetchone()
                return turn, correlation

            async def verify(turn, correlation, version, year, amount):
                result = await api.getTurn(turn_id=str(turn))
                require(result["turn_id"] == str(turn) and "result_id" in result)
                page = await api.getResult(result_id=result["result_id"])
                operations = admin.execute(
                    """SELECT o.kind, o.status, r.result_id FROM kestrel.operations o
                       LEFT JOIN kestrel.results r USING (tenant_id, operation_id)
                       WHERE o.tenant_id=%s AND o.turn_id=%s LIMIT 2""",
                    (TENANT, turn),
                ).fetchall()
                _readback(
                    result,
                    page,
                    operations,
                    events.report(correlation),
                    version=version,
                    year=year,
                    amount=amount,
                )

            first, seed = await submit("Show India net revenue in 2025 excluding product F.", 0)
            require(await worker.once() == "succeeded")
            await verify(first, seed, 1, 2025, "350.00")
            require(not _attempts(admin, first))
            grant.check()
            turn, correlation = await submit("Keep these filters for 2024.", 1)
            require(seed != correlation)
            spans: list[str] = []
            reserved: list[Reservation] = []
            channel = OrderedClient(
                grant.endpoint, identity, correlation, tracer=Tracer(spans.append), grant=grant
            )

            def reserve(challenge):
                grant.check()
                if reserved or challenge != Reservation(
                    challenge.challenge, correlation, runtime.run_id, 2, runtime.model_revision
                ):
                    return False
                rows = _attempts(admin, turn)
                if (
                    len(rows) != 2
                    or rows[0][1:] != (runtime.run_id, correlation, 1, "health", "probe")
                    or rows[1]
                    != (challenge.challenge, runtime.run_id, correlation, 2, "analysis", "issued")
                ):
                    return False
                reserved.append(challenge)
                return True

            await channel.challenge()
            require(not spans and not _attempts(admin, turn))
            worker.model = ModelRoute(lambda: AnalysisClient(channel, grant.check, FROZEN), reserve)
            require(await worker.once() == "succeeded")
            require(channel.answered and len(reserved) == 1 and len(spans) == 2)
            await verify(turn, correlation, 2, 2024, "180.00")
            rows = _attempts(admin, turn)
            require(
                len(rows) == 2 and rows[-1][0] == reserved[0].challenge and rows[-1][-1] == "answered"
            )
            grant.check()
            return Delivery(reserved[0], rows, spans)
