"""MAC-K24-002. The operator attestation is supplied through a separate trusted input."""

import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

from src.kestrel.adapters.inference.analysis import BASELINE, Runtime
from src.kestrel.adapters.inference.private import Unavailable
from src.kestrel.control.termination import Observation, validate
from src.kestrel.http.contract import encode

ISSUER = "isolated-operator"


def evidence(*, challenge=None, correlation=None, original=None, ordinal=1, when=None):
    now = when or datetime.now(UTC)
    ids = dict(
        challenge=challenge or uuid4(),
        correlation=correlation or uuid4(),
        original=original or uuid4(),
        replacement=uuid4(),
        command=uuid4(),
    )
    doc = {key: str(value) for key, value in ids.items()}
    doc.update(
        proof=str(uuid4()),
        model_revision=BASELINE[0],
        transport=ordinal,
        admissions=1,
        active=0,
        queued=0,
        process_exited=True,
        container_absent=True,
        no_survivor=True,
        device_idle=True,
        route_disabled=True,
        sender_fenced=True,
    )
    for i, name in enumerate(
        (
            "admitted_at",
            "withdrawn_at",
            "drained_at",
            "stopped_at",
            "idle_at",
            "restarted_at",
            "checked_at",
        )
    ):
        doc[name] = (now - timedelta(microseconds=6 - i)).isoformat()
    view = Observation(
        **ids,
        issuer=ISSUER,
        receipt_sha256=sha256(encode(doc)).digest(),
        transport=ordinal,
        runtime=Runtime(*BASELINE, now + timedelta(minutes=5), run_id=ids["replacement"]),
        probe_at=now,
        retired=True,
        service_identity_verified=True,
        empty=True,
    )
    return doc, view


class Termination(unittest.TestCase):
    def test_ordered_receipt_and_fresh_independent_observation(self):
        doc, view = evidence()
        receipt, _ = validate(encode(doc), ISSUER, lambda challenge: view)
        self.assertEqual(receipt.original, view.original)
        for change in (
            dict(issuer="different"),
            dict(receipt_sha256=b""),
            dict(challenge=uuid4()),
            dict(original=uuid4()),
            dict(correlation=uuid4()),
            dict(replacement=uuid4()),
            dict(transport=2),
            dict(command=uuid4()),
            dict(retired=False),
            dict(service_identity_verified=False),
            dict(empty=False),
            dict(probe_at=view.probe_at - timedelta(seconds=1)),
            dict(runtime=replace(view.runtime, run_id=uuid4())),
        ):
            with self.subTest(field=list(change)), self.assertRaises(PermissionError):
                validate(encode(doc), ISSUER, lambda _: replace(view, **change))
        with self.assertRaises(Unavailable):
            validate(
                encode(doc),
                ISSUER,
                lambda _: replace(view, runtime=replace(view.runtime, engine="different")),
            )
        for delta in (-31, 30):
            old, obs = evidence(when=datetime.now(UTC) + timedelta(seconds=delta))
            with self.assertRaisesRegex(PermissionError, "stale_termination"):
                validate(encode(old), ISSUER, lambda _: obs)

    def test_incomplete_or_contradictory_evidence(self):
        doc, view = evidence()
        for field in (
            "process_exited",
            "container_absent",
            "no_survivor",
            "device_idle",
            "route_disabled",
            "sender_fenced",
        ):
            with (
                self.subTest(field=field),
                self.assertRaisesRegex(PermissionError, "incomplete_termination"),
            ):
                validate(encode(doc | {field: False}), ISSUER, lambda _: view)
        for change in (
            dict(original=doc["replacement"]),
            dict(model_revision="0" * 40),
            dict(stopped_at=doc["checked_at"]),
            dict(idle_at=doc["restarted_at"]),
        ):
            with self.assertRaisesRegex(PermissionError, "incomplete_termination"):
                validate(encode(doc | change), ISSUER, lambda _: view)
        for wire in (
            b'{"active":0,' + encode(doc)[1:],
            b" " * 4097,
            b"{}",
            *(
                encode(doc | v)
                for v in (
                    dict(active=1),
                    dict(queued=1),
                    dict(admissions=True),
                    dict(admissions=2),
                    dict(service_identity=True),
                    dict(sender_fenced=1),
                    dict(checked_at="2026-01-01T12:30:11"),
                    dict(transport=0),
                )
            ),
        ):
            with self.assertRaisesRegex(ValueError, "invalid_termination"):
                validate(wire, ISSUER, lambda _: view)
