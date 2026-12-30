"""One K24 interruption on the isolated Mac application.

The operator starts the original sender in a different process and waits for
it to exit before returning unknown. A lost reply is never a proof of death.
This module does not issue credentials, listen, replay or schedule work.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from threading import Lock
from uuid import UUID

from apps.monitor import workload
from checks.identities import INDIA, TENANT
from checks.interruption import Original, Probe
from checks.model_turn import _attempts, _readback
from checks.ordered import TrialGrant, require
from checks.paired_application import OWNERS, Admission, Application, sender
from checks.paired_command import Bound, Prebind
from checks.paired_retirement import Withdrawn
from src.kestrel.adapters.inference.private import Credential
from src.kestrel.control.termination import retire
from src.kestrel.domain.plan import SalesPlan


async def send(
    grant: TrialGrant, identity: Callable[[], Credential], confirm: Callable[[], bool]
) -> dict:
    """Worker side. The confirmation signal conveys no operator or attempt data."""
    grant.check()
    with sender() as (worker, events):
        lease = await asyncio.to_thread(worker.jobs.claim)
        require(lease and lease.phase == "running" and lease.attempt == 1)
        original = Original(grant, identity, lease.correlation, confirm=confirm)
        worker.model = original.route
        outcome = await worker.jobs.supervise(lease, lambda: worker.monitored(lease))
        require(outcome == "reconcile")
        original.pending()
        report = events.report(lease.correlation)
        times = report["timings"]
        require(
            report["dropped"] == report["evicted"] == 0
            and report["outcomes"].get("error") == 1
            and all(
                times[k]["samples"] == 1
                for k in ("queue", "graph.resolve", "graph.retrieve", "graph.plan")
            )
            and "warehouse.execute" not in times
        )
        return {
            k: times[k]["max_ms"] for k in ("queue", "graph.resolve", "graph.retrieve", "graph.plan")
        }


@dataclass(frozen=True, slots=True, repr=False)
class Drill:
    """Operator side. Only a fresh, previously reserved session may start this trial."""

    app: Application
    seed: Admission
    result: UUID
    pending: Admission
    gate: Prebind
    _settlement: Lock = field(default_factory=Lock, init=False, compare=False)

    @classmethod
    async def begin(cls, app: Application, grant: TrialGrant):
        runtime = grant.check()
        require(
            not app.owner.execute(
                "SELECT 1 FROM kestrel.inference_attempts WHERE runtime_id=%s LIMIT 1",
                (runtime.run_id,),
            ).fetchone()
        )
        topic = await app.branch()
        seed = await app.submit(topic, 0, "Show India net revenue in 2025 excluding product F.")
        require(app.worker.model is None and await app.worker.once() == "succeeded")
        result = await app.api.getTurn(turn_id=str(seed.turn))
        page = await app.api.getResult(result_id=result["result_id"])
        operations = app.owner.execute(
            """SELECT o.kind,o.status,r.result_id FROM kestrel.operations o
               LEFT JOIN kestrel.results r USING (tenant_id,operation_id)
               WHERE (o.tenant_id,o.turn_id)=(%s,%s) LIMIT 2""",
            (TENANT, seed.turn),
        ).fetchall()
        _readback(
            result,
            page,
            operations,
            app.events.report(seed.correlation),
            version=1,
            year=2025,
            amount="350.00",
        )
        require(not _attempts(app.owner, seed.turn))
        grant.check()
        pending = await app.submit(topic, 1, "Keep these filters for 2024.")
        require(seed.correlation != pending.correlation)
        return cls(app, seed, UUID(result["result_id"]), pending, Prebind(pending.turn, grant))

    def _no_effect(self):
        # Check the same active principal, scope and original saved state at
        # every boundary. The F exclusion must remain the committed head.
        row = self.app.owner.execute(
            """SELECT t.status,t.reason_code,t.answer,b.version,s.state->'analysis',s.state->>'result_id'
               FROM kestrel.turns t JOIN kestrel.branches b USING (tenant_id,thread_id,branch_id)
               JOIN kestrel.analysis_states s ON (s.tenant_id,s.state_id)=(b.tenant_id,b.head_state_id)
               JOIN kestrel.threads h ON (h.tenant_id,h.thread_id)=(t.tenant_id,t.thread_id)
               JOIN kestrel.principals p ON (p.tenant_id,p.principal_id)=(h.tenant_id,h.owner_id)
               JOIN kestrel.entitlements e ON (e.tenant_id,e.principal_id)=(t.tenant_id,h.owner_id)
               JOIN kestrel.catalogue_releases c ON (c.tenant_id,c.catalogue_id)=(t.tenant_id,t.catalogue_id)
               WHERE current_user='k_control_owner'
                 AND (t.tenant_id,h.owner_id,t.turn_id,t.branch_id,t.correlation_id,s.turn_id)
                     =(%s,%s,%s,%s,%s,%s)
                 AND t.cancel_requested_at IS NULL AND p.disabled_at IS NULL
                 AND e.role_name='business_analyst' AND e.can_analyze AND e.read_result
                 AND (e.scope_ref,e.policy_revision::text)=(t.admitted_scope,t.admitted_policy)
                 AND e.scope_ref='india:v1' AND c.domain='sales' AND c.status='active'
                 AND c.source_revision='synthetic-sales-v2'
                 AND NOT EXISTS (SELECT FROM kestrel.operations o
                     WHERE (o.tenant_id,o.turn_id)=(t.tenant_id,t.turn_id))
                 AND NOT EXISTS (SELECT FROM kestrel.analysis_states a
                     WHERE (a.tenant_id,a.turn_id)=(t.tenant_id,t.turn_id))""",
            (
                TENANT,
                INDIA,
                self.pending.turn,
                self.pending.branch,
                self.pending.correlation,
                self.seed.turn,
            ),
        ).fetchone()
        require(
            row
            and row[2:] == (None, 1, SalesPlan(year=2025, excluded=("F",)).analysis(), str(self.result))
        )
        return row[:2]

    def _alerts(self, *, unresolved: bool):
        visible = workload(self.app.pool, OWNERS)
        private = workload(self.app.worker.jobs.pool, OWNERS)
        require(
            all(v["alerts"].count("reconcile") == int(unresolved) for v in (visible, private))
            and "model_unknown" not in visible["counts"]
            and private["counts"].get("model_unknown", 0) == int(unresolved)
        )
        return private

    def outstanding(self, bound: Bound):
        r = bound.reservation
        attempts = _attempts(self.app.owner, self.pending.turn)
        require(
            self._no_effect()[0] == "reconciling"
            and (r.correlation, r.run_id, r.transport)
            == (self.pending.correlation, self.gate.grant.runtime.run_id, 2)
            and len(attempts) == 2
            and attempts[0][1:] == (r.run_id, r.correlation, 1, "health", "probe")
            and attempts[1] == (r.challenge, r.run_id, r.correlation, 2, "analysis", "unknown")
        )
        return self._alerts(unresolved=True)

    def issued(self, bound: Bound) -> datetime:
        self.outstanding(bound)
        return self.app.owner.execute(
            """SELECT started_at FROM kestrel.inference_attempts
               WHERE (tenant_id,turn_id,attempt_id)=(%s,%s,%s)""",
            (TENANT, self.pending.turn, bound.reservation.challenge),
        ).fetchone()[0]

    async def settle(
        self,
        record: Withdrawn,
        probe: Probe,
        receipt: bytes,
        operator: bytes,
        *,
        issuer: str,
        status_at: datetime,
        authorized: Callable[[], bool],
    ):
        require(self._settlement.acquire(blocking=False) and authorized() is True)
        self.outstanding(record.bound)
        observed = record.witness(probe, receipt, operator, issuer=issuer, status_at=status_at)
        require(authorized() is True and datetime.now(UTC) >= observed.probe_at)
        retire(
            self.app.owner,
            TENANT,
            self.pending.turn,
            receipt,
            issuer=issuer,
            observe=lambda challenge: observed if challenge == observed.challenge else None,
        )
        # The original worker exited. The fresh worker has no model route.
        require(self.app.worker.model is None and await self.app.worker.once() == "stopped")
        status, reason = self._no_effect()
        require((status, reason) in (("failed", "dependency_offline"), ("expired", "deadline_expired")))
        self._alerts(unresolved=False)
        actual = await self.app.api.getTurn(turn_id=str(self.pending.turn))
        retained = await self.app.api.getResult(result_id=str(self.result))
        require(
            actual["status"] == status
            and "answer" not in actual
            and "result_id" not in actual
            and retained["analysis"] == SalesPlan(year=2025, excluded=("F",)).analysis()
            and retained["rows"] == [["350.00"]]
        )
        attempt = self.app.owner.execute(
            """SELECT a.status,a.retired_command,a.replacement_run,
                (SELECT count(*) FROM kestrel.audit x WHERE x.tenant_id=a.tenant_id
                  AND x.turn_id=a.turn_id AND x.action='reconcile_model' AND x.decision='terminated')
               FROM kestrel.inference_attempts a
               WHERE (a.tenant_id,a.turn_id,a.attempt_id)=(%s,%s,%s)""",
            (TENANT, self.pending.turn, observed.challenge),
        ).fetchone()
        require(
            attempt == ("terminated", observed.command, observed.replacement, 1)
            and len(_attempts(self.app.owner, self.pending.turn)) == 2
        )
        return status
