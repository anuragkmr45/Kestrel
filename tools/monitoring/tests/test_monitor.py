import fcntl
import json
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from unittest.mock import patch

import monitor
import peer_status
from dependency_tracker import (
    case_pins,
    cases,
    claims,
    counts,
    critical_effects,
    freshness,
    inventory,
    released,
    resolve,
    reviewed_signs,
)
from monitor import pending_shared, save
from peer_status import owned_runs, synchronize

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

    def test_shared_wait_escalates_even_without_an_active_assignment(self):
        for state in ("blocked", "waiting", "partial", "working"):
            tasks = {"B": {"owners": ["mac", "gpu"], "state": state}}
            self.assertEqual(freshness(3600, True, pending_shared(tasks), False), "investigate handoffs")

    def test_verified_future_or_single_machine_work_does_not_trigger_handoff(self):
        self.assertFalse(pending_shared(self.tasks()))
        self.assertFalse(pending_shared({"B": {"owners": ["mac", "gpu"], "state": "future"}}))
        self.assertFalse(pending_shared({"A": {"owners": ["mac"], "state": "blocked"}}))

    def test_overlapping_monitor_leaves_existing_writer_in_control(self):
        with (
            TemporaryDirectory() as tmp,
            patch.object(monitor, "OUT", Path(tmp)),
            (Path(tmp) / "run.lock").open("a") as lock,
        ):
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with patch.object(monitor, "report") as report, patch("builtins.print") as message:
                monitor.main()
                message.assert_called_once()
                report.assert_not_called()
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ["run.lock"])

    def test_cross_review_is_read_only_and_exact(self):
        raw = "case_id,run_id,release_id,fixture_revision,role_class,model_revision,tokenizer_revision,template_revision,policy_revision,catalogue_revision,workflow_revision,schema_revision,workload_class,route,expected_result_ref,observed_result_ref,state_matched,state_total,complete_evidence,unexpected_effects,queue_ms,model_ms,warehouse_ms,render_ms,elapsed_ms,redacted_trace_ref,verdict,reviewer,decision_expiry_utc\nK06,win-pg-source-01,,0.3,synthetic,,,,,,1,1,development,git cat-file blob 8ffd77c:apps/migrate.py and referenced files,MAC-K06-DOCKER-001,parallel/gpu/handoffs/review.md,,,,0,,,,,,,PASS independent source review only. Mac supplies runtime evidence,,\n"
        rows = {"K06": {"owners": ("mac",)}}
        self.assertEqual(owned_runs("gpu", rows, raw), {})
        for changed in (raw.replace("independent", "modified"), raw.replace("K06", "K07")):
            with self.assertRaises(ValueError):
                owned_runs("gpu", rows, changed)

    def test_gpu_binding_review_never_grants_mac_decision_credit(self):
        raw = (
            "case_id,run_id,release_id,fixture_revision,role_class,model_revision,tokenizer_revision,template_revision,policy_revision,catalogue_revision,workflow_revision,schema_revision,workload_class,route,expected_result_ref,observed_result_ref,state_matched,state_total,complete_evidence,unexpected_effects,queue_ms,model_ms,warehouse_ms,render_ms,elapsed_ms,redacted_trace_ref,verdict,reviewer,decision_expiry_utc\n"
            'R15,win-binding-01,,0.3,synthetic,,,,,,1,1,development,Windows review of MAC-R15-001 with synthetic placement only,count complete gateway and worker pairs across overlapping domains,"8 app and 2 serving roles, 0 pairs after inference-host loss. Two-pair case left 1 of each role and 0 bindings on shared loss",,,,0,,,,,,,PASS structural control. Q7 open,,\n'
        )
        rows = {"R15": {"owners": ("mac",)}}
        self.assertEqual(owned_runs("gpu", rows, raw), {})
        with self.assertRaises(ValueError):
            owned_runs("gpu", rows, raw.replace("Q7 open", "Q7 closed"))

    def test_windows_interruption_preflights_supply_no_mac_credit(self):
        header = (
            (Path(__file__).resolve().parents[3] / "parallel/mac/cases.csv").read_text().splitlines()[0]
        )
        probe = 'K24,win-probe-order-01,f1dcd2b,0.3,synthetic,,,,,,1,1,development,MAC-K24-007 local mTLS with isolated CPU worker and independently observed pipe command,"One drained probe before claim, exact dual record confirmation, one dispatch, no implicit replacement","GPU-K24-008. Early POST, stale ack, changed and repeated claim held. One interrupted child retired and replacement could not generate",,,,0,,,,,,,PASS local sequence only,,'
        sdk = 'K24,win-interrupt-sdk-01,a6712b3,0.3,synthetic,,,,,,1,1,development,Pinned offline SDK plus separate synthetic pipe behind local mutual TLS,"Only a nonterminal in-flight command can be interrupted, no answer, bounded K24 frames and one replacement health","GPU-K24-010. One SDK abort. Cancelled execution after a matching health. Changed claims, ordinary answer and stale time held. No live retirement",,,,0,,,,,,,PASS controls only,,'
        store = 'K24,win-trial-store-01,aa3fe29,0.3,synthetic,,,,,,1,1,development,Disposable protected model enrollment tests,"Never select another task\'s authority or reuse active, pending or retired keys","K24 and K25 separated. Prior material preserved. Enabled, partially retired and repeated identities rejected",,,,0,,,,,,,PASS isolated checks only,,'
        rows = {"K24": {"owners": ("mac",)}}

        def report(*records):
            return "\n".join((header, *records))

        self.assertEqual(owned_runs("gpu", rows, report(probe, sdk, store)), {})
        for altered in (
            report(probe, sdk),
            report(sdk, store),
            report(sdk, probe, store),
            report(probe, sdk.replace("controls only", "live settlement"), store),
            report(probe, sdk, store.replace("isolated checks", "verification")),
            report(probe, sdk, store, store.replace("store-01", "store-02")),
        ):
            with self.assertRaises(ValueError):
                owned_runs("gpu", rows, altered)
        with self.assertRaises(ValueError):
            claims('{"K24":{"state":"verified","note":"unsupported"}}', rows, "gpu")

    def test_reviewed_cache_advances_only_on_the_same_history(self):
        old = {"sha": "old"}
        new = {"sha": "new"}
        with patch.object(monitor, "git", return_value="old"):
            self.assertEqual(monitor.reviewed_cache(old, new), new)
            self.assertEqual(monitor.reviewed_cache(new, old), new)
        with (
            patch.object(monitor, "git", return_value="other"),
            self.assertRaisesRegex(ValueError, "diverged"),
        ):
            monitor.reviewed_cache(old, new)

    def test_mac_model_receipts_never_grant_windows_credit(self):
        # Read the two original redacted records, including the pre-turn hold.
        # The complete ordered pair must match the independent review.
        log = Path(__file__).resolve().parents[3] / "parallel/mac/cases.csv"
        header, *entries = log.read_text().splitlines()
        hold, completed = (row for row in entries if row.startswith("K21,"))
        rows = {"K21": {"owners": ("gpu",)}}
        raw = f"{header}\n{hold}\n{completed}"
        self.assertEqual(owned_runs("mac", rows, raw), {})
        self.assertEqual(critical_effects(raw), set())
        for altered in (
            f"{header}\n{completed}",
            f"{header}\n{completed}\n{hold}",
            raw.replace("HOLD", "PASS"),
            raw.replace("180.", "181."),
            raw.replace("K21,", "K26,"),
            raw + "\n" + completed.replace("mac-model-turn-01", "mac-model-turn-02"),
        ):
            with self.assertRaises(ValueError):
                owned_runs("mac", rows, altered)
        with self.assertRaises(ValueError):
            claims('{"K21":{"state":"verified","note":"client only"}}', rows, "mac")

    def test_stale(self):
        self.assertEqual(freshness(1799, True, False, False), "recent")
        self.assertEqual(freshness(1800, True, False, False), "stale")
        self.assertEqual(freshness(3600, True, True, False), "investigate handoffs")
        self.assertIn("verify activity", freshness(5400, True, True, True))

    def test_reviewed_interactive_evidence_does_not_enter_pilot_accounting(self):
        raw = (Path(__file__).resolve().parents[3] / "parallel/mac/cases.csv").read_text()
        header, *records = raw.splitlines()
        record = next(row for row in records if row.startswith("I03,"))
        isolated = header + "\n" + record + "\n"
        self.assertEqual(owned_runs("mac", {}, isolated), {})
        for altered in (
            isolated.replace("I03,", "I04,"),
            isolated.replace("jan1-fourth-review", "jan1-unreviewed"),
            isolated.replace("Fresh live commissioning pending.", "Live verified."),
        ):
            with self.subTest(altered=altered[-90:]), self.assertRaises(ValueError):
                owned_runs("mac", {}, altered)
        with self.assertRaises(ValueError):
            owned_runs("gpu", {}, isolated)

    def test_interactive_incident_remains_visible_without_pilot_credit(self):
        raw = "case_id,run_id,verdict,unexpected_effects,expected_result_ref,observed_result_ref\nI03,isolated,PASS,1,a,b\n"
        self.assertEqual(critical_effects(raw), {("I03", "isolated")})
        with self.assertRaises(ValueError):
            owned_runs("mac", {}, raw)

    def test_separate_review_rejects_incidents_and_changed_history(self):
        raw = (Path(__file__).resolve().parents[3] / "parallel/mac/cases.csv").read_text()
        header, *records = raw.splitlines()
        record = next(row for row in records if row.startswith("I03,"))
        isolated = header + "\n" + record + "\n"
        extra = record.replace("jan1-fourth-review", "unreviewed-run")
        for altered in (
            isolated.replace(",0,,,,,,,PASS isolated review", ",1,,,,,,,PASS isolated review"),
            isolated.replace("PASS isolated review", "FAIL isolated review"),
            header + "\n" + extra + "\n" + record + "\n",
            isolated + extra + "\n",
            isolated + record + "\n",
        ):
            self.assertNotEqual(altered, isolated)
            with self.subTest(altered=altered[-90:]), self.assertRaises(ValueError):
                owned_runs("mac", {}, altered)

    def test_atomic(self):
        with TemporaryDirectory() as d:
            p = Path(d) / "status"
            save(p, "{}")
            save(p, '{"verified":1}')
            self.assertEqual(json.loads(p.read_text())["verified"], 1)


class ReviewIntegrity(unittest.TestCase):
    def setUp(self):
        self.raw = (
            "case_id,run_id,verdict,unexpected_effects,expected_result_ref,observed_result_ref\n"
            "B,starter,PASS,0,original,receipt\n"
            "B,pair,PASS,0,expected,observed\n"
        )
        self.sign = {"B": {"mac": "pair", "gpu": "pair", "joint": "abc parallel/mac/handoffs/B.md"}}
        self.pinned = {
            h: {
                "case_pins": case_pins(self.raw),
                "runs": cases(self.raw),
                "states": {"B": "verified"},
                "handoffs": ["100644 blob original\tparallel/mac/handoffs/B.md"],
            }
            for h in ("mac", "gpu")
        }
        self.live = deepcopy(self.pinned)

    def test_reused_pass_id_cannot_hide_edited_evidence(self):
        for h in self.live:
            for field in ("observed", "expected", "receipt"):
                with self.subTest(host=h, field=field):
                    current = deepcopy(self.live)
                    header, rows = self.raw.split("\n", 1)
                    changed = header + "\n" + rows.replace(field, "changed")
                    self.assertEqual(cases(changed), current[h]["runs"])
                    current[h]["case_pins"] = case_pins(changed)
                    self.assertNotIn(h, reviewed_signs(self.sign, self.pinned, current)["B"])

    def test_joint_file_must_be_present_and_unchanged(self):
        for files in ([], ["100644 blob changed\tparallel/mac/handoffs/B.md"]):
            self.live["mac"]["handoffs"] = files
            self.assertNotIn("joint", reviewed_signs(self.sign, self.pinned, self.live)["B"])

    def test_unrelated_cases_preserve_review(self):
        self.live["gpu"]["case_pins"] = case_pins(self.raw + "C,new,PASS,0,other,source\n")
        self.assertEqual(reviewed_signs(self.sign, self.pinned, self.live), self.sign)

    def test_rejected_malformed_rows(self):
        for raw in ("case_id,case_id\nB,B\n", self.raw + "D,incomplete\n", self.raw + "D,x,y,z,s,t,u\n"):
            with self.assertRaises(ValueError):
                case_pins(raw)

    def test_pin_without_success_does_not_release(self):
        self.pinned["mac"]["states"]["B"] = "working"
        self.assertNotIn("mac", reviewed_signs(self.sign, self.pinned, self.live)["B"])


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


class IntegratedOwnership(unittest.TestCase):
    def test_only_exact_bilateral_integration_changes_the_ownership_base(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)

            def run(*args):
                return subprocess.run(
                    ["git", *args], cwd=root, check=True, capture_output=True, text=True
                ).stdout.strip()

            run("init", "-q")
            run("config", "user.name", "Synthetic test")
            run("config", "user.email", "test@example.invalid")
            (root / "baseline").write_text("synthetic\n")
            run("add", ".")
            run("commit", "-qm", "baseline")
            baseline = run("rev-parse", "HEAD")
            (root / "src").mkdir()
            (root / "src/app.py").write_text("approved integration\n")
            run("add", ".")
            run("commit", "-qm", "approved integration")
            integrated = run("rev-parse", "HEAD")
            with patch.object(peer_status, "INTEGRATED_BASELINE", integrated):
                self.assertEqual(
                    peer_status.ownership_base(integrated, integrated, baseline, run), integrated
                )
                self.assertEqual(
                    peer_status.ownership_base(baseline, integrated, baseline, run), baseline
                )
                self.assertEqual(
                    peer_status.ownership_base(integrated, baseline, baseline, run), baseline
                )
                (root / "src/app.py").write_text("later unreviewed change\n")
                run("add", ".")
                run("commit", "-qm", "later peer edit")
                changed = run("rev-parse", "HEAD")
                selected = peer_status.ownership_base(changed, changed, baseline, run)
                self.assertEqual(selected, integrated)
                self.assertEqual(run("diff", "--name-only", selected, changed), "src/app.py")
