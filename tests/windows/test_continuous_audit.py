"""Offline post-retirement diagnostics. No access to live service files or the network."""
from hashlib import sha256
import os
from pathlib import Path
import tempfile
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from deploy.windows import continuous_audit, continuous_control, fixture, private_record
from tests.windows.test_identity_store import SDDL, USER
from tests.windows.test_resident import wire_reply


def records(count):
    run = uuid4().hex
    rows = []
    all_pairs = sha256()
    now = 1900000000
    for i in range(1, count + 1):
        epoch = min(i, 3)
        key = uuid4().hex
        all_pairs.update((private_record.external_id(key) + "\n").encode("ascii"))
        fields = dict(epoch=epoch, utc=continuous_control.utc(now + i), phase="proof" if i <= 2 else "personal")
        for kind, extra in (
            ("cprobe", {}),
            ("chealth", dict(outcome="ok", duration_ms=9, wait_ms=None)),
            ("cadmit", {}),
            ("cdispatch", dict(sequence=i)),
            ("cengine", dict(wire_reply(key)["stats"], valid=True)),
            ("cfinish", dict(outcome="ok", duration_ms=800, wait_ms=1)),
        ):
            rows.append((kind, key, fixture.encode(fields | extra)))
    start = continuous_control.utc(now + 2)
    end = continuous_control.utc(now + 21602)
    rows.append(("cbegin", run, fixture.encode(dict(
        epoch=2, utc=start, phase="personal", start=start, end=end, successes=2, vram_mib=100))))
    rows.append(("cend", run, fixture.encode(dict(
        reason="expired", worker_absent=True, listener_absent=True, committed=True, epochs=30, health=count,
        dispatches=count, successes=count, errors=0, denied=0, peak_waiting=0, pressure=False, fault=False,
        peak_vram_mib=200, samples=20000, pairs_sha256=all_pairs.hexdigest(), utc=end))))
    return run, rows


class ClosedStore(TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.run_id, self.entries = records(12)
        self.paths = []
        for kind, internal, raw in self.entries:
            path = self.folder / f"{kind}-{internal}.json"
            path.write_bytes(raw)
            self.paths.append(path)
        self.enterContext(patch.object(continuous_audit.store, "directory", return_value=(self.folder, USER)))
        self.retired = self.enterContext(patch.object(continuous_audit.enrollment, "retired_model"))

    def read(self):
        return continuous_audit.inspect_retired("GUARDED", self.run_id)

    def query(self, *args, env, timeout):
        self.assertEqual(Path(env["KESTREL_AUDIT_PARENT"]), self.folder)
        names = env["KESTREL_AUDIT_NAMES"].split(",")
        self.assertLessEqual(len(names), 64)
        self.assertLessEqual(timeout, 15)
        self.assertFalse(any(name in str(args) for name in names))
        return "\n".join(name + " " + SDDL for name in names)

    def test_batches_match_private_result_and_keep_partial_evidence(self):
        expected = continuous_audit.inspect(self.run_id, self.entries)
        with patch.object(continuous_audit.windows_probe, "run", side_effect=self.query) as launched:
            self.assertEqual(self.read(), expected)
            self.assertEqual(launched.call_count, 2)
            self.assertEqual(self.retired.call_count, 2)
            self.paths[-1].unlink()
            partial, _ = self.read()
            self.assertFalse(partial["closed"] or partial["reconciled"])
            self.assertEqual(partial["measured"], 12)

    def test_reject_live_store_wrong_trial_or_record_without_reading_body(self):
        with patch.object(continuous_audit.windows_probe, "run") as launched:
            with self.assertRaises(ValueError):
                continuous_audit.inspect_retired("K25", self.run_id)
            self.retired.side_effect = ValueError("active")
            with self.assertRaises(ValueError):
                self.read()
            self.retired.side_effect = None
            (self.folder / "unexpected.json").write_bytes(b"{}")
            with self.assertRaises(ValueError):
                self.read()
            launched.assert_not_called()

    def test_check_every_acl_before_accepting_batch(self):
        for fault in (lambda s: s.splitlines()[0], lambda s: "\n".join(reversed(s.splitlines())),
                      lambda s: s + "(A;ID;FR;;;WD)"):
            def wrong(*args, **kwargs):
                return fault(self.query(*args, **kwargs))
            with patch.object(continuous_audit.windows_probe, "run", side_effect=wrong), \
                    patch.object(continuous_audit.private_endpoint, "_read") as opened:
                with self.assertRaises(ValueError):
                    self.read()
                opened.assert_not_called()

    def test_replaced_record_and_changed_membership_are_rejected(self):
        for replace in (False, True):
            def change(*args, **kwargs):
                if replace:
                    self.paths[0].write_bytes(b"{}")
                else:
                    self.extra.write_bytes(b"{}")
                return self.query(*args, **kwargs)

            self.extra = self.folder / ("cprobe-" + uuid4().hex + ".json")
            with patch.object(continuous_audit.windows_probe, "run", side_effect=change):
                with self.assertRaisesRegex(ValueError, "journal_changed"):
                    self.read()
            if not replace:
                self.extra.unlink()

    @skipUnless(os.name == "nt", "native Windows ACL provider")
    def test_windows_batch_matches_individual_acl_queries(self):
        # Compare descriptors on disposable synthetic files without changing their grants.
        original = continuous_audit.store
        pair = self.paths[:2]
        expected = [original.query(original.ACL, path) for path in pair]
        stamps = continuous_audit._snapshot(self.folder)
        with patch.object(original, "check_sddl") as checked:
            entries = list(continuous_audit._checked_rows(self.folder, USER, {p.name: stamps[p.name] for p in pair}))
        self.assertEqual(entries, self.entries[:2])
        self.assertTrue([call.args[0] for call in checked.call_args_list] == expected, "descriptor mismatch")


def observed():
    run, rows = records(3)
    sequence = []
    for kind, key, raw in rows:
        row = fixture.decode(raw)
        if kind == "cdispatch":
            raw = fixture.encode(row | {"first_required": True})
        if kind == "cengine":
            event = {k: row[k] for k in ("epoch", "phase", "utc", "input_tokens", "first_ns")}
            sequence.append(("cfirst", key, fixture.encode(event)))
        sequence.append((kind, key, raw))
    return run, sequence


class Audit(TestCase):
    def test_progress_required_if_dispatched_by_instrumented_pipe(self):
        run, rows = observed()
        report, _ = continuous_audit.inspect(run, reversed(rows))
        self.assertTrue(report["reconciled"])
        self.assertEqual(report["first_observed"], 3)
        self.assertEqual(report["first_unsettled"], 0)
        target = next(k for kind, k, raw in rows if kind == "cfirst" and fixture.decode(raw)["phase"] == "personal")
        index = next(i for i, row in enumerate(rows) if row[:2] == ("cfirst", target))
        entry = fixture.decode(rows[index][2])
        for delta in (None, dict(input_tokens=9), dict(first_ns=11),
                      dict(utc=continuous_control.utc(1900000005))):
            extra = [] if delta is None else [("cfirst", target, fixture.encode(entry | delta))]
            report, _ = continuous_audit.inspect(run, rows[:index] + extra + rows[index + 1:])
            self.assertFalse(report["reconciled"])
        for delta in (dict(first_ns=True), dict(first_ns=0), dict(input_tokens=6145), dict(untrusted=1)):
            with self.assertRaises(ValueError):
                continuous_audit.verified("cfirst", target, fixture.encode(entry | delta))
        without_marker = []
        for tag, key, raw in rows:
            if tag == "cdispatch" and key == target:
                data = fixture.decode(raw)
                del data["first_required"]
                raw = fixture.encode(data)
            without_marker.append((tag, key, raw))
        self.assertFalse(continuous_audit.inspect(run, without_marker)[0]["reconciled"])

    def test_timeout_after_a_first_token_is_never_a_completed_measurement(self):
        run, rows = observed()
        kept = []
        for kind, key, raw in rows:
            row = fixture.decode(raw)
            if row.get("phase") == "personal":
                if kind == "cengine":
                    continue
                if kind == "cfinish":
                    raw = fixture.encode(row | dict(outcome="cancelled"))
            kept.append((kind, key, raw))
        result, _ = continuous_audit.inspect(run, kept)
        self.assertEqual(result["first_observed"], 3)
        self.assertEqual(result["first_unsettled"], 1)
        self.assertEqual(result["personal_model_ms"]["n"], 0)
        self.assertEqual(result["personal_first_ms"]["n"], 0)
        self.assertEqual(result["failures"], {"cancelled": 1})
        self.assertEqual((result["output_tokens"], result["input_tokens"]), (0, 0))
        self.assertFalse(result["reconciled"])

    def test_reconcile_after_rotation_without_counting_proof_as_personal(self):
        run, rows = records(17)
        result, digest = continuous_audit.inspect(run, reversed(rows))
        self.assertTrue(result["reconciled"])
        self.assertEqual(result["personal_successes"], 15)
        self.assertEqual(result["proof_successes"], 2)
        self.assertEqual(result["personal_model_ms"]["n"], 15)
        keys = [k for kind, k, _ in rows if kind == "cdispatch"]
        self.assertEqual(digest, sha256("".join(private_record.external_id(k) + "\n"
                                               for k in keys[2:]).encode()).hexdigest())
        self.assertNotIn(keys[0], str(result))

    def test_rejection_needs_negative_engine_tag_and_distinct_ordered_digest(self):
        run, rows = records(4)
        keys = [k for kind, k, _ in rows if kind == "cdispatch"]
        tags = [("rejected:" if i == 2 else "") + private_record.external_id(k) + "\n"
                for i, k in enumerate(keys)]
        digest = sha256("".join(tags).encode()).hexdigest()
        entries = []
        for kind, key, data in rows:
            event = fixture.decode(data)
            if key == keys[2] and kind == "cengine":
                rejected = {k: event[k] for k in ("phase", "epoch", "utc")}
                data = fixture.encode(event | dict(valid=False))
                entries.append(("creject", key, fixture.encode(rejected | dict(category="invalid_plan_scope"))))
            if kind == "cend":
                data = fixture.encode(event | dict(pairs_sha256=digest))
            entries.append((kind, key, data))
        result, personal = continuous_audit.inspect(run, reversed(entries))
        self.assertTrue(result["reconciled"])
        self.assertEqual((result["successes"], result["personal_successes"], result["personal_rejections"],
                          result["validated"]), (4, 1, 1, 3))
        self.assertEqual(personal, sha256("".join(tags[2:]).encode()).hexdigest())
        self.assertFalse(continuous_audit.inspect(run, entries[:-1] + [rows[-1]])[0]["reconciled"])
        partial, _ = continuous_audit.inspect(run, (e for e in entries if e[0] != "creject"))
        self.assertFalse(partial["reconciled"])
        self.assertEqual((partial["personal_successes"], partial["personal_rejections"]), (1, 0))
        tag = next(e for e in entries if e[0] == "creject")
        self.assertFalse(continuous_audit.inspect(run, rows + [tag])[0]["reconciled"])
        for change in (dict(category="unavailable"), dict(phase="proof"), dict(untrusted="field")):
            with self.assertRaises(ValueError):
                continuous_audit.inspect(run, rows + [("creject", keys[2], fixture.encode(rejected | change))])

    def test_lost_outcome_or_shutdown_cannot_be_called_reconciled(self):
        run, rows = records(3)
        for kind in ("cadmit", "chealth", "cengine", "cdispatch", "cfinish", "cprobe", "cend"):
            remaining = [r for r in rows if r[0] != kind]
            result, _ = continuous_audit.inspect(run, remaining)
            self.assertFalse(result["reconciled"], kind)
        result, _ = continuous_audit.inspect(run, rows[:-1])
        self.assertEqual(result["personal_successes"], 1)
        self.assertFalse(result["closed"])

    def test_wrong_terminal_counts_invalid_shape_and_duplicate_records(self):
        run, rows = records(3)
        end = fixture.decode(rows[-1][2])
        for change in (dict(health=2), dict(pairs_sha256="0" * 64), dict(worker_absent=False)):
            result, _ = continuous_audit.inspect(run, rows[:-1] + [("cend", run, fixture.encode(end | change))])
            self.assertFalse(result["reconciled"])
        with self.assertRaises(ValueError):
            continuous_audit.inspect(run, rows + [rows[0]])
        with self.assertRaises(ValueError):
            continuous_audit.inspect(run, rows[:-1] + [("cend", run, fixture.encode(end | {"prompt": "forbidden"}))])
        with self.assertRaises(ValueError):
            continuous_audit.inspect(uuid4().hex, rows)

    def test_late_admission_or_early_expiry_preserves_measured_rows_without_signoff(self):
        run, rows = records(4)
        for changed, stamp in (("cend", 1900000400), ("cadmit", 1900021602), ("cfinish", 1900021605)):
            altered = []
            for kind, key, data in rows:
                event = fixture.decode(data)
                if kind == changed and event.get("phase") != "proof":
                    data = fixture.encode(event | {"utc": continuous_control.utc(stamp)})
                altered.append((kind, key, data))
            result, _ = continuous_audit.inspect(run, altered)
            self.assertFalse(result["timing_consistent"])
            self.assertFalse(result["reconciled"])
            self.assertEqual(result["personal_successes"], 2)

    def test_before_start_held_proof_is_distinct_from_a_user_session(self):
        run, rows = records(2)
        fields = fixture.decode(rows[-1][2])
        fields.update(committed=False, epochs=2, reason="control_lost")
        result, personal = continuous_audit.inspect(run, rows[:-2] + [("cend", run, fixture.encode(fields))])
        self.assertTrue(result["reconciled"])
        self.assertFalse(result["committed"])
        self.assertEqual(result["proof_successes"], 2)
        self.assertEqual(result["personal_successes"], 0)
        self.assertEqual(personal, sha256().hexdigest())

    def test_denial_or_interrupted_dispatch_cannot_create_a_success(self):
        run, rows = records(3)
        entries = []
        cumulative = sha256()
        for kind, key, data in rows:
            event = fixture.decode(data)
            if event.get("phase") == "proof" and kind == "cfinish":
                cumulative.update((private_record.external_id(key) + "\n").encode("ascii"))
            if event.get("phase") == "personal" and kind == "cfinish":
                data = fixture.encode(event | {"outcome": "cancelled"})
            if kind == "cend":
                data = fixture.encode(event | dict(successes=2, errors=1, denied=1,
                                                   pairs_sha256=cumulative.hexdigest()))
            entries.append((kind, key, data))
        result, personal = continuous_audit.inspect(run, entries)
        self.assertTrue(result["reconciled"])
        self.assertEqual(result["failures"], {"cancelled": 1})
        self.assertEqual(result["dispatches"], 3)
        self.assertEqual(result["personal_successes"], 0)
        # Cancellation can precede an independent final engine measurement.
        delayed = [(kind, key, fixture.encode(fixture.decode(raw) | {"utc": continuous_control.utc(1900000009)}))
                   if kind == "cengine" and fixture.decode(raw)["phase"] == "personal"
                   else (kind, key, raw) for kind, key, raw in entries]
        self.assertTrue(continuous_audit.inspect(run, delayed)[0]["reconciled"])
        self.assertEqual(result["denied"], 1)
        self.assertEqual(personal, sha256().hexdigest())
        missing, _ = continuous_audit.inspect(run, [r for r in entries if r[0] != "cengine"])
        self.assertFalse(missing["reconciled"])
        self.assertEqual(missing["missing"], 3)

    def test_event_reordering_and_stale_epochs_prevent_reconciliation(self):
        run, rows = records(4)
        keys = [k for kind, k, _ in rows if kind == "cdispatch"]

        def stamp(offset):
            return continuous_control.utc(1900000000 + offset)

        def observation(edits):
            entries = []
            for kind, key, raw in rows:
                position = keys.index(key) + 1 if key in keys else 0
                row = fixture.decode(raw)
                for n, tag, changes in edits:
                    if n == position and tag in (kind, "*"):
                        row.update(changes)
                entries.append((kind, key, fixture.encode(row)))
            return continuous_audit.inspect(run, reversed(entries))[0]

        for edits in (
            [(3, "cengine", dict(utc=stamp(10)))],
            [(4, "cadmit", dict(utc=stamp(6)))],
            [(3, "chealth", dict(utc=stamp(2)))],
            [(4, "*", dict(epoch=2))],
            [(2, "*", dict(utc=stamp(0)))],
            [(3, "*", dict(utc=stamp(8)))],
            [(0, "cbegin", dict(utc=stamp(7))), (0, "cend", dict(reason="withdrawn", utc=stamp(6)))],
            [(3, "cfinish", dict(utc=stamp(7))), (4, "*", dict(epoch=5))],
            [(0, "cbegin", dict(utc=stamp(4)))],
        ):
            with self.subTest(edits=edits):
                result = observation(edits)
                self.assertFalse(result["timing_consistent"])
                self.assertFalse(result["reconciled"])
                self.assertEqual(result["measured"], 4)
        # Idle credential rotations may produce epochs with no requests.
        self.assertTrue(observation([(4, "*", dict(epoch=6))])["reconciled"])
        # Concurrent admissions may overlap in a single epoch. Ordering follows dispatch.
        overlap = [(4, tag, dict(utc=stamp(3))) for tag in ("cprobe", "chealth", "cadmit")]
        self.assertTrue(observation(overlap)["reconciled"])

    def test_personal_measurement_provenance_and_partial_coverage(self):
        run, rows = records(5)
        keys = [k for kind, k, _ in rows if kind == "cdispatch"]
        result, _ = continuous_audit.inspect(run, rows)
        self.assertTrue(result["reconciled"])
        self.assertEqual(result["personal_first_ms"]["n"], 3)
        self.assertEqual(result["personal_wait_ms"], {"n": 3, "min": 1, "max": 1, "p50": 1})
        self.assertEqual(result["personal_gateway_ms"]["p50"], 800)
        self.assertNotIn("p95", result["personal_gateway_ms"])
        partial = [entry for entry in rows if entry[:2] not in (("cengine", keys[2]), ("cfinish", keys[3]))]
        observed, _ = continuous_audit.inspect(run, partial)
        self.assertFalse(observed["reconciled"])
        self.assertEqual(observed["missing"], 2)
        self.assertEqual(observed["personal_first_ms"]["n"], 2)
        self.assertEqual(observed["personal_gateway_ms"]["n"], 2)
        self.assertEqual(observed["personal_wait_ms"]["n"], 2)
        self.assertEqual(observed["personal_successes"], 1)
        self.assertEqual(observed["measured"], 4)
