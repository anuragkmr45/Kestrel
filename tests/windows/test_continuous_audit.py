"""Offline post-retirement diagnostics. No access to live service files or the network."""
from hashlib import sha256
from unittest import TestCase
from uuid import uuid4

from deploy.windows import continuous_audit, continuous_control, fixture, private_record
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


class Audit(TestCase):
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
        self.assertEqual(result["denied"], 1)
        self.assertEqual(personal, sha256().hexdigest())
        missing, _ = continuous_audit.inspect(run, [r for r in entries if r[0] != "cengine"])
        self.assertFalse(missing["reconciled"])
        self.assertEqual(missing["missing"], 3)
