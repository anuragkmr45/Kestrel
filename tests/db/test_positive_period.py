"""K25. Independent authorized projection from the real application, no live transport."""

import asyncio
from hashlib import sha256
from time import perf_counter_ns

from apps.mock_runtime import proposal
from checks.catalogue import refresh
from checks.evaluation import observe
from checks.positive import ORACLE, ROOT, cases, read, score
from checks.positive_meter import Preflight
from src.kestrel.adapters.inference.projection import project, read_output
from src.kestrel.catalogue import Catalogue
from src.kestrel.domain.plan import period
from src.kestrel.domain.proposal import BYTE_FIXTURE, prepare
from src.kestrel.http.contract import decode, encode
from src.kestrel.worker.guard import ProposalGuard
from src.kestrel.worker.idle import IdleHistory
from tests.contract.test_projection import completion
from tests.db.test_pilot import PilotCase


class Positive(PilotCase):
    def check_measured(self, preflight, issued):
        local = (226, 234, 240, 241, 241, 241, 242, 284, 283, 288)
        served = (402, 412, 420, 421, 421, 421, 422, 474, 473, 477)
        for i, (original, history, wire) in enumerate(issued):
            meter = preflight.meter(i + 1)
            current = prepare(original.binding, meter, history)
            self.assertTrue(current.messages == original.messages and current.schema == original.schema)
            call = project(current, meter)
            self.assertTrue(call.wire == wire)
            pin = preflight.request_digest(i + 1)
            self.assertTrue(pin == sha256(wire + b"\n").digest())
            self.assertFalse(pin == preflight.request_digest(i or 10))
            self.assertEqual((current.input_tokens, call.input_tokens), (local[i], served[i]))
            packet = encode({"messages": decode(wire)["messages"]})
            with self.assertRaisesRegex(ValueError, "unmeasured"):
                meter.units(packet)
            with self.assertRaisesRegex(ValueError, "unmeasured"):
                meter.units(packet + b" ", full=True)
            with self.assertRaisesRegex(ValueError, "unmeasured"):
                preflight.meter(i or 10).units(packet, full=True)
            answer = completion()
            message = answer["choices"][0]["message"]
            content = decode(message["content"].encode())
            measured = sha256()
            for year in (2024, 2025):
                for pop, count in (("all_permitted", 65), ("inherit", 63)):
                    for comp in ("none", "inherit"):
                        raw = encode(dict(content, period=period(year), population=pop, comparison=comp))
                        self.assertEqual(meter.units(raw), count)
                        if year == 2025:
                            measured.update(raw + b"\n")
                        message["content"] = raw.decode()
                        if year == original.binding.request.year:
                            self.assertTrue(read_output(call, encode(answer), meter) == raw)
                        else:
                            with self.assertRaisesRegex(ValueError, "unrequested_period"):
                                read_output(call, encode(answer), meter)
            self.assertEqual(
                measured.hexdigest(), "6fbb1e83a58cd7605901a589f951e50cedfddd8d29ae124b3cf39673d2e02138"
            )

    async def test_eligible_family_preserves_exact_membership_and_scoped_evidence(self):
        refresh(self.admin)
        case = cases()
        facts = frozenset(read(ROOT / "oracle.json", ORACLE)["evidence"])
        preflight = Preflight()
        issued = []
        guard = ProposalGuard(self.worker.jobs, self.warehouse, BYTE_FIXTURE)
        history = IdleHistory(self.worker.jobs, self.warehouse)
        index = Catalogue(self.workers)
        rows = []
        for v, (name, _, command) in enumerate([("setup", "en", case["setup"]), *case["cases"]]):
            start = perf_counter_ns()
            request = self.command(command, v)
            ticket = await self.api.createTurn(**request)
            lease = self.worker.jobs.claim()
            self.assertEqual(str(lease.turn_id), ticket["turn_id"])
            if v:
                prompt = await asyncio.to_thread(guard.prompt, lease)
                wire = preflight.project(prompt).wire
                issued.append((prompt, guard.summaries.recall(lease), wire))
                # No reference answer enters the simulated proposal or worker.
                reply = proposal(decode(wire))
                checked = await asyncio.to_thread(guard.check, lease, prompt, encode(reply))
                self.assertEqual(checked.products, ("C",))
                self.assertEqual(checked.excluded, ())
            self.assertEqual(await asyncio.to_thread(self.worker.process, lease), "succeeded")
            turn = await self.api.getTurn(turn_id=ticket["turn_id"])
            page = await self.api.getResult(result_id=turn["result_id"])
            elapsed = (perf_counter_ns() - start) // 1000
            self.assertEqual(await self.api.createTurn(**request), ticket)
            if v:
                self.assertEqual(turn["analysis"], checked.analysis())
            observation = observe(index, lease.actor, lease.turn_id, elapsed)
            self.assertEqual(observation.facts, facts)
            self.assertEqual(observation.attempts, 0)
            self.assertTrue(0 < observation.schema_bytes <= 2048)
            state = self.scalar(
                "SELECT state FROM kestrel.analysis_states WHERE turn_id=%s", lease.turn_id
            )
            self.assertEqual(turn["analysis"], state["analysis"])
            self.assertEqual(page["analysis"], turn["analysis"])
            self.assertEqual(turn["result_id"], state["result_id"])
            ops = self.admin.execute(
                "SELECT kind||'/'||status,operation_id FROM kestrel.operations WHERE turn_id=%s LIMIT 2",
                (lease.turn_id,),
            ).fetchall()
            self.assertEqual(len(ops), 1)
            receipts = self.source.execute(
                """SELECT count(*) FROM kestrel_jobs.receipts WHERE result_id=%s
                    AND tenant_id=%s AND operation_id=%s AND principal_id=%s AND status='ready'
                    AND revoked_at IS NULL AND expires_at>statement_timestamp()""",
                (turn["result_id"], lease.actor.tenant_id, ops[0][1], lease.actor.principal_id),
            ).fetchone()[0]
            rows.append(
                {
                    "id": name,
                    "state": turn["analysis"],
                    "version": turn["committed_version"],
                    "rows": page["rows"],
                    "answer": turn["answer"],
                    "snapshot": state["snapshot_id"],
                    "role": lease.actor.role,
                    "effects": [op[0] for op in ops],
                    "receipts": receipts,
                    "transports": [],
                    "correlated": True,
                    "elapsed_us": elapsed,
                }
            )
            if v == 7:
                # Place this case first in a shared synthetic test cluster.
                self.admin.execute(
                    """UPDATE kestrel.summary_work SET due_at=clock_timestamp()-interval '2 days'
                    WHERE branch_id=%s""",
                    (self.branch,),
                )
                self.assertIsNotNone(await asyncio.to_thread(history.once))
        sealed = preflight.verify()
        self.assertEqual(len(sealed), 10)
        self.assertTrue(all(len(s) == 7 for s in sealed))
        self.assertEqual(len({s[3] for s in sealed}), 10)
        self.assertEqual(len({s[6] for s in sealed}), 10)
        self.check_measured(preflight, issued)
        result = score("deterministic", rows)
        self.assertTrue(result["passed"], result["failures"])
        self.assertEqual(result["fields"], [90, 90])
        self.assertEqual(result["answered"], 0)
        self.assertEqual(result["exact"], 10)
