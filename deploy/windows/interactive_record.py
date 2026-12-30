"""Write-once diagnostic evidence for the isolated v3 gateway.

The protected service directory is the only destination. An observation is never a
delivery receipt. A reservation without a terminal outcome remains uncertain.
"""
from uuid import UUID

from . import comparison_record, dynamic_plan, private_record, runtime_worker, trace
from .gpu_kit import require


class Journal:
    def __init__(self, folder, run):
        self.folder = folder
        self.run = run
        self.runtime = private_record.external_id(run)
        self.dispatched = 0
        self.terminal = 0
        self.last_health = None
        self.held = False

    def _write(self, kind, turn, data):
        # No application text, scoped aliases, statements, labels, user identity or exceptions.
        # Use the authenticated UUID only to join the separate protected observations.
        internal = UUID(trace.correlation(turn)).hex
        try:
            private_record.record(self.folder, kind, internal, dict(runtime=self.runtime, **data))
        except Exception:
            self.held = True
            raise ValueError("interactive_evidence") from None

    def reserve(self, position, turn):
        require(not self.held and type(position) is int and self.dispatched == position < dynamic_plan.LIMIT
                and self.last_health == turn and self.terminal == position * 2 + 1, "interactive_order")
        self._write("dreserve", turn, dict(position=position + 1))
        self.dispatched += 1

    def generated(self, position, turn, payload, plan, stats):
        require(self.dispatched == position + 1 and self.last_health == turn and not self.held
                and stats["valid"] is True, "interactive_generation")
        context = dynamic_plan.parse(payload)
        dynamic_plan.validate(plan, dynamic_plan.Scope(context))
        prior = context["state"]
        measures = plan["measures"] or (prior["measures"] if prior and plan["follow_up"] else [])
        self._write("dplan", turn, dict(
            position=position + 1, intent=plan["intent"], follow_up=plan["follow_up"],
            prior=prior is not None, named_filter=any(f["value"] for f in plan["filters"]),
            edit=plan["edit"], changed_measure=bool(prior and measures and prior["measures"] != measures),
            has_measure=bool(measures), dimensions=len(plan["dimensions"]), links=len(plan["links"]),
            input_tokens=stats["input_tokens"], output_tokens=stats["output_tokens"]))

    def finish(self, service, row):
        # Never let an unauthenticated caller select a filename. A refused, duplicated or
        # out-of-order transport cannot authorize another submission.
        if self.held or row.turn is None or row.route not in ("health", "execute"):
            self.held = True
            return
        require(row.valid() and row.arrival == self.terminal + 1 <= 2 * dynamic_plan.LIMIT
                and row.last_arrival == row.arrival, "interactive_transport")
        pos = (row.arrival - 1) // 2
        probe = row.route == "health"
        require(probe == (row.arrival % 2 == 1) and (probe or self.last_health == row.turn),
                "interactive_transport")
        meta = dict(position=pos + 1, outcome=row.span.outcome, elapsed_ms=row.span.duration_ms)
        if not probe:
            backend = service.backend
            refusal = backend.last_refusal
            require(refusal is None or refusal in runtime_worker.INVALID, "interactive_refusal")
            meta.update(reserved=self.dispatched > pos, handler_dispatched=row.service_ms is not None,
                        worker_called=pos in service.generated, measured=len(backend.stats) > pos,
                        uncertain=bool(service.gate.uncertain), invalid_input=bool(backend.invalid_inputs),
                        worker_unavailable=bool(backend.unavailable), refusal=refusal)
            if len(backend.stats) > pos:
                stats = backend.stats[pos]
                meta.update(input_tokens=stats["input_tokens"], output_tokens=stats["output_tokens"],
                            valid=stats["valid"], first_ns=stats["first_ns"], total_ns=stats["total_ns"])
        self._write("dhealth" if probe else "danswer", row.turn, meta)
        self.terminal += 1
        self.last_health = row.turn if probe and row.span.outcome == "ok" else None
        self.held |= row.span.outcome != "ok"

    def reconcile(self, service, comparison, *, eligible):
        """Flush local and independently compared counters *before* any positive-close check."""
        counts = service.observations.report(service)
        self._write("dsummary", self.runtime, dict(
            arrivals=counts["seen"], terminal=self.terminal, reservations=self.dispatched,
            dispatched=service.gate.dispatched, settled=service.gate.finished,
            local_idle=counts["local_idle"], coverage=counts["covered"],
            held=self.held or service.stopped or not eligible,
            comparison={k: comparison[k] for k in comparison_record.CLOSE} if comparison else None))
