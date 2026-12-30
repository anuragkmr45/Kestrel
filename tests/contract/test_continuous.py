"""Independent clocks and closed frame sets. No live access or time changes."""

import unittest
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

from apps.interactive.wire import MASK
from checks.continuous import RESIDENT_POLICY, Control, Window
from src.kestrel.adapters.inference.analysis import BASELINE
from src.kestrel.adapters.inference.private import Unavailable
from src.kestrel.http.contract import decode, encode


class Framed:
    def __init__(self, run):
        self.run = run
        self.reply = None
        self.calls = []
        self.count = 0
        self.pairs = sha256()

    def write(self, payload):
        message = decode(payload)
        kind = message["op"]
        self.calls.append(kind)
        epoch = message["epoch"]
        if kind == "ping":
            self.reply = {
                "op": "pong",
                "epoch": epoch,
                "run_id": self.run,
                "health": self.count,
                "dispatches": self.count,
                "successes": self.count,
                "pairs_sha256": self.pairs.hexdigest(),
                "idle": True,
            }
        if kind == "issue":
            self.reply = {
                "op": "online",
                "epoch": epoch,
                "expires_at": message["bundle"]["end"],
                "run_id": self.run,
            }
        if kind == "commit":
            now = datetime.now(UTC)
            self.reply = {
                "op": "active",
                "epoch": epoch,
                "start": now.isoformat(),
                "end": (now + timedelta(hours=6)).isoformat(),
            }
        if kind == "revoke":
            self.reply = {"op": "stopping", "epoch": epoch}
        return len(payload)

    def flush(self):
        pass

    def readline(self, limit):
        return encode(self.reply, limit - 1) + b"\n"


class ControlTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now = datetime.now(UTC)
        run = str(uuid4())
        self.stream = Framed(run)
        self.opener = {
            "op": "open",
            "run_id": run,
            "csr": "development",
            "utc": self.now.isoformat(),
            "sampler_sha256": RESIDENT_POLICY,
            "runtime": {
                "run_id": run,
                **dict(
                    zip(
                        ("model_revision", "tokenizer_sha256", "template_blob", "engine"),
                        BASELINE,
                        strict=True,
                    )
                ),
            },
        }
        self.window = Window(self.now + timedelta(hours=6, minutes=12))
        self.allowed = True
        self.service = Control(self.stream, self.opener, self.window, lambda: self.allowed)
        self.proof = {"browser": True, "sql": True, "follow_up": True, "reopened": True}

    async def issue(self):
        expiry = datetime.now(UTC) + timedelta(seconds=840)
        await self.service.issue({"end": expiry.isoformat()}, expiry)

    def add(self):
        key = str(uuid4())
        self.stream.pairs.update((key + "\n").encode("ascii"))
        self.stream.count += 1
        self.service.ledger.add(key)

    async def test_continuity(self):
        await self.issue()
        await self.service.ping(idle=True)
        with self.assertRaises(Unavailable):
            await self.service.commit(self.proof)
        self.add()
        await self.issue()
        self.add()
        with self.assertRaises(Unavailable):
            await self.service.commit({**self.proof, "sql": False})
        await self.service.commit(self.proof)
        fixed = self.window.end
        with self.assertRaises(Unavailable):
            await self.service.commit(self.proof)
        for _ in range(13):
            self.add()
        await self.issue()
        self.assertEqual(self.service.ledger.count, 15)
        self.assertEqual(fixed, self.window.end)
        self.assertEqual(self.window.end - self.window.start, timedelta(hours=6))
        await self.service.revoke()
        self.assertFalse(self.service.current())

    async def arm_resident(self):
        await self.issue()
        self.add()
        await self.issue()
        self.add()
        with self.assertRaises(Unavailable):
            await self.service.rejected(str(uuid4()), 3, 2)
        await self.service.commit(self.proof)

    async def test_independently_tagged_rejections_with_next_answers(self):
        await self.arm_resident()
        for index in range(7):
            key = str(uuid4())
            position = self.stream.count + 1
            for ordinal, epoch in ((position + 1, 2), (position, 1), (position, True)):
                with self.assertRaises(Unavailable):
                    await self.service.rejected(key, ordinal, epoch)
            self.stream.count += 1
            self.stream.pairs.update(("rejected:" + key + "\n").encode("ascii"))
            await self.service.rejected(key, position, 2)
            self.assertEqual(self.stream.calls[-1], "ping")
            self.assertTrue(self.service.current())
            self.assertEqual(self.service.ledger.rejected, index + 1)
            if index % 2:
                self.add()
        self.add()
        await self.issue()
        self.assertEqual(self.service.ledger.count, 13)
        self.assertEqual(self.service.ledger.rejected, 7)
        self.assertEqual(self.service.epoch, 3)

    async def test_untagged_digest_revokes_instead_of_accepting_failure(self):
        await self.arm_resident()
        key = str(uuid4())
        self.stream.pairs.update((key + "\n").encode("ascii"))
        self.stream.count += 1
        before = len(self.stream.calls)
        with self.assertRaises(Unavailable):
            await self.service.rejected(key, 3, 2)
        self.assertFalse(self.service.current())
        with self.assertRaises(Unavailable):
            await self.service.ping()
        self.assertEqual(self.stream.calls[before:], ["ping"])

    async def test_identity_loss_and_digest(self):
        for patch in (
            {"sampler_sha256": "0" * 64},
            {"sampler_sha256": MASK},
            # The previous resident remains pinned in its own immutable process.
            {"sampler_sha256": "4547be459dfa21e0443be66f4dc613a7f1675814fcdec5570b17a5cfb6ec3136"},
            {"run_id": str(uuid4())},
            {"extra": True},
            {"utc": (self.now - timedelta(minutes=1)).isoformat()},
        ):
            with self.assertRaises(Unavailable):
                Control(self.stream, {**self.opener, **patch}, self.window, lambda: True)
        await self.issue()
        self.add()
        self.stream.pairs.update(b"x")
        with self.assertRaises(Unavailable):
            await self.service.ping(idle=True)
        self.allowed = False
        with self.assertRaises(Unavailable):
            await self.service.ping()

    async def test_no_replay(self):
        await self.issue()
        self.stream.readline = lambda _: b'{"op":"pong","op":"pong"}\n'
        with self.assertRaises(ValueError):
            await self.service.ping()
        self.assertFalse(self.service.current())
        self.assertEqual(self.stream.calls, ["issue", "ping"])

    def test_both_clocks(self):
        for wall, elapsed in ((21600, 10), (-100, 21600), (21610, 21610)):
            offset = [0, 0]
            lease = Window(
                self.now + timedelta(hours=6, minutes=6),
                utc=lambda offset=offset: self.now + timedelta(seconds=offset[0]),
                tick=lambda offset=offset: offset[1],
            )
            stamp = {
                "op": "active",
                "epoch": 2,
                "start": self.now.isoformat(),
                "end": (self.now + timedelta(seconds=21600)).isoformat(),
            }
            with self.assertRaises(Unavailable):
                lease.arm({**stamp, "end": (self.now + timedelta(seconds=21601)).isoformat()}, 2)
            lease.arm(stamp, 2)
            offset[:] = [wall, elapsed]
            self.assertLessEqual(lease.remaining(), 0)
            with self.assertRaises(Unavailable):
                lease.arm(stamp, 2)
