import json
import unittest
from copy import deepcopy
from uuid import uuid4

from scripts.validation.load_ledger import array, index, lookup
from scripts.validation.load_resources import ROLES, pg_delta, safe, usage
from scripts.validation.load_score import API, MOCK, WORKER, Audit, distribution, summary


def uid():
    return str(uuid4())


def observer(stages):
    count = len(stages)
    return {
        "selected": count,
        "outcomes": {"ok": count},
        "dropped": 0,
        "evicted": 500,
        "http": {"createTurn.2xx": 1} if stages == API else {},
        "timings": {k: {"samples": 1, "max_ms": 17, "p95_ms": 17} for k in stages},
    }


def sample():
    ids = {key: uid() for key in ("thread", "correlation", "request", "result", "ticket")}
    row = dict(
        **ids,
        admitted=True,
        ordinal=1,
        status="succeeded",
        http=202,
        issued=1,
        sameRequest=True,
        streams=1,
        issued_ms=20,
        admission_ms=25,
        first_ms=230,
        response_ms=310,
        complete_ms=330,
        render_ms=20,
        awaited_ms=370,
    )
    record = dict(
        **ids,
        op=uid(),
        owner="40000000-0000-4000-8000-000000000001",
        terminal=1,
        version=1,
        attempt=1,
        expected=0,
        witness=True,
        dispatch_seen=True,
        scoped=True,
        idempotent=True,
        cohort=None,
        effect="succeeded",
        status="succeeded",
        queue_ms=110,
        service_ms=90,
        transports=[],
    )
    return row, record


def verify(audit, row, control, case="T1", worker=None):
    wave = audit.offered(case, [row], 385)
    match = audit.attach(wave, [row], {control["correlation"]: control})
    audit.verify(
        case,
        row,
        wave["positions"][0],
        match[1],
        observer(API),
        observer(WORKER) if worker is None else worker,
        wall_ms=wave["wall_ms"],
    )
    return wave


class Profiles(unittest.TestCase):
    def test_scoped_receipts_and_no_raw_identifiers(self):
        audit = Audit(1)
        row, record = sample()
        wave = verify(audit, row, record)
        for field in ("request", "correlation", "ticket", "owner", "result", "op", "thread"):
            self.assertNotIn(record[field], json.dumps(wave))
        self.assertNotEqual(audit.tag(row["ticket"]), Audit(1).tag(row["ticket"]))
        self.assertEqual(distribution(wave["positions"])["warehouse_ms"]["p95_ms"], 17)
        with self.assertRaisesRegex(RuntimeError, "unique lifecycle"):
            verify(audit, row, record)

    def test_denied_or_wrong_receipt_or_clock(self):
        row, record = sample()
        for field, value in (
            ("owner", uid()),
            ("ticket", uid()),
            ("witness", False),
            ("dispatch_seen", False),
            ("result", uid()),
            ("terminal", 2),
            ("scoped", False),
            ("queue_ms", None),
            ("idempotent", False),
            ("expected", 1),
            ("attempt", 2),
            ("transports", [{"status": "answered"}]),
        ):
            with self.subTest(field=field), self.assertRaises(RuntimeError):
                verify(Audit(1), row, dict(record, **{field: value}))
        for field, value in (
            ("issued", 2),
            ("admitted", False),
            ("sameRequest", False),
            ("http", 403),
            ("first_ms", False),
            ("complete_ms", 110),
            ("render_ms", -1),
            ("response_ms", None),
        ):
            with self.subTest(field=field), self.assertRaises(RuntimeError):
                verify(Audit(1), dict(row, **{field: value}), record)

    def test_ledger_reconciles_lost_ack_without_awarding_success(self):
        audit = Audit(1)
        row, record = sample()
        lost = dict(
            row,
            admitted=False,
            http=None,
            status="timeout",
            ticket=None,
            correlation=None,
            result=None,
            complete_ms=None,
            response_ms=None,
            render_ms=None,
            awaited_ms=30000,
        )
        wave = audit.offered("T1", [lost], 30000)
        self.assertEqual(audit.attach(wave, [lost], {record["correlation"]: record}), {1: record})
        s = summary(1, [wave])["simple"]
        self.assertEqual(
            [s[k] for k in ("acknowledged", "admitted", "settled", "verified", "timeouts", "omitted")],
            [0, 1, 1, 0, 1, 1],
        )
        self.assertEqual(s["decision"], "hold")
        self.assertEqual(s["unsuccessful_wait_ms"]["p95_ms"], 30000)
        self.assertFalse(s["timings"])
        wrong = dict(record, request=uid())
        with self.assertRaisesRegex(RuntimeError, "foreign"):
            audit.attach(wave, [lost], {wrong["correlation"]: wrong})

    def test_missing_or_duplicated_observation(self):
        row, record = sample()
        for change in (
            {"dropped": 1},
            {"selected": 0},
            {"http": {"createTurn.2xx": 1}},
            {"timings": {}},
            {"outcomes": {"error": 1}},
        ):
            with self.subTest(change=change), self.assertRaises(RuntimeError):
                verify(Audit(1), row, record, worker=observer(WORKER) | change)
        duplicate = observer(WORKER)
        duplicate["timings"]["queue"]["samples"] = 2
        with self.assertRaisesRegex(RuntimeError, "one span"):
            verify(Audit(1), row, record, worker=duplicate)

    def test_retained_and_simulated_cannot_be_replaced_by_fresh_or_failed(self):
        for change in (True, False):
            audit = Audit(1)
            row, control = sample()
            audit.threads[1] = row["thread"]
            audit.cohorts[1] = uid()
            control.update(version=4, expected=3, cohort=uid() if change else audit.cohorts[1])
            if change:
                with self.assertRaisesRegex(RuntimeError, "frozen cohort"):
                    verify(audit, row, control, "T4")
            else:
                verify(audit, row, control, "T4")
        audit = Audit(1)
        row, control = sample()
        audit.threads[1] = row["thread"]
        runtime = uid()
        control.update(
            version=2,
            expected=1,
            transports=[
                {
                    "n": 1,
                    "call": "health",
                    "bound": True,
                    "status": "probe",
                    "runtime": runtime,
                    "elapsed_ms": None,
                },
                {
                    "n": 2,
                    "call": "analysis",
                    "bound": True,
                    "status": "answered",
                    "runtime": runtime,
                    "elapsed_ms": 13,
                },
            ],
        )
        for change in (
            {"status": "unknown"},
            {"bound": False},
            {"n": 3},
            {"runtime": uid()},
            {"elapsed_ms": None},
        ):
            failure = deepcopy(control)
            failure["transports"][1].update(change)
            with self.subTest(change=change), self.assertRaises(RuntimeError):
                verify(deepcopy(audit), row, failure, "simulation", observer(WORKER | MOCK))
        ok = verify(audit, row, control, "simulation", observer(WORKER | MOCK))
        self.assertEqual(distribution(ok["positions"])["generation_ms"]["max_ms"], 13)

    def test_nearest_rank_strict_gates_and_omitted_rows(self):
        wave = verify(Audit(1), *sample())
        rows = [dict(deepcopy(wave["positions"][0]), position=i % 10 + 1) for i in range(20)]
        wave["wall_ms"] = 20000

        def finish(row, elapsed):
            row.update(complete_ms=elapsed, awaited_ms=elapsed, render_ms=elapsed - row["response_ms"])

        finish(rows[-1], 20000)

        def result(healthy=True, second="exclude"):
            return summary(
                10,
                [dict(wave, positions=rows[:10]), dict(wave, case=second, positions=rows[10:])],
                healthy=healthy,
            )["simple"]

        self.assertEqual(result()["decision"], "below")
        self.assertEqual(result(False)["decision"], "hold")
        self.assertEqual(result(second="T1")["decision"], "hold")
        self.assertEqual(result(second="T1")["omitted"], 10)
        finish(rows[-2], 5000)
        self.assertEqual(result()["decision"], "breach")
        rows[0]["awaited_ms"] = 20001
        self.assertEqual(result()["decision"], "hold")
        rows[0]["awaited_ms"] = 370
        rows.pop()
        self.assertEqual(result()["decision"], "hold")

    def test_offered_wait_must_fit_the_host_wave(self):
        for duration in (500, 501):
            row, record = sample()
            row["awaited_ms"] = duration
            audit = Audit(1)
            wave = audit.offered("T1", [row], 500)
            cid = record["correlation"]
            match = audit.attach(wave, [row], {cid: record})
            args = wave, [row], match, {cid: observer(API)}, {cid: observer(WORKER)}
            if duration == 500:
                audit.verify_wave(*args)
                self.assertTrue(wave["positions"][0]["verified"])
            else:
                with self.assertRaisesRegex(RuntimeError, "browser clocks"):
                    audit.verify_wave(*args)
                held = wave["positions"][0]
                self.assertTrue(held["admitted"])
                self.assertFalse(held.get("verified"))
                self.assertEqual(held["awaited_ms"], 501)
                self.assertEqual(
                    summary(1, [wave], healthy=False)["simple"]["unsuccessful_wait_ms"]["max_ms"], 501
                )

    def test_failure_does_not_hide_following_sibling(self):
        a, b = sample()
        c, d = sample()
        a.update(status="timeout", awaited_ms=60000)
        c["ordinal"] = 2
        d["owner"] = "40000000-0000-4000-8000-000000000002"
        audit = Audit(2)
        wave = audit.offered("T1", [a, c], 60010)
        matched = audit.attach(wave, [a, c], {r["correlation"]: r for r in (b, d)})
        with self.assertRaisesRegex(RuntimeError, "browser success"):
            audit.verify_wave(
                wave,
                [a, c],
                matched,
                {r["correlation"]: observer(API) for r in (b, d)},
                {r["correlation"]: observer(WORKER) for r in (b, d)},
            )
        item = summary(2, [wave], healthy=False)["simple"]
        self.assertEqual(
            (item["decision"], item["verified"], item["errors"], item["timeouts"]), ("hold", 1, 1, 1)
        )
        self.assertEqual(item["unsuccessful_wait_ms"]["p95_ms"], 60000)


class Safeguards(unittest.TestCase):
    def test_capped_lookup(self):
        for values in ([None, "bad"], [uid()] * 2, [uid() for _ in range(21)], ["z" * 36]):
            with self.assertRaises(RuntimeError):
                array(values)
        with self.assertRaises(RuntimeError):
            index(b'{"id":1}\n{"id":1}', "id")
        with self.assertRaises(RuntimeError):
            lookup(None, "control", "SELECT 1", keys=["\\quit"])

    def test_stop_on_pressure_or_counter_reset(self):
        baseline = {"free_percent": 60, "free_disk_mib": 65536, "swap_mib": 1}
        safe(baseline, baseline)
        for change in ({"free_percent": 17}, {"free_disk_mib": 20479}, {"swap_mib": 130}):
            with self.assertRaisesRegex(RuntimeError, "host reserve"):
                safe(baseline | change, baseline)
        with self.assertRaisesRegex(RuntimeError, "uninterrupted"):
            pg_delta({"commits": 1}, {"commits": 0})
        initial = {
            role: {"at_ns": 1000, "cpu_us": 200, "limit": 1000, "peak": 100, "swap": 0, "memory": 98}
            for role in ROLES
        }
        later = {k: dict(v, at_ns=1001000, cpu_us=700) for k, v in initial.items()}
        self.assertEqual(usage(initial, later)["api"]["cpu_millicores"], 500)
        with self.assertRaisesRegex(RuntimeError, "continuity"):
            usage(later, initial)
