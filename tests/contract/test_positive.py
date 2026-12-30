"""K25. Scorer controls only. Do not treat copied expectations as observations."""

from collections import Counter
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from checks.positive import ROOT, Requests, cases, reference, score
from scripts.validation.compose_positive import held_position


def control(mode="simulation"):
    return [
        dict(
            **item,
            id=name,
            elapsed_us=n + 1,
            correlated=True,
            transports=["health/probe", "analysis/answered"] if n and mode == "simulation" else [],
        )
        for n, (name, item) in enumerate(reference().items())
    ]


class PositiveControls(TestCase):
    def test_failed_readback_keeps_cost_without_retry_or_inferred_admission(self):
        thread = {"thread_id": str(uuid4()), "root_branch_id": str(uuid4())}
        arguments = (None, thread, "simulation", control()[:2], "P02", 105)
        one = b'{"correlated":true,"transports":["health/probe","analysis/unknown"],"effects":0}'
        with patch("scripts.validation.compose_positive.sql", return_value=one) as read:
            hold = held_position(*arguments)
            read.assert_called_once()
            self.assertEqual(read.call_args.kwargs["version"], 2)
            self.assertEqual(hold.result["exact"], 1)
            self.assertEqual(hold.result["unsettled"], 1)
            self.assertEqual(hold.result["missing"], 8)
            self.assertIsNone(hold.result["p95_client_us"])
            for identifier in thread.values():
                self.assertNotIn(identifier, str(hold))
        for raw in (b"", one + b"\n" + one, one.replace(b"true", b"false")):
            with patch("scripts.validation.compose_positive.sql", return_value=raw) as read:
                with self.assertRaisesRegex(RuntimeError, "reconcile"):
                    held_position(*arguments)
                read.assert_called_once()

    def test_family_and_oracle_pins(self):
        family = cases()
        self.assertEqual(family["split"], "validation")
        self.assertEqual(Counter(p[1] for p in family["cases"]), {"en": 7, "hi_en": 2, "hi": 1})
        self.assertEqual(list(reference())[1:], [p[0] for p in family["cases"]])
        with TemporaryDirectory() as folder:
            for name, helper in (("cases", cases), ("oracle", reference)):
                filename = name + ".json"
                (Path(folder) / filename).write_bytes((ROOT / filename).read_bytes() + b" ")
                with self.assertRaises(ValueError):
                    helper(Path(folder))

    def test_clients_cannot_claim_a_qualified_run(self):
        for mode in ("simulation", "deterministic"):
            result = score(mode, control(mode))
            self.assertTrue(result["passed"])
            self.assertFalse(result["qualified"])
            self.assertEqual(result["p95_client_us"], 11)
            self.assertEqual(result["exact"], 10)
            self.assertEqual(result["answered"], 10 if mode == "simulation" else 0)
        self.assertFalse(score("simulation", control("deterministic"))["passed"])
        self.assertFalse(score("deterministic", control())["passed"])
        with self.assertRaises(ValueError):
            score("live", control())

    def test_each_position_requires_full_state_result_and_parent(self):
        rows = control()
        for i, row in enumerate(rows):
            for key in row:
                changed = deepcopy(rows)
                del changed[i][key]
                result = score("simulation", changed)
                self.assertFalse(result["passed"])
                self.assertIn(row["id"], result["failures"])
                self.assertIsNone(result["p95_client_us"])
                self.assertEqual(result["exact"], max(0, i - 1))
        for key, value in (
            ("receipts", True),
            ("version", True),
            ("correlated", 1),
            ("elapsed_us", True),
            ("role", "administrator"),
            ("server_ms", 0),
            ("effects", ["query/succeeded", "chart/succeeded"]),
        ):
            changed = deepcopy(rows)
            changed[0][key] = value
            self.assertFalse(score("simulation", changed)["passed"])
        rows[1]["state"]["filters"].reverse()
        self.assertFalse(score("simulation", rows)["passed"])

    def test_uncertain_reply_stops_credit_and_counts_omissions(self):
        rows = control()[:3]
        rows[-1]["transports"][-1] = "analysis/unknown"
        result = score("simulation", rows)
        self.assertFalse(result["passed"])
        self.assertEqual((result["eligible"], result["exact"], result["missing"]), (10, 1, 8))
        self.assertEqual(
            (result["probes"], result["generation_records"], result["answered"], result["unsettled"]),
            (2, 2, 1, 1),
        )
        self.assertIsNone(result["p95_client_us"])
        rows = control()
        result = score("simulation", rows + rows[-1:])
        self.assertEqual(result["extra"], 1)
        self.assertEqual(result["answered"], 11)
        self.assertFalse(result["passed"])
        rows[4], rows[5] = rows[5], rows[4]
        self.assertEqual(score("simulation", rows)["exact"], 3)

    def test_request_order_count_and_aggregate(self):
        requests = Requests()
        for value in (b"", b"a\n", b"x" * 32769):
            with self.assertRaises(ValueError):
                requests.add(value)
        for _ in range(10):
            requests.add(b"{}")
        with self.assertRaises(ValueError):
            requests.verify()
        with self.assertRaises(ValueError):
            requests.add(b"{}")
