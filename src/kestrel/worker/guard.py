"""Lease-bound review for an analysis proposal. Caller owns transport and effect admission."""

from ..catalogue import Catalogue
from ..domain.analysis import scripted
from ..domain.proposal import Binding, Meter, Prompt, prepare, validate_reply
from ..evidence import retrieve
from ..http.contract import decode, encode
from . import deterministic, questions
from .leases import Fenced, Lease, Leases
from .memory import Summaries
from .state import authorize, head, products


class ProposalGuard:
    def __init__(self, jobs: Leases, warehouse, meter: Meter):
        self.jobs = jobs
        self.warehouse = warehouse
        self.index = Catalogue(jobs.pool)
        self.meter = meter
        self.summaries = Summaries(jobs, warehouse)

    def _catalogue(self, lease):
        release = None
        for item in ("product_id", "business_day"):
            bundle = retrieve(
                self.index,
                lease.actor,
                ("net_revenue", item),
                count_tokens=lambda path: self.meter.units(encode(list(path))),
            )
            expected = (
                "net_revenue",
                5,
                "certified.daily_sales",
                1,
                item,
                1,
                "requires",
                "contains",
                {},
                {},
            )
            if (
                bundle.path != expected
                or bundle.repairs
                or not bundle.release
                or (release and bundle.release != release)
            ):
                raise PermissionError("evidence_unavailable")
            release = bundle.release
        return release

    def _binding(self, lease: Lease):
        with self.jobs.locked(lease) as (c, row):
            base = head(c, row)
            reply = questions.answer(c, row)
            if row["dashboard_id"] is not None or (
                row["referenced_result_id"]
                and row["referenced_result_id"] not in (base.result, base.cohort)
            ):
                raise PermissionError("foreign_reference")
            text = row["input_text"]
            intent = deterministic.request(base, text, reply)
            if isinstance(intent, str):
                raise ValueError("clarification_required")
        granted = authorize(self.warehouse, lease, base)
        evidence = products(self.warehouse, lease, granted, intent)
        plan = scripted(base, evidence, intent)
        source = self.warehouse.prepare(lease.actor, plan)
        catalogue = self._catalogue(lease)
        with self.jobs.locked(lease) as (c, current):
            if (
                head(c, current) != base
                or current["release_id"] != row["release_id"]
                or current["input_text"] != text
            ):
                raise Fenced("stale_base")
            if current["catalogue_id"] is None:
                c.execute(
                    "UPDATE turns SET catalogue_id=%s WHERE tenant_id=%s AND turn_id=%s",
                    (catalogue, lease.actor.tenant_id, lease.turn_id),
                )
            elif current["catalogue_id"] != catalogue:
                raise PermissionError("changed_catalogue")
        return Binding(
            lease.actor,
            lease.token,
            catalogue,
            row["release_id"],
            evidence,
            intent,
            text,
            source.scope_version,
        )

    def prompt(self, lease: Lease) -> Prompt:
        binding = self._binding(lease)
        return prepare(binding, self.meter, self.summaries.recall(lease))

    def check(self, lease: Lease, prompt: Prompt, content: bytes):
        # Validate against the issued shape before repeating database work.
        plan = validate_reply(prompt, prompt.binding, content, self.meter)
        if self._binding(lease) != prompt.binding:
            raise PermissionError("stale_binding")
        # A valid head alone does not establish that every cited older result
        # is still authorized. The prompt carries only a bounded prefix.
        issued = decode(decode(prompt.messages)[0]["content"].encode())["prior_topics"]
        if issued:
            history = self.summaries.recall(lease)
            valid = [
                dict(source=cue.version, topic=cue.topic) for cue in history.recent + history.summary
            ]
            if issued != valid[: len(issued)]:
                raise PermissionError("stale_history")
        return plan

    def repair(self, lease: Lease, previous: Prompt) -> Prompt:
        if previous.repair:
            raise ValueError("repair_limit")
        current = self._binding(lease)
        if current != previous.binding:
            raise PermissionError("stale_binding")
        # Never quote an invalid output or history back into the repair.
        return prepare(current, self.meter, repair=True)
