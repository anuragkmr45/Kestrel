"""No network, real worktree changes or peer code in these checks."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from deploy.windows import coordination as sync
from deploy.windows import pilot_gates


def row(name, owner, requires=""):
    return {"ID": name, "Machine": owner, "Depends_on": requires, "Task": name}


PLAN = [row("K03", "Both"), row("K05", "Mac"), row("K12", "Both", "K03 K05"),
        row("K19", "GPU host", "K12")]
TASKS = sync.check_plan(PLAN)
VERIFIED = {"state": "verified", "note": "synthetic evidence"}


class Metadata(unittest.TestCase):
    def test_empty_new_updated_acknowledged(self):
        self.assertEqual(sync.classify({}, {}), {})
        inbox = {"K03.md": "a", "R03.md": "b", "sub/K12.md": "c"}
        index = {"K03.md": {"blob": "a", "status": "COMPLETED"},
                 "R03.md": {"blob": "old", "status": "ACKNOWLEDGED"}}
        self.assertEqual(sync.classify(inbox, index),
                         {"K03.md": "COMPLETED", "R03.md": "updated", "sub/K12.md": "new"})

    def test_duplicate_records_and_bad_json(self):
        for raw in (b"{", b"\xff", b"[]", b'{"K03":{},"K03":{}}',
                    b'{"K03":{"state":"verified","state":"blocked"}}', b"x" * (sync.LIMIT + 1)):
            with self.assertRaises(sync.Invalid):
                sync.document(raw)

    def test_bad_status_and_ownership(self):
        for name, item in (("K03", None), ("K05", VERIFIED), ("K99", VERIFIED),
                           ("K03", VERIFIED | {"note": "\n"}), ("K03", VERIFIED | {"state": "passed"}),
                           ("K03", VERIFIED | {"raw": "unexpected"})):
            with self.assertRaises(sync.Invalid):
                sync.states({name: item}, "gpu", TASKS)

    def test_missing_dependency_cycle_and_duplicate_task(self):
        for extra in (row("K22", "Both", "R09"), row("K22", "Both", "K22"), row("K03", "Mac")):
            with self.assertRaises(sync.Invalid):
                sync.check_plan(PLAN + [extra])

    def test_incomplete_shared_task_never_releases_successor(self):
        gpu = {"K03": VERIFIED, "K12": VERIFIED}
        mac = {"K03": VERIFIED, "K05": VERIFIED}
        self.assertEqual(sync.eligible(PLAN, gpu, mac), {"K12": "WAIT peer", "K19": "WAIT K12"})
        self.assertEqual(sync.eligible(PLAN, gpu, mac | {"K12": VERIFIED}), {"K19": "READY"})

    def test_dependency_changes_respect_shared_and_indirect_gates(self):
        gpu = {"K03": VERIFIED, "K12": VERIFIED}
        mac = {"K03": VERIFIED, "K12": VERIFIED}
        before = sync.missing_dependencies(sync.eligible(PLAN, gpu, mac))
        self.assertEqual(before, {"K12": ["K05"], "K19": ["K12"]})
        after = sync.missing_dependencies(sync.eligible(PLAN, gpu, mac | {"K05": VERIFIED}))
        self.assertEqual(sync.changes(before, after), before)
        self.assertEqual(sync.changes(after, before), {})
        self.assertEqual(sync.missing_dependencies({"K12": "WAIT peer"}), {})
        for label in ("WAIT", "WAIT K0", "UNKNOWN", "WAIT peer K03"):
            with self.assertRaisesRegex(sync.Invalid, "unexpected_queue_result"):
                sync.missing_dependencies({"K12": label})

    def test_metadata_cannot_inject_commands_or_status_notes(self):
        for name in ("../x", "-x", "/root", "x\n.md", r"..\x", "a;cmd", "a:secret"):
            self.assertFalse(sync.valid_name(name))
        data = {"K05": VERIFIED | {"note": "untrusted synthetic marker"}}
        self.assertEqual(sync.states(data, "mac", TASKS), {"K05": "verified"})

    def test_ssh_timeout_safe_error_and_arguments(self):
        with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("marker", 1)) as call:
            with self.assertRaisesRegex(sync.Invalid, "^peer_unavailable$"):
                sync.git("ls-remote", "mac", sync.SOURCE, network=True)
        self.assertEqual(call.call_args.kwargs["stdin"], subprocess.DEVNULL)
        self.assertIn("StrictHostKeyChecking=yes", call.call_args.kwargs["env"]["GIT_SSH_COMMAND"])

    def test_remote_and_branch_mismatch_fail_before_network(self):
        with patch.object(sync, "git", return_value=b"main\n") as git:
            with self.assertRaisesRegex(sync.Invalid, "wrong_branch"):
                sync.check()
            self.assertEqual(git.call_count, 1)
        with patch.object(sync, "git", return_value=b"https://example.invalid/Kestrel") as git:
            with self.assertRaisesRegex(sync.Invalid, "unexpected_remote"):
                sync.remote_tip("a" * 40)
            self.assertEqual(git.call_count, 1)

    def test_only_fetch_objects_before_validating_ancestry(self):
        head = "b" * 40
        with patch.object(sync, "git", side_effect=[
                b"kestrel-mac:/mock/Kestrel", (head + "\t" + sync.SOURCE).encode(),
                b"", sync.Invalid("git_check_failed")]) as git:
            with self.assertRaises(sync.Invalid):
                sync.remote_tip("a" * 40)
        commands = [call.args for call in git.call_args_list]
        self.assertEqual(commands[-1], ("merge-base", "--is-ancestor", "a" * 40, head))
        self.assertIn("--no-tags", commands[2])
        self.assertIn("--refmap=", commands[2])
        self.assertNotIn(sync.PEER, commands[2])

    def test_inherited_git_redirect_is_rejected(self):
        with patch.dict(os.environ, {"GIT_INDEX_FILE": "other-index"}):
            with self.assertRaisesRegex(sync.Invalid, "redirected_git"):
                sync.git("status")


@unittest.skipUnless(shutil.which("git"), "host Git required for disposable repository")
class LocalCheckout(unittest.TestCase):
    """Use the real Git object store and index in an isolated, synthetic checkout."""

    def setUp(self):
        self.enterContext(patch.dict(os.environ, {key: value for key, value in os.environ.items()
                                                if not key.startswith("GIT_")}, clear=True))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(sync, "ROOT", self.root))
        self.git("init", "-q", "-b", "dev/gpu")
        self.write(".gitignore", ".private/\n")
        self.write("planning/Backlog.csv", "ID,Phase,Machine,Depends_on,Task\n"
                   "K03,0,Both,,inventory\nK05,0,Mac,,bootstrap\nK12,1,Both,K03 K05,offline\n")
        self.write("parallel/gpu/status.json", json.dumps({"K03": VERIFIED}))
        self.write("parallel/gpu/handoffs/index.json", "{}")
        self.git("add", "--", ".gitignore", "planning/Backlog.csv", "parallel/gpu/status.json",
                 "parallel/gpu/handoffs/index.json")
        self.git("commit", "-qm", "synthetic baseline")
        self.base = self.git("rev-parse", "HEAD")
        self.enterContext(patch.object(sync, "BASELINE", self.base))
        self.remote = self.enterContext(patch.object(sync, "remote_tip"))
        self.first = self.candidate(json.dumps({"K03": VERIFIED}))
        self.remote.return_value = self.first
        sync.check(self.first)

    def git(self, *args, raw=None):
        result = subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                                 "-c", "commit.gpgsign=false", *args], cwd=self.root, input=raw,
                                text=True, capture_output=True, check=True)
        return result.stdout.strip()

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data, encoding="utf-8")

    def candidate(self, raw, handoff=False, parent=None, decision=None):
        # No checkout of peer content. Build a separate tree through an isolated temporary index.
        index = self.root / ".git/peer-test-index"
        with patch.dict(os.environ, {"GIT_INDEX_FILE": str(index)}):
            self.git("read-tree", self.base)
            if raw is not None:
                blob = self.git("hash-object", "-w", "--stdin", raw=raw)
                self.git("update-index", "--add", "--cacheinfo", "100644", blob, "parallel/mac/status.json")
            if handoff:
                body = "untrusted marker" if handoff is True else handoff
                blob = self.git("hash-object", "-w", "--stdin", raw=body)
                self.git("update-index", "--add", "--cacheinfo", "100644", blob, sync.INBOX + "R03.md")
            if decision:
                blob = self.git("hash-object", "-w", "--stdin", raw=decision)
                self.git("update-index", "--add", "--cacheinfo", "100644", blob, "parallel/mac/decisions/D03.md")
            parent = parent or getattr(self, "first", self.base)
            return self.git("commit-tree", self.git("write-tree"), "-p", parent, "-m", "fixture")

    def receipt(self, tip, *, pin=None, blob=None, commit=True):
        record = {"task": "K03", "blob": blob or self.git("rev-parse", tip + ":" + sync.INBOX + "R03.md"),
                  "reviewed_commit": pin or tip, "response": "review.md", "status": "COMPLETED"}
        self.write("parallel/gpu/handoffs/review.md", "synthetic reply")
        self.write("parallel/gpu/handoffs/index.json", json.dumps({"R03.md": record}))
        if commit:
            self.git("add", "--", "parallel/gpu/handoffs/review.md", "parallel/gpu/handoffs/index.json")
            self.git("commit", "-qm", "synthetic receipt")

    def test_approved_integration_preserves_the_later_peer_ownership_boundary(self):
        self.write("deploy/windows/protected.py", "approved synthetic source\n")
        self.git("add", "deploy/windows/protected.py")
        self.git("commit", "-qm", "synthetic owner-approved integration")
        approved = self.git("rev-parse", "HEAD")
        with self.assertRaises(sync.Invalid):
            sync.check_peer_ownership(approved, approved)
        with patch.object(sync, "INTEGRATED_BASELINE", approved):
            sync.check_peer_ownership(approved, approved)
            # A local checkout which has not adopted the integration cannot trust it.
            with self.assertRaises(sync.Invalid):
                sync.check_peer_ownership(self.base, approved)
            self.write("deploy/windows/protected.py", "unreviewed later peer change\n")
            self.git("add", "deploy/windows/protected.py")
            self.git("commit", "-qm", "synthetic unreviewed peer delta")
            changed = self.git("rev-parse", "HEAD")
            with self.assertRaises(sync.Invalid):
                sync.check_peer_ownership(changed, changed)
            self.assertEqual(sync.BASELINE, self.base)

    def test_only_committed_responses_are_visible_to_peer(self):
        tip = self.candidate(json.dumps({"K03": VERIFIED, "K05": VERIFIED}), True)
        self.remote.return_value = tip
        self.receipt(tip, commit=False)
        report = sync.check(tip)
        self.assertEqual(report["needs_ack"], ["R03.md"])
        self.assertTrue(report["local_records_changed"])
        self.assertEqual(report["gpu_commit"], self.base)
        self.assertEqual(report["ready"], [])
        self.receipt(tip)
        report = sync.check()
        self.assertEqual(report["needs_ack"], [])
        self.assertEqual(report["unconfirmed_receipts"], [])
        self.assertEqual(report["gpu_commit"], self.git("rev-parse", "HEAD"))
        self.assertEqual(report["ready"], ["K12"])

    def test_receipt_requires_matching_blob_and_reachable_commit(self):
        raw = json.dumps({"K03": VERIFIED, "K05": VERIFIED})
        tip = self.candidate(raw, True)
        self.remote.return_value = tip
        sibling = self.candidate(json.dumps({"K03": VERIFIED}), True)
        for bad in (dict(pin=sibling), dict(pin=self.first), dict(blob="a" * 40)):
            with self.subTest(bad=bad):
                self.receipt(tip, **bad)
                report = sync.check(tip)
                self.assertEqual(report["unconfirmed_receipts"], ["R03.md"])
                self.assertEqual(report["needs_ack"], ["R03.md"])
                self.assertEqual(report["ready"], [])

    def test_new_blob_reopens_receipt_and_withdrawal_is_visible(self):
        raw = json.dumps({"K03": VERIFIED})
        tip = self.candidate(raw, True)
        self.remote.return_value = tip
        self.receipt(tip)
        sync.check(tip)
        revised = self.candidate(raw, "changed request", parent=tip)
        self.remote.return_value = revised
        report = sync.check(revised)
        self.assertEqual(report["handoffs"], {"R03.md": "updated"})
        self.assertEqual(report["unconfirmed_receipts"], [])
        self.remote.return_value = self.candidate(raw, parent=revised)
        self.assertEqual(sync.check()["withdrawn_since_review"], ["R03.md"])

    def test_offline_snapshot_older_than_receipt_is_preserved(self):
        tip = self.candidate(json.dumps({"K03": VERIFIED}), True)
        self.receipt(tip)
        report = sync.check(offline=True)
        self.assertEqual(report["peer"], self.first)
        self.assertEqual(report["unconfirmed_receipts"], ["R03.md"])
        self.assertTrue(report["stale"])
        self.assertEqual(sync.local_json(self.root / sync.CACHE)["reviewed"], self.first)

    def test_concurrent_local_commit_cannot_mark_mac_tip_reviewed(self):
        tip = self.candidate(json.dumps({"K03": VERIFIED, "K05": VERIFIED}))

        def new_result(old):
            self.write("parallel/gpu/plan.md", "a separate session committed")
            self.git("add", "--", "parallel/gpu/plan.md")
            self.git("commit", "-qm", "another local writer")
            return tip

        self.remote.side_effect = new_result
        with self.assertRaisesRegex(sync.Invalid, "local_commit_moved"):
            sync.check(tip)
        self.assertEqual(sync.local_json(self.root / sync.CACHE)["reviewed"], self.first)

    def test_concurrent_uncommitted_case_cannot_release_work(self):
        tip = self.candidate(json.dumps({"K03": VERIFIED, "K05": VERIFIED}))

        def new_result(old):
            self.write("parallel/gpu/cases.csv", "pending case")
            return tip

        self.remote.side_effect = new_result
        result = sync.check(tip)
        self.assertTrue(result["local_records_changed"])
        self.assertEqual(result["ready"], [])

    def test_valid_change_requires_review_and_releases_once(self):
        new = self.candidate(json.dumps({"K03": VERIFIED, "K05": VERIFIED}), handoff=True)
        self.remote.return_value = new
        result = sync.check()
        self.assertTrue(result["needs_review"])
        self.assertEqual(result["ready"], [])
        self.assertEqual(result["needs_ack"], ["R03.md"])
        self.assertNotIn("untrusted marker", json.dumps(result))
        with self.assertRaisesRegex(sync.Invalid, "review_requires"):
            sync.check(self.first)
        self.assertEqual(result["cleared_dependencies"], {})
        release = sync.check(new)
        self.assertEqual(release["released"], ["K12"])
        self.assertEqual(release["cleared_dependencies"], {"K12": ["K05"]})
        repeated = sync.check()
        self.assertEqual(repeated["released"], [])
        self.assertEqual(repeated["cleared_dependencies"], {})
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
        self.assertEqual(self.git("status", "--short"), "")

    def test_clear_and_reopen_edges_without_overriding_local_block(self):
        blocked = {"state": "blocked", "note": "operator approval required"}
        self.write("parallel/gpu/status.json", json.dumps({"K03": VERIFIED, "K12": blocked}))
        self.git("add", "--", "parallel/gpu/status.json")
        self.git("commit", "-qm", "operator hold")
        partial = self.candidate(json.dumps({"K03": blocked, "K05": VERIFIED}))
        self.remote.return_value = partial
        self.assertEqual(sync.check()["reopened_dependencies"], {})
        report = sync.check(partial)
        self.assertEqual(report["waiting_on"], {"K12": ["K03"]})
        self.assertEqual(report["cleared_dependencies"], {"K12": ["K05"]})
        self.assertEqual(report["reopened_dependencies"], {"K12": ["K03"]})
        self.assertEqual(report["waiting_for_mac"], ["K03"])
        self.assertEqual(report["ready"], [])
        final = self.candidate(json.dumps({"K03": VERIFIED, "K05": VERIFIED}), parent=partial)
        self.remote.return_value = final
        report = sync.check(final)
        self.assertEqual(report["cleared_dependencies"], {"K12": ["K03"]})
        self.assertEqual(report["blocked"], ["K12"])
        self.assertEqual(report["released"], [])
        self.assertEqual(report["ready"], [])
        self.assertEqual(report["waiting_on"], {})

    @patch.object(pilot_gates, "ACTIONS", ("K12",))
    def test_pilot_rejects_new_and_changed_prerequisites_before_review(self):
        # K12 is the small fixture's only Windows successor to Mac K05.
        verified = {"K03": VERIFIED, "K05": VERIFIED}
        tip = self.candidate(json.dumps(verified))
        self.remote.return_value = tip
        self.assertTrue(sync.check()["needs_review"])
        with self.assertRaisesRegex(sync.Invalid, "review_required"):
            pilot_gates.check("K12")
        sync.check(tip)
        self.assertEqual(pilot_gates.check("K12"), (self.base, tip))
        verified["K05"] = dict(VERIFIED, note="replaced evidence")
        revised = self.candidate(json.dumps(verified), parent=tip)
        self.remote.return_value = revised
        sync.check()
        with self.assertRaisesRegex(sync.Invalid, "review_required"):
            pilot_gates.check("K12")
        self.assertEqual(sync.local_json(self.root / sync.CACHE)["reviewed"], tip)

    @patch.object(pilot_gates, "ACTIONS", ("K12",))
    def test_pilot_preserves_review_for_unrelated_progress_but_honors_revocation(self):
        verified = {"K03": VERIFIED, "K05": VERIFIED}
        tip = self.candidate(json.dumps(verified))
        self.remote.return_value = tip
        sync.check(tip)
        unrelated = self.candidate(json.dumps(dict(verified, K12=VERIFIED)), parent=tip)
        self.remote.return_value = unrelated
        sync.check()
        self.assertEqual(pilot_gates.check("K12"), (self.base, tip))
        withdrawn = self.candidate(json.dumps({"K03": VERIFIED}), parent=unrelated)
        self.remote.return_value = withdrawn
        sync.check()
        with self.assertRaisesRegex(sync.Invalid, "waiting_for K05/mac"):
            pilot_gates.check("K12")

    @patch.object(pilot_gates, "ACTIONS", ("K12",))
    def test_pilot_requires_review_of_changed_decisions_and_a_valid_review_pin(self):
        raw = json.dumps({"K03": VERIFIED, "K05": VERIFIED})
        tip = self.candidate(raw)
        self.remote.return_value = tip
        sync.check(tip)
        update = self.candidate(raw, parent=tip, decision="new review needed")
        self.remote.return_value = update
        sync.check()
        with self.assertRaisesRegex(sync.Invalid, "review_required"):
            pilot_gates.check("K12")
        sync.check(update)
        self.assertEqual(pilot_gates.check("K12"), (self.base, update))
        self.write(sync.CACHE, '{"reviewed":"not-a-commit"}')
        with self.assertRaisesRegex(sync.Invalid, "review_required"):
            pilot_gates.check("K12")

    @patch.object(pilot_gates, "ACTIONS", ("K12",))
    def test_pilot_detects_changed_head_or_peer_during_gate(self):
        tip = self.candidate(json.dumps({"K03": VERIFIED, "K05": VERIFIED}))
        self.remote.return_value = tip
        sync.check(tip)
        with (patch.object(sync, "gpu_commit", side_effect=[self.base, "a" * 40]),
              self.assertRaisesRegex(sync.Invalid, "local_commit_moved")):
            pilot_gates.check("K12")
        moved = self.candidate(json.dumps({"K03": VERIFIED}), parent=tip)

        def advance(*args):
            self.git("update-ref", sync.PEER, moved, tip)
            return tip

        with (patch.object(pilot_gates, "reviewed_evidence", side_effect=advance),
              self.assertRaisesRegex(sync.Invalid, "peer_moved")):
            pilot_gates.check("K12")

    def test_invalid_and_missing_status_keep_last_review(self):
        for raw in (None, "{", '{"K03": {"state":"done"}}'):
            self.remote.return_value = self.candidate(raw)
            result = sync.check()
            self.assertTrue(result["failure"])
            self.assertEqual(result["peer"], self.first)
            self.assertEqual(self.git("rev-parse", sync.PEER), self.first)

    def test_offline_and_ssh_failure_with_pending_tip(self):
        self.remote.return_value = self.candidate(json.dumps({"K03": VERIFIED, "K05": VERIFIED}))
        sync.check()
        self.remote.side_effect = sync.Invalid("peer_unavailable")
        for offline in (False, True):
            report = sync.check(offline=offline)
            self.assertTrue(report["stale"])
            self.assertEqual(report["peer"], self.first)
            self.assertEqual(report["ready"], [])
            self.assertEqual(report["waiting_on"], {})
            self.assertEqual(report["cleared_dependencies"], {})
            self.assertEqual(report["reopened_dependencies"], {})
            self.assertEqual(sync.local_json(self.root / sync.CACHE)["reviewed"], self.first)

    def test_stale_status_suppresses_readiness(self):
        with patch.object(sync, "time", return_value=sync.time() + sync.MAX_AGE + 60):
            self.assertTrue(sync.check()["stale"])
            with self.assertRaisesRegex(sync.Invalid, "review_requires"):
                sync.check(self.first)

    def test_unexpected_user_files_untouched(self):
        self.write("user-note.txt", "preserve this text")
        self.write("planning/local.txt", "already staged")
        self.git("add", "--", "planning/local.txt")
        tree = self.git("write-tree")
        self.assertTrue(sync.check()["working_tree_changed"])
        self.assertEqual(self.git("write-tree"), tree)
        self.assertEqual((self.root / "user-note.txt").read_text(), "preserve this text")

    def test_malformed_windows_status_stops_before_fetch(self):
        self.write("parallel/gpu/status.json", '{"K03":{},"K03":{}}')
        self.remote.reset_mock()
        with self.assertRaisesRegex(sync.Invalid, "duplicate"):
            sync.check()
        self.remote.assert_not_called()

    def test_uncommitted_status_cannot_release_work(self):
        new = self.candidate(json.dumps({"K03": VERIFIED, "K05": VERIFIED}))
        self.remote.return_value = new
        self.write("parallel/gpu/status.json", json.dumps({"K03": VERIFIED}, indent=2))
        result = sync.check(new)
        self.assertTrue(result["local_records_changed"])
        self.assertEqual(result["ready"], [])

    def test_broken_acknowledgement_is_reported(self):
        record = {"task": "K03", "blob": "a" * 40, "reviewed_commit": self.first,
                  "response": "K03.md", "status": "ACKNOWLEDGED"}
        self.write("parallel/gpu/handoffs/index.json", json.dumps({"K03.md": record}))
        with self.assertRaisesRegex(sync.Invalid, "missing_response"):
            sync.check()


if __name__ == "__main__":
    unittest.main()
