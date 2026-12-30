"""Operator-frame compatibility checks only. No access, real run or settlement."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from unittest import TestCase
from uuid import UUID, uuid4

from checks.interruption import Probe
from checks.paired_command import Bound
from checks.paired_retirement import resident, withdrawal
from checks.period import ANNUAL
from src.kestrel.adapters.inference.analysis import BASELINE
from src.kestrel.adapters.inference.private import Unavailable
from src.kestrel.control.termination import validate
from src.kestrel.http.contract import encode
from src.kestrel.worker.model import Reservation
from tests.contract.test_termination import ISSUER, evidence


def envelope(run_id, expires):
    model, tokenizer, template, engine = BASELINE
    return {
        "run_id": run_id,
        "runtime": {
            "run_id": run_id,
            "engine": engine,
            "tokenizer_sha256": tokenizer,
            "template_blob": template,
            "model_revision": model,
            "expires_at": expires.isoformat(),
        },
        "sampler_sha256": ANNUAL,
    }


def disposition(doc):
    marker = {
        "attempt": doc["challenge"],
        "correlation": doc["correlation"],
        "ordinal": 2,
        "worker": doc["original"],
        "revision": doc["model_revision"],
        "command": doc["command"],
    }
    span = {
        "correlation_id": doc["correlation"],
        "stage": "execute",
        "outcome": "cancelled",
        "duration_ms": 4,
    }
    keys = (
        "admissions",
        "active",
        "queued",
        "process_exited",
        "container_absent",
        "no_survivor",
        "device_idle",
        "route_disabled",
        "sender_fenced",
        "admitted_at",
        "withdrawn_at",
        "drained_at",
        "stopped_at",
        "idle_at",
    )
    return {"dispatch": marker, "span": span, "command": doc["command"]} | {k: doc[k] for k in keys}


def operator(doc, at):
    return {
        "receipt_sha256": sha256(encode(doc)).hexdigest(),
        "command": doc["command"],
        "replacement": doc["replacement"],
        "checked_at": doc["checked_at"],
        "clocks_agree": True,
        "retired": True,
        "service_identity_verified": True,
        "empty": True,
        "utc_now": at.isoformat(),
    }


def windows_order(source):
    # Windows test_termination places the observed command before replacement.
    keys = ("challenge", "correlation", "original", "command")
    return {k: source[k] for k in keys} | source


class PairedRetirement(TestCase):
    def setUp(self):
        self.now = datetime.now(UTC)
        source, trusted = evidence(ordinal=2, when=self.now)
        self.doc = windows_order(source)
        self.bound = Bound(
            Reservation(trusted.challenge, trusted.correlation, trusted.original, 2, BASELINE[0]),
            trusted.command,
        )
        self.observed = operator(self.doc, self.now)
        self.prior = disposition(self.doc)
        self.envelope = envelope(self.doc["replacement"], self.now + timedelta(seconds=280))
        self.fresh = self.envelope | {"restarted_at": self.doc["restarted_at"]}
        self.expires = self.now + timedelta(minutes=10)
        self.verified = self.before()
        self.probe = Probe(self.bound, self.verified.replacement, self.now)

    def before(self, *, prior=None, fresh=None, fenced=True):
        return withdrawal(
            self.bound,
            encode(prior or self.prior),
            encode(fresh or self.fresh),
            expires=self.expires,
            issued_at=self.now - timedelta(minutes=4),
            sender_fenced=fenced,
        )

    def after(self, *, doc=None, witness=None, probe=None, status=None):
        return self.verified.witness(
            probe or self.probe,
            encode(doc or self.doc),
            encode(witness or self.observed),
            issuer=ISSUER,
            status_at=status or self.now,
        )

    def test_matches_validator_and_both_failed_execution_labels(self):
        trust = self.after()
        report, expiry = validate(encode(self.doc), ISSUER, lambda _: trust)
        self.assertTrue(report.command == self.bound.command and expiry > self.now)
        self.assertEqual(
            self.before(prior=self.prior | {"span": dict(self.prior["span"], outcome="unavailable")}),
            self.verified,
        )
        self.assertEqual(
            resident(encode(self.envelope), expires=self.expires, minimum=240), self.verified.replacement
        )

    def test_refuse_runtime_drift_and_noncanonical_streams(self):
        runtime = self.envelope["runtime"]
        for variant in [
            self.envelope | {"extra": None},
            self.envelope | {"run_id": str(uuid4())},
            dict(reversed(list(self.envelope.items()))),
            self.envelope | {"sampler_sha256": "a" * 64},
            self.envelope | {"runtime": dict(runtime, engine="other")},
            self.envelope | {"runtime": dict(runtime, expires_at=self.now.isoformat())},
        ]:
            with self.assertRaises((Unavailable, ValueError)):
                resident(encode(variant), expires=self.expires)
        for suffix in (b" ", b"\r", b"{}", b"x" * 2048):
            with self.assertRaises((Unavailable, ValueError)):
                resident(encode(self.envelope) + suffix, expires=self.expires)
        with self.assertRaises(Unavailable):
            resident(encode(self.envelope), expires=self.now)

    def test_require_every_original_fence_before_a_probe(self):
        with self.assertRaises(Unavailable):
            self.before(fenced=False)
        for key in self.prior:
            if type(self.prior[key]) is bool:
                with self.subTest(key=key), self.assertRaises(Unavailable):
                    self.before(prior=self.prior | {key: 1})
        for change in (
            {"admissions": True},
            {"active": 1},
            {"queued": False},
            {"command": str(uuid4())},
            {"dispatch": dict(self.prior["dispatch"], ordinal=1)},
            {"span": dict(self.prior["span"], duration_ms=False)},
            {"span": dict(self.prior["span"], correlation_id=str(uuid4()))},
            {"span": dict(self.prior["span"], outcome="ok")},
            {"stopped_at": self.doc["admitted_at"]},
        ):
            with self.assertRaises(Unavailable):
                self.before(prior=self.prior | change)
        with self.assertRaises(Unavailable):
            self.before(fresh=self.fresh | {"restarted_at": self.doc["idle_at"]})
        with self.assertRaises(Unavailable):
            self.before(
                fresh=self.fresh | envelope(self.doc["original"], self.verified.replacement.expires_at)
            )

    def test_digest_is_insufficient_without_matching_prior_observations(self):
        for change in (
            {"active": False},
            {"transport": 1},
            {"replacement": str(uuid4())},
            {"proof": self.doc["command"]},
            {"extra": False},
            {"idle_at": self.doc["stopped_at"]},
            {"sender_fenced": False},
        ):
            doc = self.doc | change
            with self.assertRaises(Unavailable):
                self.after(doc=doc, witness=operator(doc, self.now))
        with self.assertRaises(Unavailable):
            self.after(
                probe=replace(
                    self.probe, runtime=replace(self.probe.runtime, run_id=UUID(self.doc["original"]))
                )
            )

    def test_missing_independent_checks_and_clock_disagreement_hold(self):
        for key, value in self.observed.items():
            wrong = 1 if type(value) is bool else str(uuid4())
            with self.subTest(key=key), self.assertRaises((Unavailable, ValueError)):
                self.after(witness=self.observed | {key: wrong})
        with self.assertRaises(Unavailable):
            self.after(status=self.now - timedelta(seconds=1))
        with self.assertRaises(Unavailable):
            self.after(
                witness=self.observed | {"utc_now": (self.now + timedelta(seconds=4)).isoformat()}
            )
