"""Exercise offline enrollment on private disposable files. No route or system trust changes."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from deploy.windows import enrollment as en, fixture, identity_store as store

ADDRESS = ".".join(map(str, [10, 6, 3, 2]))
OWNER = "S-1-5-21-8"
ACL = f"O:{OWNER}G:SYD:AI(A;ID;FA;;;{OWNER})(A;ID;FA;;;SY)"


class Enrollment(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.assertFalse(self.root.is_relative_to(fixture.ROOT))
        self.dedicated = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.openssl = shutil.which("openssl") or Path(os.environ["ProgramFiles"]) / "Git/usr/bin/openssl.exe"
        self.acl = self.enterContext(patch.object(store, "query", return_value=ACL))
        self.check = self.enterContext(patch.object(store, "check_path"))

    def pending(self, *, create=False, folder=None, address=ADDRESS, expected_request=None):
        return en.prepare(folder or self.root, OWNER, address, self.openssl, create=create,
                          expected_request=expected_request)

    def retired(self):
        self.pending(create=True)
        template = dict(protocol="MAC-R08-001", enabled=False, address=None, source=None, port=None,
                        worker="worker.kestrel.test")
        (self.root / store.FILES[0]).write_bytes(fixture.encode(template))
        for name in store.FILES[2:4]:
            (self.root / name).write_bytes(b"retired public metadata")
        return {file.name: file.read_bytes() for file in self.root.iterdir()}

    def model(self, **kwargs):
        return en.prepare(self.dedicated, OWNER, ADDRESS, self.openssl, model=True, previous=self.root, **kwargs)

    def test_two_new_stores_require_distinct_keys_and_closed_prior_service(self):
        self.retired()
        self.model(create=True)
        past = self.dedicated
        config = past / store.MODEL_FILES[0]
        closed = dict(protocol="MAC-K21-002", enabled=False, address=None, source=None,
                      port=None, worker="worker.kestrel.test")
        current = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

        def start():
            return en.prepare(current, OWNER, ADDRESS, self.openssl, model=True, create=True, previous=self.root,
                              retired=(past,))

        config.write_bytes(fixture.encode(closed | {"enabled": True}))
        with self.assertRaisesRegex(ValueError, "unretired_pair"):
            start()
        self.assertFalse(list(current.iterdir()))
        config.write_bytes(fixture.encode(closed))
        for suffix in ("", ".pending"):
            marker = past / (store.MODEL_FILES[1] + suffix)
            marker.write_bytes(b"disposable")
            with self.assertRaisesRegex(ValueError, "prior_identity_present"):
                start()
            self.assertFalse(list(current.iterdir()))
            marker.unlink()
        before = {entry.name: entry.read_bytes() for entry in past.iterdir()}
        self.assertTrue(start()["request_verified"])
        self.assertFalse(start()["created"])
        self.assertEqual(before, {entry.name: entry.read_bytes() for entry in past.iterdir()})
        (current / en.MODEL_KEY).write_bytes(before[en.MODEL_KEY])
        with self.assertRaisesRegex(ValueError, "separate_model_key"):
            start()

    def test_dynamic_is_dedicated_and_needs_all_gates_before_enrollment(self):
        self.assertEqual(store.PREVIOUS["DYNAMIC"], (None, "K24", "K25", "K32"))
        with self.assertRaisesRegex(ValueError, "invalid_identity_scope"):
            store.scope(False, "DYNAMIC")
        with (patch.object(en.pilot_gates, "human", side_effect=ValueError("held")) as gate,
              patch.object(store, "directory") as folders, self.assertRaisesRegex(ValueError, "held")):
            en.request(model=True, trial="DYNAMIC", create=True)
        gate.assert_called_once_with()
        folders.assert_not_called()

    def test_personal_requires_the_retired_browser_identity_and_its_own_gate(self):
        self.assertEqual(store.PREVIOUS["REVIEW"], store.PREVIOUS["DYNAMIC"] + ("DYNAMIC",))
        self.assertEqual(store.PREVIOUS["PERSONAL"], store.PREVIOUS["REVIEW"] + ("REVIEW",))
        with self.assertRaisesRegex(ValueError, "invalid_identity_scope"):
            store.scope(False, "PERSONAL")
        with (patch.object(en.pilot_gates, "human", side_effect=ValueError("held")) as gate,
              patch.object(store, "directory") as folders, self.assertRaisesRegex(ValueError, "held")):
            en.request(model=True, trial="PERSONAL", create=True)
        gate.assert_called_once_with()
        folders.assert_not_called()

    def test_human_requires_a_distinct_store_and_the_reviewed_model(self):
        with (patch.object(en.pilot_gates, "human", side_effect=ValueError("held")) as gate,
              patch.object(store, "directory") as folders, self.assertRaisesRegex(ValueError, "held")):
            en.request(model=True, trial="HUMAN", create=True)
        gate.assert_called_once_with()
        folders.assert_not_called()
        self.assertEqual(store.PREVIOUS["HUMAN"], store.PREVIOUS["K36"])
        for invalid in ("Human", "human", "HUMAN-fault"):
            with self.assertRaisesRegex(ValueError, "invalid_identity_scope"):
                store.scope(True, invalid)
        with self.assertRaisesRegex(ValueError, "invalid_identity_scope"):
            store.scope(False, "HUMAN")

    def test_present_alternate_session_requires_independent_retirement(self):
        for desired, other in (("K36", "HUMAN"), ("K36-fault", "HUMAN"),
                               ("HUMAN", "K36"), ("HUMAN", "K36-fault"),
                               ("HUMAN", "DYNAMIC"), ("DYNAMIC", "HUMAN"), ("K36", "DYNAMIC"),
                               ("DYNAMIC", "K36"), ("DYNAMIC", "K36-fault"), ("K36-fault", "DYNAMIC"),
                               ("PERSONAL", "DYNAMIC"), ("PERSONAL", "K36"), ("K36", "PERSONAL"),
                               ("CONTINUOUS", "PERSONAL"), ("CONTINUOUS", "K36"),
                               ("K36", "CONTINUOUS"), ("PERSONAL", "CONTINUOUS"),
                               ("CONTINUOUS", "RENEWED"), ("RENEWED", "CONTINUOUS"),
                               ("RENEWED", "K36"), ("K36", "RENEWED"), ("K36-fault", "RENEWED"),
                               ("RENEWED", "PERSONAL"), ("PERSONAL", "RENEWED"),
                               ("GUARDED", "RENEWED"), ("RENEWED", "GUARDED"),
                               ("GUARDED", "CONTINUOUS"), ("CONTINUOUS", "GUARDED"),
                               ("GUARDED", "K36"), ("K36", "GUARDED"),
                               ("GUARDED", "K36-fault"), ("K36-fault", "GUARDED"),
                               ("RELIABILITY", "RELIABILITY-ATTENDED"), ("RELIABILITY-ATTENDED", "RELIABILITY"),
                               ("RELIABILITY-ATTENDED", "K36"), ("K36", "RELIABILITY-ATTENDED"),
                               ("RELIABILITY-SECOND", "RELIABILITY-ATTENDED"),
                               ("RELIABILITY-ATTENDED", "RELIABILITY-SECOND"),
                               ("RELIABILITY-SECOND", "K36"), ("K36", "RELIABILITY-SECOND"),
                               ("RELIABILITY-THIRD", "RELIABILITY-SECOND"),
                               ("RELIABILITY-SECOND", "RELIABILITY-THIRD"),
                               ("RELIABILITY-THIRD", "K36"), ("K36", "RELIABILITY-THIRD"),
                               ("RELIABILITY-FOURTH", "RELIABILITY-THIRD"),
                               ("RELIABILITY-THIRD", "RELIABILITY-FOURTH"),
                               ("RELIABILITY-FOURTH", "K36"), ("K36", "RELIABILITY-FOURTH"),
                               ("RELIABILITY-FIFTH", "RELIABILITY-FOURTH"),
                               ("RELIABILITY-FOURTH", "RELIABILITY-FIFTH"),
                               ("RELIABILITY-FIFTH", "K36"), ("K36", "RELIABILITY-FIFTH"),
                               ("RELIABILITY-SIXTH", "RELIABILITY-FIFTH"),
                               ("RELIABILITY-FIFTH", "RELIABILITY-SIXTH"),
                               ("RELIABILITY-SIXTH", "K36"), ("K36", "RELIABILITY-SIXTH"),
                               ("RELIABILITY-SEVENTH", "RELIABILITY-SIXTH"),
                               ("RELIABILITY-SIXTH", "RELIABILITY-SEVENTH"),
                               ("RELIABILITY-SEVENTH", "K36"), ("K36", "RELIABILITY-SEVENTH"),
                               ("GUARDED", "RELIABILITY"), ("RELIABILITY", "GUARDED"),
                               ("K36", "RELIABILITY"), ("RELIABILITY", "K36"),
                               ("K36-fault", "RELIABILITY"), ("RELIABILITY", "K36-fault"),
                               ("PERSONAL", "RELIABILITY"), ("RELIABILITY", "PERSONAL"),
                               ("PERSONAL", "K36-fault"), ("K36-fault", "PERSONAL"), ("HUMAN", "PERSONAL"),
                               ("DYNAMIC", "PERSONAL"), ("PERSONAL", "HUMAN"),
                               ("REVIEW", "DYNAMIC"), ("PERSONAL", "REVIEW"), ("K36", "REVIEW"),
                               ("REVIEW", "K36-fault"), ("REVIEW", "PERSONAL"), ("DYNAMIC", "REVIEW")):
            blocked = self.root / store.scope(True, other)
            blocked.mkdir(exist_ok=True)
            seen = []

            def directory(*, model=False, trial=None):
                seen.append(trial)
                return self.root / store.scope(model, trial), OWNER if trial != other else "changed"

            with (patch.object(en.pilot_gates, "check"), patch.object(en.pilot_gates, "human"),
                  patch.object(store, "directory", directory), patch.object(en, "prepare") as prepare,
                  self.assertRaisesRegex(ValueError, "owner_changed")):
                en.request(model=True, trial=desired, create=True)
            self.assertIn(other, seen)
            prepare.assert_not_called()

    def test_attended_preparation_cannot_follow_an_issued_or_used_store(self):
        with patch.object(en, "retired_model") as check:
            for name in (en.MODEL_KEY, en.MODEL_REQUEST, store.MODEL_FILES[0]):
                (self.root / name).write_text("synthetic")
            en.unused_preparation(self.root, OWNER)
            check.assert_called_once_with(self.root, OWNER)
            for extra in ("cend-test.json", "cdispatch-test.json", *store.MODEL_FILES[1:4]):
                path = self.root / extra
                path.write_text("synthetic")
                with self.assertRaisesRegex(ValueError, "prior_preparation_used"):
                    en.unused_preparation(self.root, OWNER)
                path.unlink()
            check.side_effect = ValueError("active")
            with self.assertRaisesRegex(ValueError, "active"):
                en.unused_preparation(self.root, OWNER)

    def test_trial_scope_has_no_fallback_or_early_enrollment(self):
        names = [store.scope(False, None), store.scope(True, None),
                 *(store.scope(True, trial) for trial in store.TRIALS)]
        self.assertEqual(len(names), 22)
        self.assertEqual(store.PREVIOUS["CONTINUOUS"], store.PREVIOUS["PERSONAL"] + ("PERSONAL",))
        self.assertEqual(store.PREVIOUS["RENEWED"], store.PREVIOUS["CONTINUOUS"] + ("CONTINUOUS",))
        self.assertEqual(store.PREVIOUS["GUARDED"], store.PREVIOUS["RENEWED"] + ("RENEWED",))
        self.assertEqual(store.PREVIOUS["RELIABILITY"], store.PREVIOUS["GUARDED"] + ("GUARDED",))
        self.assertEqual(store.PREVIOUS["RELIABILITY-ATTENDED"], store.PREVIOUS["RELIABILITY"] + ("RELIABILITY",))
        self.assertEqual(store.PREVIOUS["RELIABILITY-SECOND"],
                         store.PREVIOUS["RELIABILITY-ATTENDED"] + ("RELIABILITY-ATTENDED",))
        self.assertEqual(store.PREVIOUS["RELIABILITY-THIRD"],
                         store.PREVIOUS["RELIABILITY-SECOND"] + ("RELIABILITY-SECOND",))
        self.assertEqual(store.PREVIOUS["RELIABILITY-FOURTH"],
                         store.PREVIOUS["RELIABILITY-THIRD"] + ("RELIABILITY-THIRD",))
        self.assertEqual(store.PREVIOUS["RELIABILITY-FIFTH"],
                         store.PREVIOUS["RELIABILITY-FOURTH"] + ("RELIABILITY-FOURTH",))
        self.assertEqual(store.PREVIOUS["RELIABILITY-SIXTH"],
                         store.PREVIOUS["RELIABILITY-FIFTH"] + ("RELIABILITY-FIFTH",))
        self.assertEqual(store.PREVIOUS["RELIABILITY-SEVENTH"],
                         store.PREVIOUS["RELIABILITY-SIXTH"] + ("RELIABILITY-SIXTH",))
        self.assertEqual(store.RESIDENT_STORES, ("CONTINUOUS", "RENEWED", "GUARDED",
                                                "RELIABILITY", "RELIABILITY-ATTENDED",
                                                "RELIABILITY-SECOND", "RELIABILITY-THIRD", "RELIABILITY-FOURTH",
                                                "RELIABILITY-FIFTH", "RELIABILITY-SIXTH", "RELIABILITY-SEVENTH"))
        for scope in store.RESIDENT_STORES:
            self.assertNotIn(scope, store.INTERACTIVE)
            with (patch.object(en.pilot_gates, "human", side_effect=ValueError("held")) as human,
                  patch.object(store, "directory") as folders, self.assertRaisesRegex(ValueError, "held")):
                en.request(model=True, trial=scope, create=True)
            human.assert_called_once_with()
            folders.assert_not_called()
        self.assertEqual(len(set(names)), len(names))
        self.assertEqual(store.PREVIOUS["K32"], (None, "K24", "K25"))
        for trial in ("K21", "k24", "K24/..", "K26", "", True, []):
            with self.assertRaisesRegex(ValueError, "invalid_identity_scope"):
                store.scope(True, trial)
        for trial in ("K24", "K25", "K32", "K36", "K36-fault"):
            with self.assertRaisesRegex(ValueError, "invalid_identity_scope"):
                en.request(trial=trial)
            with (patch.object(en.pilot_gates, "check", side_effect=ValueError("held")) as check,
                  patch.object(store, "directory") as directory, self.assertRaisesRegex(ValueError, "held")):
                en.request(model=True, trial=trial, create=True)
            check.assert_called_once_with("K36" if trial == "K36-fault" else trial)
            directory.assert_not_called()

    def test_distinct_load_and_withdrawal_scopes(self):
        from deploy.windows import interruption_trial as fault

        self.assertEqual(store.PREVIOUS["K36"], (None, "K24", "K25", "K32"))
        self.assertEqual(store.PREVIOUS["K36-fault"], store.PREVIOUS["K36"] + ("K36",))
        for earlier in store.PREVIOUS["K36-fault"]:
            self.assertNotEqual(store.scope(True, earlier), store.scope(True, "K36-fault"))
        with (patch.object(fault.pilot_gates, "check") as gate, patch.object(fault.private_endpoint, "configured") as use):
            for wrong in ("K32", "K36", "K36-Fault", "K25"):
                with self.assertRaisesRegex(ValueError, "interruption_scope"):
                    fault.settings(wrong)
            gate.assert_not_called()
            use.assert_not_called()
            fault.settings("K36-fault")
            gate.assert_called_once_with("K36")
            use.assert_called_once_with(model=True, trial="K36-fault")

    def test_browser_checks_every_prior_store_before_key_creation(self):
        seen = []

        def directory(*, model=False, trial=None):
            seen.append((model, trial))
            return self.root / store.scope(model, trial), OWNER if trial != "K25" else "other"

        with (patch.object(en.pilot_gates, "check") as gate, patch.object(store, "directory", directory),
              patch.object(en, "prepare") as prepare, self.assertRaisesRegex(ValueError, "owner_changed")):
            en.request(model=True, trial="K32", create=True)
        self.assertEqual(seen, [(True, "K32"), (True, None), (True, "K24"), (True, "K25")])
        gate.assert_called_once_with("K32")
        prepare.assert_not_called()

    def test_model_enrollment_preserves_retirement_and_rejects_key_or_request_reuse(self):
        old = self.retired()
        with self.assertRaisesRegex(ValueError, "no_request"):
            self.model(create=False)
        self.assertTrue(self.model(create=True)["key_created"])
        request = self.dedicated / en.MODEL_REQUEST
        key = self.dedicated / en.MODEL_KEY
        raw = request.read_bytes()
        self.assertTrue(self.model(create=False, expected_request=raw)["request_verified"])
        self.assertFalse(self.model(create=True)["created"])
        self.assertEqual({name: (self.root / name).read_bytes() for name in old}, old)
        with self.assertRaisesRegex(ValueError, "review_existing_store"):
            self.pending()
        with self.assertRaisesRegex(ValueError, "request_changed"):
            self.model(create=False, expected_request=old[en.REQUEST])
        request.write_bytes(old[en.REQUEST])
        with self.assertRaisesRegex(ValueError, "request_subject"):
            self.model(create=False)
        key.write_bytes(old[en.KEY])
        with self.assertRaisesRegex(ValueError, "separate_model_key"):
            self.model(create=False)

    def test_model_enrollment_rejects_a_partial_or_active_store(self):
        with self.assertRaisesRegex(ValueError, "review_retired_store"):
            self.model(create=True)
        old = self.retired()
        for name in (store.FILES[1], en.MODEL_KEY, en.MODEL_REQUEST, store.MODEL_FILES[1], "stop", "unknown"):
            with self.subTest(name=name):
                item = self.root / name
                item.write_bytes(b"occupied")
                with self.assertRaisesRegex(ValueError, "review_retired_store"):
                    self.model(create=True)
                self.assertEqual(item.read_bytes(), b"occupied")
                item.unlink()
        file = self.root / store.FILES[0]
        file.write_bytes(fixture.encode(dict(fixture.decode(old[file.name]), enabled=True)))
        with self.assertRaisesRegex(ValueError, "unretired_pair"):
            self.model(create=True)
        self.assertEqual(set(old), {p.name for p in self.root.iterdir()})

    def test_separate_store_retains_all_previous_files_and_fails_on_missing_stop(self):
        self.retired()
        with self.assertRaisesRegex(ValueError, "separate_model_store"):
            en.prepare(self.root, OWNER, ADDRESS, self.openssl, model=True, create=True, previous=self.root)
        self.model(create=True)
        for name in (en.MODEL_REQUEST, en.MODEL_KEY):
            (self.dedicated / name).rename(self.root / name)
        name, _, ca, leaf, _ = store.MODEL_FILES
        config = dict(fixture.decode((self.root / store.FILES[0]).read_bytes()), protocol="MAC-K21-002")
        (self.root / name).write_bytes(fixture.encode(config))
        for item in (ca, leaf):
            (self.root / item).write_bytes(b"retired")
        with self.assertRaisesRegex(ValueError, "review_retired_store"):
            self.model(create=True)
        (self.root / "stop").write_bytes(b"stop\n")
        before = {p.name: p.read_bytes() for p in self.root.iterdir()}
        self.assertTrue(self.model(create=True)["request_verified"])
        self.assertEqual({p.name: p.read_bytes() for p in self.root.iterdir()}, before)
        (self.dedicated / en.MODEL_KEY).write_bytes(before[en.MODEL_KEY])
        with self.assertRaisesRegex(ValueError, "separate_model_key"):
            self.model(create=False)

    def test_occupied_model_directory_never_overwrites_or_falls_back(self):
        self.retired()
        for name in (en.MODEL_KEY, en.MODEL_REQUEST, "stop", store.MODEL_FILES[1], "unknown"):
            path = self.dedicated / name
            path.write_bytes(b"preserve")
            with self.assertRaisesRegex(ValueError, "review_existing_store"):
                self.model(create=True)
            self.assertEqual(path.read_bytes(), b"preserve")
            path.unlink()

    def test_model_gate_precedes_inspecting_the_actual_store(self):
        with (patch.object(en.pilot_gates, "check", side_effect=ValueError("held")) as gate,
              patch.object(store, "directory") as directory, self.assertRaisesRegex(ValueError, "held")):
            en.request(model=True, create=True)
        gate.assert_called_once_with("K21")
        directory.assert_not_called()

    def test_only_one_whole_canonical_request_may_leave_the_store(self):
        self.pending(create=True)
        path = self.root / en.REQUEST
        raw = path.read_bytes()
        self.assertTrue(self.pending(expected_request=raw)["request_verified"])
        with self.assertRaisesRegex(ValueError, "request_changed"):
            self.pending(expected_request=raw + b"other")
        for extra in (b"unrelated synthetic text", b"\n", b"\x00", raw):
            for direction in ("before", "after"):
                content = extra + raw if direction == "before" else raw + extra
                path.write_bytes(content)
                with self.subTest(side=direction, length=len(extra)), self.assertRaises(
                        (ValueError, subprocess.CalledProcessError)):
                    self.pending(expected_request=content)
                self.assertEqual(path.read_bytes(), content)

    def test_candidate_requires_bounded_immutable_bytes_and_read_only_mode(self):
        with patch.object(en.subprocess, "run") as run:
            for data in (b"", b"x" * 4097, bytearray(b"x"), "x"):
                with self.assertRaisesRegex(ValueError, "request_candidate"):
                    self.pending(expected_request=data)
            with self.assertRaisesRegex(ValueError, "request_candidate"):
                self.pending(create=True, expected_request=b"x")
            run.assert_not_called()
        self.assertFalse(list(self.root.iterdir()))

    def test_verification_requires_an_affirmative_self_signature_check(self):
        self.pending(create=True)
        real = subprocess.run

        def indeterminate(args, **kwargs):
            if "-verify" in args:
                return subprocess.CompletedProcess(args, 0, b"verification failure")
            return real(args, **kwargs)

        with patch.object(en.subprocess, "run", side_effect=indeterminate), self.assertRaisesRegex(
                ValueError, "request_signature"):
            self.pending()

    def test_changed_request_during_openssl_checks_is_held(self):
        self.pending(create=True)
        path = self.root / en.REQUEST
        original = path.read_bytes()
        before = path.stat()
        real = subprocess.run

        def change_after_read(args, **kwargs):
            if args[1] == "req":
                self.assertEqual(kwargs["input"], original)
            if "-verify" in args:
                path.write_bytes(original[:-1] + b"!")
                os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
            return real(args, **kwargs)

        with patch.object(en.subprocess, "run", side_effect=change_after_read), self.assertRaisesRegex(
                ValueError, "request_changed"):
            self.pending(expected_request=original)

    def test_key_stays_local_verified_once_and_check_is_read_only(self):
        with self.assertRaisesRegex(ValueError, "no_request"):
            self.pending()
        self.assertFalse(list(self.root.iterdir()))
        with patch("socket.socket", side_effect=AssertionError("offline")):
            result = self.pending(create=True)
            initial = {f.name: f.stat().st_mtime_ns for f in self.root.iterdir()}
            self.assertEqual(set(initial), {en.KEY, en.REQUEST})
            self.assertTrue(result.pop("created") and result.pop("key_created"))
            self.assertEqual(result, dict(request_verified=True, requested_extensions=4, credential_issued=False,
                                          listener_started=False, certificate_installed=False))
            for create in (False, True):
                self.assertEqual(self.pending(create=create), dict(result, created=False, key_created=False))
                self.assertEqual(initial, {f.name: f.stat().st_mtime_ns for f in self.root.iterdir()})
            self.assertNotIn(ADDRESS, json.dumps(result))
            self.assertEqual(self.acl.call_count, 2)
            self.assertEqual([c.args[0] for c in self.check.call_args_list],
                             [self.root, self.root, self.root / en.KEY, self.root / en.REQUEST]
                             + [self.root, self.root / en.REQUEST, self.root / en.KEY] * 2)
            self.assertNotIn(b"PRIVATE", (self.root / en.REQUEST).read_bytes())
            self.assertNotIn(ADDRESS.encode(), b" ".join(str(c.args).encode() for c in self.acl.call_args_list))

    def test_no_overwrite_after_interruption_stop_or_already_provisioned(self):
        for name in ("stop", en.REQUEST, en.KEY, "root.crt", "endpoint.json", "unexpected"):
            folder = self.root / name
            folder.mkdir()
            path = folder / name
            path.write_bytes(b"existing")
            with patch.object(en.subprocess, "run") as run, self.assertRaisesRegex(ValueError, "existing_store"):
                self.pending(folder=folder, create=True)
            run.assert_not_called()
            self.assertEqual(list(folder.iterdir()), [path])
            self.assertEqual(path.read_bytes(), b"existing")

    def test_unsafe_grants_prevent_generation_on_empty_file(self):
        self.acl.return_value = ACL + "(A;ID;FR;;;WD)"
        with patch.object(en.subprocess, "run") as run, self.assertRaisesRegex(ValueError, "unexpected_grant"):
            self.pending(create=True)
        run.assert_not_called()
        self.assertEqual((self.root / en.KEY).stat().st_size, 0)

    def test_request_rejects_changed_address_wrong_key_and_invalid_output(self):
        self.pending(create=True)
        with self.assertRaisesRegex(ValueError, "server_scope"):
            self.pending(address=ADDRESS + "1")
        other = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.pending(folder=other, create=True)
        shutil.copyfile(other / en.KEY, self.root / en.KEY)
        with self.assertRaisesRegex(ValueError, "request_key"):
            self.pending()
        for raw in (b"", b"Requested Extensions: \nSignature Algorithm:", b"\xff"):
            with self.assertRaises(ValueError):
                en.verify_profile(raw, ADDRESS)

    def test_retired_request_stays_local_with_same_fresh_key(self):
        def run(*args):
            return subprocess.run([self.openssl, *args], cwd=self.root, timeout=8, check=True,
                                  capture_output=True).stdout

        self.pending(create=True)
        run("req", "-new", "-key", en.KEY, "-subj", "/CN=Kestrel synthetic server", "-out", en.RETIRED)
        with self.assertRaisesRegex(ValueError, "request_usage"):
            en.verify_profile(run("req", "-in", en.RETIRED, "-text", "-noout"), ADDRESS)
        original = {p.name: p.stat().st_mtime_ns for p in self.root.iterdir()}
        report = self.pending(create=True)
        self.assertFalse(report["created"] or report["key_created"])
        self.assertEqual(report["requested_extensions"], 4)
        self.assertFalse(self.pending()["created"])
        for name, stamp in original.items():
            self.assertEqual((self.root / name).stat().st_mtime_ns, stamp)
        shutil.copyfile(self.root / en.RETIRED, self.root / en.REQUEST)
        with self.assertRaisesRegex(ValueError, "request_usage"):
            self.pending()

    def test_request_and_leaf_share_all_four_role_constraints(self):
        self.pending(create=True)
        original = subprocess.run([self.openssl, "req", "-in", en.REQUEST, "-noout", "-text"],
                                  cwd=self.root, capture_output=True, timeout=8, check=True).stdout
        en.verify_profile(original, ADDRESS)
        for field, additional in ((b"Digital Signature", b", Key Agreement"),
                                  (b"TLS Web Server Authentication", b", TLS Web Client Authentication"),
                                  (ADDRESS.encode("ascii"), b", DNS:extra.test")):
            self.assertIn(field, original)
            with self.assertRaisesRegex(ValueError, "request_usage|server_scope"):
                en.verify_profile(original.replace(field, field + additional), ADDRESS)

    def test_no_ambiguous_network_or_nonprivate_configuration(self):
        for addr in (None, "localhost", "0.0.0.0", "127.0.0.1", ADDRESS + "\nother"):
            with self.assertRaisesRegex(ValueError, "private_address"):
                en.config(addr)
        with (patch.object(en.pilot_gates, "check") as gate, patch.object(store, "directory",
              return_value=(self.root, OWNER)), patch.object(en, "prepare") as prepare):
            for options in ([], [ADDRESS, ADDRESS + "1"]):
                with patch.object(store, "candidates", return_value=options):
                    with self.assertRaisesRegex(ValueError, "private_interface"):
                        en.request(create=True)
            prepare.assert_not_called()
            gate.assert_called_with("K19")
