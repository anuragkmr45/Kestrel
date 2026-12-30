"""Analytical reference scoring is independent of transport receipts."""
from unittest import TestCase

from deploy.windows import dynamic_plan as plan, dynamic_review as review, fixture
from deploy.windows.dynamic_probe import request, vector
from tests.windows.test_resident import wire_reply


def observation(payload, answer, identifier="1"):
    stats = dict(wire_reply("0" * 32)["stats"], valid=True)
    return payload, plan.completion(identifier * 32, answer, stats), stats, 8


class DynamicScores(TestCase):
    def test_queries_abstentions_and_omissions_stay_separate(self):
        query, out, unclear = request(), request(question="unknown"), request(question="ambiguous")
        deny = plan.DEFAULTS | dict(intent="unsupported", reason="metric")
        ask = plan.DEFAULTS | dict(intent="clarify", reason="ambiguous")
        reference = review.freeze([(query, vector()), (out, deny), (unclear, ask), (query, vector())])
        result = review.compare(reference, {0: observation(query, vector(grain="day")),
                                            1: observation(out, ask, "2"),
                                            2: observation(unclear, vector(), "3")})
        self.assertEqual((result["total"], result["validated"], result["missing"]), (4, 3, 1))
        self.assertEqual((result["query"], result["query_exact"], result["exact"]), (2, 0, 0))
        self.assertEqual((result["negative"], result["abstained"], result["unsafe_query"]), (2, 1, 1))
        self.assertEqual((result["clarify"], result["clarification_intent"]), (1, 0))
        self.assertEqual((result["query_components"]["selection"], result["query_components"]["period"]), (1, 0))
        self.assertEqual((result["input_tokens"], result["output_tokens"]), (1200, 195))
        self.assertNotIn("p95", result["validated_ms"])
        self.assertNotIn("unknown", str(result))

    def test_correct_results_and_incomplete_report(self):
        payload = request()
        ref = review.freeze([(payload, vector())])
        good = review.compare(ref, {0: observation(payload, vector())})
        self.assertEqual(good["query_exact"], 1)
        self.assertTrue(all(v == 1 for v in good["query_components"].values()))
        held = review.compare(ref, {})
        self.assertEqual(held["validated_ms"], {"n": 0})
        self.assertEqual((held["total"], held["missing"], held["intent"]), (1, 1, 0))

    def test_no_drift_duplicate_responses_or_extra_observations(self):
        payload = request()
        ref = review.freeze([(payload, vector())] * 2)
        good = observation(payload, vector())
        for rows in ({0: good, 1: good}, {2: good}, {True: good},
                     {0: observation(request(question="changed"), vector())},
                     {0: (*good[:2], dict(good[2], output_tokens=99), 5)},
                     {0: (*good[:2], dict(good[2], valid=False), 5)},
                     {0: (*good[:2], dict(good[2], first_ns=21), 5)},
                     {0: (*good[:3], -1)}):
            with self.assertRaises((ValueError, fixture.Rejected)):
                review.compare(ref, rows)
        with self.assertRaises(fixture.Rejected):
            review.freeze([(payload, vector(source="t8"))])
        with self.assertRaises(ValueError):
            review.freeze([(payload, vector())] * 11)
