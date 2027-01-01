"""K25. Two isolated branches on the same synthetic PostgreSQL snapshot.

Run only inside the one-shot operator. Never schedule retries or publish the
private Delivery. No prompt, user text or identifiers in the score report.
"""

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial
from time import monotonic, perf_counter_ns
from uuid import UUID

from checks.evaluation import observe
from checks.identities import INDIA, TENANT
from checks.install import WAREHOUSE, connect
from checks.ordered import TrialGrant, require
from checks.paired_application import Application
from checks.positive import ORACLE, ROOT, application_score, cases, read, same
from checks.positive_delivery import Delivery, Position, attempts
from checks.positive_meter import Preflight
from src.kestrel.catalogue import Catalogue
from src.kestrel.domain.proposal import BYTE_FIXTURE
from src.kestrel.worker.guard import ProposalGuard
from src.kestrel.worker.idle import IdleHistory
from src.kestrel.worker.pilot import PilotWorker


def elapsed(start):
    return (perf_counter_ns() - start) // 1000


def audit(owner, source, ticket, version, turn, page):
    """Check the current grant, committed head and separate warehouse receipt."""
    rows = owner.execute(
        """SELECT e.role_name, s.state, r.operation_id,
                  ARRAY(SELECT kind||'/'||status FROM kestrel.operations o
                        WHERE (o.tenant_id,o.turn_id)=(t.tenant_id,t.turn_id) LIMIT 2)
             FROM kestrel.turns t JOIN kestrel.threads h USING(tenant_id,thread_id)
             JOIN kestrel.branches b USING(tenant_id,thread_id,branch_id)
             JOIN kestrel.principals p ON (p.tenant_id,p.principal_id)=(h.tenant_id,h.owner_id)
             JOIN kestrel.entitlements e ON (e.tenant_id,e.principal_id)=(h.tenant_id,h.owner_id)
             JOIN kestrel.analysis_states s ON (s.tenant_id,s.turn_id)=(t.tenant_id,t.turn_id)
             JOIN kestrel.results r ON (r.tenant_id,r.result_id)=(s.tenant_id,s.result_id)
             JOIN kestrel.operations effect ON (effect.tenant_id,effect.operation_id)=(t.tenant_id,r.operation_id)
             JOIN kestrel.catalogue_releases cat ON (t.tenant_id,t.catalogue_id)=(cat.tenant_id,cat.catalogue_id)
            WHERE current_user='k_control_owner' AND t.status='succeeded' AND effect.turn_id=t.turn_id
              AND (t.tenant_id,h.owner_id,t.turn_id,t.branch_id,t.expected_version,t.correlation_id,r.result_id)
                =(%s,%s,%s,%s,%s,%s,%s)
              AND b.version=t.expected_version+1 AND s.state_id=b.head_state_id
              AND t.attempt=1 AND t.cancel_requested_at IS NULL AND p.disabled_at IS NULL
              AND (e.scope_ref,e.policy_revision::text)=(t.admitted_scope,t.admitted_policy)
              AND e.can_analyze AND e.read_result AND r.scope_ref=e.scope_ref AND e.scope_ref='india:v1'
              AND r.revoked_at IS NULL AND r.expires_at>clock_timestamp()
              AND cat.status='active' AND cat.domain='sales' AND cat.source_revision='synthetic-sales-v2'
            LIMIT 2""",
        (
            TENANT,
            INDIA,
            ticket.turn,
            ticket.branch,
            version,
            ticket.correlation,
            UUID(turn["result_id"]),
        ),
    ).fetchall()
    require(len(rows) == 1 and UUID(turn["turn_id"]) == ticket.turn)
    role, state, operation, effects = rows[0]
    require(
        state["result_id"] == turn["result_id"] == page["result_id"]
        and "next_cursor" not in page
        and same(state["analysis"], turn["analysis"])
        and same(page["analysis"], turn["analysis"])
    )
    (receipts,) = source.execute(
        """SELECT count(*) FROM kestrel_jobs.receipts WHERE tenant_id=%s AND principal_id=%s
           AND operation_id=%s AND result_id=%s AND status='ready'
           AND revoked_at IS NULL AND expires_at>clock_timestamp()""",
        (TENANT, INDIA, operation, UUID(turn["result_id"])),
    ).fetchone()
    return {
        "state": turn["analysis"],
        "version": turn["committed_version"],
        "rows": page["rows"],
        "answer": turn["answer"],
        "snapshot": state["snapshot_id"],
        "role": role,
        "effects": effects,
        "receipts": receipts,
    }


async def compress(app, branch):
    history = IdleHistory(app.worker.jobs, app.worker.warehouse)
    require(await asyncio.to_thread(history.once) is not None)
    require(
        app.owner.execute(
            """SELECT branch_version,cardinality(source_turn_ids) FROM kestrel.summaries
           WHERE tenant_id=%s AND branch_id=%s LIMIT 2""",
            (TENANT, branch),
        ).fetchall()
        == [(8, 5)]
    )


def timings(app, ticket, worker_us, client_us):
    report = app.events.report(ticket.correlation)
    spans = report["timings"]
    require(
        report["evicted"] == report["dropped"] == 0
        and report["outcomes"] == {"ok": report["selected"]}
        and report["http"] == {"createTurn.2xx": 1}
        and all(
            spans[k]["samples"] == 1
            for k in (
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
        )
        and 0 < worker_us <= client_us
    )
    return {
        "queue_ms": spans["queue"]["max_ms"],
        "worker_us": worker_us,
        "client_us": client_us,
        "warehouse_ms": spans["warehouse.execute"]["max_ms"],
    }


@dataclass(slots=True, repr=False)
class _Family:
    model: bool
    rows: list = field(default_factory=list)
    samples: list = field(default_factory=list)
    recalled: int = 0
    audited: int = 0
    withheld: int = 0
    stage: str = "setup"
    effects: int | None = None
    held_client_us: int | None = None
    denied: int = 0

    def score(self):
        return application_score(self.rows, model=self.model)

    def report(self):
        result = self.score()
        return result | {
            "source_facts": self.recalled,
            "source_total": 70,
            "audited": self.audited,
            "held_effects": self.effects,
            "held_client_us": self.held_client_us,
            "stage": self.stage,
            "samples": self.samples,
            "withheld": self.withheld,
            "unexpected_denials": self.denied,
            "omitted_generations": 10 - result["generation_records"] if self.model else 0,
            "mandatory_abstentions": 0,
        }

    async def run(self, app, source, authority, identity, inputs, receipts):
        worker = app.worker
        jobs = worker.jobs
        require(worker.model is None)
        guard = ProposalGuard(jobs, worker.warehouse, BYTE_FIXTURE)
        facts = frozenset(read(ROOT / "oracle.json", ORACLE)["evidence"])
        fixture = cases()
        topic = await app.branch()
        for v, (label, _, command) in enumerate([("setup", "en", fixture["setup"]), *fixture["cases"]]):
            runtime = authority(25)
            use_model = bool(v and self.model)
            start = perf_counter_ns()
            self.stage = "admission"
            ticket = await app.submit(topic, v, command)
            self.stage = "claim"
            lease = await asyncio.to_thread(jobs.claim)
            require(
                lease
                and lease.turn_id == ticket.turn
                and lease.correlation == ticket.correlation
                and lease.attempt == 1
                and lease.phase == "running"
            )
            route = worker
            preparation = perf_counter_ns()
            if use_model:
                self.stage = "projection"
                position = Position(jobs, lease, v, inputs, authority.grant, identity)
                route = PilotWorker(jobs, worker.warehouse, model=position.route)
            elif v:
                self.stage = "preflight"
                prompt = await asyncio.to_thread(guard.prompt, lease)
                inputs.project(prompt)
            before = perf_counter_ns()
            preparation_us = (before - preparation) // 1000
            self.stage = "worker"
            try:
                outcome = await jobs.supervise(lease, partial(route.monitored, lease))
            finally:
                worker_us = elapsed(before)
                observed = attempts(app.owner, ticket, v, runtime.run_id if use_model else None)
                if use_model:
                    receipts.extend(observed)
                entry = {
                    "id": label,
                    "transports": [r.label for r in observed],
                    "elapsed_us": elapsed(start),
                    "correlated": True,
                }
                self.rows.append(entry)
            if outcome != "succeeded":
                self.withheld += 1
                self.denied += int(outcome == "denied")
                self.held_client_us = entry["elapsed_us"]
                (self.effects,) = app.owner.execute(
                    """SELECT count(*) FROM kestrel.operations WHERE tenant_id=%s AND turn_id=%s""",
                    (TENANT, ticket.turn),
                ).fetchone()
            require(outcome == "succeeded")
            self.stage = "readback"
            turn = await app.api.getTurn(turn_id=str(ticket.turn))
            page = await app.api.getResult(result_id=turn["result_id"])
            entry["elapsed_us"] = elapsed(start)
            entry.update(audit(app.owner, source, ticket, v, turn, page))
            if use_model:
                position.delivered(observed)
            else:
                require(not observed)
            self.stage = "sources"
            obs = observe(Catalogue(jobs.pool), lease.actor, ticket.turn, entry["elapsed_us"])
            if v:
                self.recalled += len(obs.facts & facts)
                self.audited += 1
                self.samples.append(
                    timings(app, ticket, worker_us, entry["elapsed_us"])
                    | {"preparation_us": preparation_us, "source_bytes": obs.schema_bytes}
                )
            require(
                obs.facts == facts and 0 < obs.schema_bytes <= 2048 and obs.attempts == len(observed)
            )
            self.stage = "scoring"
            require(label not in self.score()["failures"])
            if v == 7:
                self.stage = "history"
                await compress(app, ticket.branch)
            authority(0)
        require(self.score()["passed"] and self.recalled == 70 and len(self.samples) == 10)
        self.stage = "complete"


@dataclass(frozen=True, slots=True, repr=False)
class _Authority:
    grant: TrialGrant
    cutoff: float

    def __call__(self, minimum):
        runtime = self.grant.check()
        require(
            self.cutoff - monotonic() > minimum
            and (runtime.expires_at - datetime.now(UTC)).total_seconds() > minimum
        )
        return runtime


async def compare(app: Application, grant: TrialGrant, identity, *, cutoff: float):
    """The caller makes the durable, external one-shot claim before entry."""
    require(type(grant) is TrialGrant and type(cutoff) is float and 25 < cutoff - monotonic() <= 240)
    authority = _Authority(grant, cutoff)
    run = authority(25).run_id
    require(
        not app.owner.execute(
            "SELECT 1 FROM kestrel.inference_attempts WHERE runtime_id=%s LIMIT 1", (run,)
        ).fetchone()
    )
    inputs = Preflight()
    baseline, model = _Family(False), _Family(True)
    receipts = []
    matched = False
    try:
        with connect(WAREHOUSE) as source:
            await baseline.run(app, source, authority, identity, inputs, receipts)
            inputs.verify()
            # Drain the baseline branch's unscored terminal summary hint before
            # a different branch reaches its own version-eight checkpoint.
            await asyncio.to_thread(IdleHistory(app.worker.jobs, app.worker.warehouse).once)
            require(not app.owner.execute("SELECT 1 FROM kestrel.summary_work LIMIT 1").fetchone())
            await model.run(app, source, authority, identity, inputs, receipts)
            authority(0)
            matched = True
    except Exception:  # noqa: BLE001 - preserve partial evidence across all operator failures.
        # No replay or fabricated outcome. Preserve the original attempts and
        # omitted suffix. The stage is a fixed label, never exception text.
        matched = False
    result = Delivery(run, tuple(receipts), matched)
    result.packet()
    return result, {"deterministic": baseline.report(), "model": model.report()}
