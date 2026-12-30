"""E09. Exposure of content, lost prefixes, duplicated receipts and wrong clocks must fail closed."""

import unittest

from checks.resident_audit import review
from src.kestrel.adapters.inference.private import Unavailable
from src.kestrel.http.contract import encode


def row(event, at=100, **k):
    return encode(dict(event=event, at=at, **k)) + b"\n"


def issue(e):
    return [row("issuing", epoch=e), row("online", epoch=e, remaining=865)]


def question(p, e, phase="answered"):
    keys = {"position": p, "epoch": e}
    return [
        row("exchange", stage="probe", **keys, tables=1, columns=5, metrics=2, prior=p == 2),
        row("exchange", stage="inference", **keys),
        row(
            "exchange",
            stage="application",
            **keys,
            input=300,
            output=45,
            latency=1100,
            intent="query",
            follow=p == 2,
            measure_change=False,
            predicates=int(p == 2),
            groups=1,
            relationships=0,
            edit="inherit",
        ),
        row("exchange", stage="complete", **keys, phase=phase, local_clarification=phase == "clarify"),
    ]


def ready():
    records = []
    for e in (1, 2):
        records += issue(e) + question(e, e)
        records.append(
            row(
                "browser",
                position=e,
                phase="answered",
                input=300,
                output=45,
                latency=1100,
                correct=True,
                source=True,
                sql=True,
                filter=e == 2,
                chart=False,
                table=True,
                dashboard=False,
                rows=1,
            )
        )
    return records + [row("armed", start=100, end=21700), row("attached", epoch=2)]


class ResidentAudit(unittest.TestCase):
    def test_two_proofs_are_not_personal_and_no_turn_cap(self):
        records = ready() + [row("local", phase="cancelled")]
        records += question(3, 2, phase="clarify") + issue(3) + [row("renewed", epoch=3, delivered=1)]
        for p in range(4, 16):
            records += question(p, 3)
        report = review(records + [row("finished", at=110, reason="withdrawn", epoch=3, delivered=13)])
        self.assertTrue(report["proof_valid"])
        self.assertEqual(report["personal_phases"], {"local_cancelled": 1, "clarify": 1, "answered": 12})
        self.assertEqual(
            report["personal_measurements"], {"input": 3900, "output": 585, "total_ms": 14300}
        )
        self.assertEqual(report["termination"], "withdrawn")

    def test_negative_receipt_is_counted_separately_and_cannot_supply_an_answer(self):
        rejected = question(3, 2, "rejected")
        rejected[2] = row(
            "exchange",
            stage="application",
            position=3,
            epoch=2,
            input=321,
            output=43,
            latency=1180,
            intent="rejected",
        )
        report = review(ready() + rejected + question(4, 2))
        self.assertEqual(report["personal_phases"], {"rejected": 1, "answered": 1})
        self.assertEqual(report["personal_measurements"], {"input": 621, "output": 88, "total_ms": 2280})
        for bad in [
            ready() + rejected[:-1] + question(3, 2)[-1:],
            ready() + question(3, 2, "rejected"),
            ready() + rejected[:-1] + question(3, 2, "clarify")[-1:],
            issue(1)
            + question(1, 1)[:2]
            + [
                row(
                    "exchange",
                    stage="application",
                    position=1,
                    epoch=1,
                    input=321,
                    output=43,
                    latency=1180,
                    intent="rejected",
                )
            ],
        ]:
            with self.assertRaises(Unavailable):
                review(bad)

    def test_interrupted_prefix_is_neither_a_delivery_nor_a_retry(self):
        for i, stage in enumerate(("context", "probe", "inference", "application")):
            prefix = (
                ready()
                + question(3, 2)[:i]
                + [row("exchange", stage="held", boundary=stage, kind="deadline", epoch=2, position=3)]
            )
            report = review(prefix)
            self.assertEqual(report["personal_settled"], 0)
            self.assertEqual(report["incomplete_boundary"], stage)
            self.assertEqual(report["termination"], "unconfirmed")
            with self.assertRaises(Unavailable):
                review(prefix + question(3, 2))

    def test_out_of_order_events_and_unsafe_fields(self):
        records = ready()
        for bad in (
            records[:-3] + records[-2:],
            records[:3] + records[4:],
            records + question(3, 1),
            records + question(4, 2),
            records + [row("local", phase="failed", content="untrusted")],
            records + [row("armed", start=100, end=21700)],
            records + issue(5),
            records + [row("finished", epoch=2, reason="expired", delivered=0)],
            records + [row("finished", at=21700, epoch=2, reason="expired", delivered=0)],
            records + [row("finished", epoch=2, reason="withdrawn", delivered=1)],
        ):
            with self.assertRaises(Unavailable):
                review(bad)

    def test_expiry_after_short_last_epoch(self):
        records = ready()
        for n in range(1, 34):
            at = 100 + 650 * n
            records += [
                row("issuing", at=at, epoch=n + 2),
                row("online", at=at, epoch=n + 2, remaining=min(860, 21700 - at)),
                row("renewed", at=at, epoch=n + 2, delivered=0),
            ]
        report = review(records + [row("finished", at=21696, epoch=35, reason="expired", delivered=0)])
        self.assertEqual(report["termination"], "expired")
        self.assertEqual(report["personal_settled"], 0)
        self.assertEqual(report["resource_samples"], 0)
