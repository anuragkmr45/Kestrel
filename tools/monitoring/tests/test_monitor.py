import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dependency_tracker import (
    cases,
    claims,
    counts,
    critical_effects,
    freshness,
    inventory,
    released,
    resolve,
)
from monitor import save
from peer_status import synchronize

PLAN = "ID,Machine,Phase,Depends_on,Task,Done_when\nA,Mac,0,,setup,gate\nB,Both,1,A,pair,gate\nC,GPU host,2,B,test,gate\n"


class Accounting(unittest.TestCase):
    def setUp(self):
        self.rows = inventory(PLAN)
        self.states = {"mac": {"A": "verified", "B": "verified"}, "gpu": {"B": "verified"}}
        self.runs = {"mac": {"A": ("a", True), "B": ("b", True)}, "gpu": {"B": ("x", True)}}
        self.review = {"A": {"mac": "a"}, "B": {"mac": "b", "gpu": "x", "joint": "report"}}

    def tasks(self, approval=True):
        return resolve(self.rows, self.states, self.runs, self.review, self.rows if approval else (), {})

    def test_empty(self):
        self.states["gpu"] = claims("{}", self.rows, "gpu")
        self.assertEqual(self.tasks()["B"]["state"], "partial")

    def test_release(self):
        self.review["B"].pop("joint")
        old = self.tasks()
        self.assertEqual(old["B"]["state"], "partial")
        self.review["B"]["joint"] = "receipt"
        self.assertEqual(released(old, self.tasks()), ["C"])

    def test_failed_run_overrides_verified(self):
        self.runs["gpu"]["B"] = ("x", False)
        self.assertEqual(self.tasks()["B"]["state"], "blocked")
        self.assertEqual(self.tasks()["C"]["state"], "waiting")

    def test_percentage(self):
        self.assertEqual(counts(self.tasks().values())["percent"], 66.67)
        self.assertIsNone(counts([])["percent"])

    def test_no_approval(self):
        self.assertEqual(counts(self.tasks(False).values())["verified"], 0)

    def test_record_omitted(self):
        self.runs["gpu"].clear()
        self.assertEqual(self.tasks()["B"]["state"], "partial")

    def test_validation(self):
        for raw in [
            "[]",
            "null",
            "bad",
            '{"B":1,"B":2}',
            '{"B":{"state":"pass"}}',
            '{"A":{"state":"verified","note":"wrong host"}}',
        ]:
            with self.subTest(raw=raw), self.assertRaises((ValueError, TypeError)):
                claims(raw, self.rows, "gpu")

    def test_effect_does_not_disappear_after_success(self):
        raw = "case_id,run_id,unexpected_effects\nB,problem,1\nB,rerun,0\n"
        self.assertEqual(critical_effects(raw), {("B", "problem")})

    def test_parent_approval_invalidates_host_credit(self):
        self.assertEqual(self.tasks(False)["B"]["accepted"], [])

    def test_duplicate_case(self):
        header = "case_id,run_id,verdict,unexpected_effects,expected_result_ref,observed_result_ref\n"
        with self.assertRaises(ValueError):
            cases(header + "A,x,PASS,0,a,b\n" * 2)

    def test_verdict_sentence_boundary(self):
        header = "case_id,run_id,verdict,unexpected_effects,expected_result_ref,observed_result_ref\n"
        for verdict, good in [("PASS. Verified", True), ("PASSING", False), ("PASS.FAIL", False)]:
            self.assertEqual(cases(header + f"A,x,{verdict},0,a,b\n")["A"], ("x", good))

    def test_missing_dependency(self):
        with self.assertRaises(ValueError):
            inventory(PLAN.replace(",B,test", ",X,test"))

    def test_cycle(self):
        with self.assertRaises(ValueError):
            inventory(PLAN.replace("0,,", "0,C,"))

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            inventory(PLAN.replace("C,GPU", "B,GPU"))

    def test_stale(self):
        self.assertEqual(freshness(1799, True, False, False), "recent")
        self.assertEqual(freshness(1800, True, False, False), "stale")
        self.assertEqual(freshness(3600, True, True, False), "investigate handoffs")
        self.assertIn("verify activity", freshness(5400, True, True, True))

    def test_atomic(self):
        with TemporaryDirectory() as d:
            p = Path(d) / "status"
            save(p, "{}")
            save(p, '{"verified":1}')
            self.assertEqual(json.loads(p.read_text())["verified"], 1)


class Network(unittest.TestCase):
    def sync(self, fail="", paths="", states=None):
        prior = {"sha": "old", "states": {"B": "verified"}}

        def run(command, *args):
            if command == fail:
                raise OSError
            return {
                "remote": "kestrel-gpu:Kestrel",
                "ls-remote": "new refs/heads/dev/gpu",
                "rev-parse": "new",
                "diff": paths,
            }.get(command, "")

        return synchronize(
            prior,
            {"peer": "old", "base": "base"},
            {},
            run,
            lambda *a: {"sha": "new", "states": prior["states"] if states is None else states},
        )

    def test_ssh(self):
        d, error = self.sync("ls-remote")
        self.assertEqual(error, "connection")
        self.assertEqual(d["states"]["B"], "verified")
        self.assertEqual(freshness(1, not error, False, False), "stale")

    def test_failed_fetch(self):
        d, error = self.sync("fetch")
        self.assertEqual((d["sha"], error), ("old", "fetch"))

    def test_bad_paths(self):
        self.assertEqual(self.sync(paths="src/kestrel/a.py")[0]["sha"], "old")

    def test_empty_after_success(self):
        self.assertEqual(self.sync(states={})[0]["sha"], "old")

    def test_handoff_data_only(self):
        d, error = self.sync(paths="parallel/gpu/handoffs/never-execute.sh")
        self.assertFalse(error)
        self.assertEqual(d["sha"], "new")
