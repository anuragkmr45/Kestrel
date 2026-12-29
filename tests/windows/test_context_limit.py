import hashlib
import unittest
from unittest.mock import Mock, patch

from deploy.windows import context_limit as limit, development_cases, fixture, proposal, runtime_worker


def pinned(payload):
    return patch.object(limit, "REQUEST_SHA256", hashlib.sha256(fixture.encode(payload) + b"\n").hexdigest())


class PaddingCounter:
    all_special_tokens = ()

    def encode(self, text, **opts):
        return [1] * (5 + text.count(" x"))

    def apply_chat_template(self, messages, **opts):
        count = sum(len(self.encode(line)) for msg in messages for line in msg["content"].splitlines())
        return [1] * (21 + count)


class Boundary(unittest.TestCase):
    def setUp(self):
        self.packet = proposal.request(development_cases.exclusion())

    def test_host_only_frozen_packet_no_remote_selector(self):
        with self.assertRaises(fixture.Rejected):
            limit.control(self.packet)
        with pinned(self.packet):
            self.assertEqual(limit.control(self.packet), development_cases.exclusion())
            for field in ({"op": "boundary"}, {"input_tokens": 1}, {"max_tokens": 2047}):
                with self.assertRaises(fixture.Rejected):
                    limit.control({**self.packet, **field})
        for name in ("boundary", "padding", "op", "input_tokens", "schema"):
            with self.assertRaises(fixture.Rejected):
                proposal.servable({**self.packet, name: 1})

    def test_full_reserve_exact_section_counts_without_mutating_input(self):
        before = fixture.encode(self.packet)
        with pinned(self.packet):
            job, exact, overflow = limit.boundary(PaddingCounter(), self.packet)
        self.assertEqual((len(job.ids), job.output), (6144, 2048))
        self.assertEqual(len(overflow[0]) - len(exact[0]), 2)
        self.assertEqual(exact[1], overflow[1])
        self.assertEqual(job.sections, dict(limit.ALLOCATIONS, examples=515))
        self.assertEqual(job.context, development_cases.exclusion())
        self.assertEqual(job.schema, proposal.guided(job.context))
        self.assertEqual(fixture.encode(self.packet), before)

    def test_bad_counter_cannot_force_a_qualified_job(self):
        tokenizer = PaddingCounter()
        tokenizer.encode = lambda *args, **kwargs: [1]
        with pinned(self.packet), self.assertRaises(fixture.Rejected):
            limit.boundary(tokenizer, self.packet)
        with self.assertRaises(fixture.Rejected):
            limit.sized(PaddingCounter(), "schema", {}, 2049)

    def test_strict_aggregate_projection(self):
        row = {"input": 6144, "refused": 6145, "output_reserve": 2048, "overhead": 21,
               "sections": dict(limit.ALLOCATIONS, examples=515)}
        self.assertEqual(limit.report(row), row)
        for change in (dict(input=6143), dict(refused=6146), dict(output_reserve=1), dict(overhead=True),
                       dict(content="x"), dict(sections=dict(row["sections"], examples=516)),
                       dict(sections=dict(row["sections"], examples=514, schema=2049))):
            with self.assertRaises(fixture.Rejected):
                limit.report({**row, **change})


class OperatorOnly(unittest.IsolatedAsyncioTestCase):
    async def test_wrong_control_rejected_in_worker_before_generation(self):
        class Idle:
            is_running = True

            def get_num_unfinished_requests(self):
                return 0

            async def check_health(self):
                pass

        worker = runtime_worker.Worker(Idle(), PaddingCounter(), Mock())
        result = await worker.generate("a" * 32, proposal.request(development_cases.exclusion()), boundary=True)
        self.assertEqual(result, {"id": "a" * 32, "status": "invalid_input"})
