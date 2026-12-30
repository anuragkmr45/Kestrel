"""Mac operator for exactly one browser period correction, never an open proxy.

The disposable worker sends only a request fingerprint and opaque IDs. This
operator independently checks its real PostgreSQL reservation. The only
eligible wire bytes come from the reviewed K21 fixture. Secrets stay here.
"""

from base64 import b64encode
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from time import monotonic
from uuid import UUID

from checks.browser_worker import PIN, REPLY
from checks.one_turn import SingleTurn
from checks.ordered import TrialGrant, require, uuid4_text
from checks.positive_delivery import Delivery, Receipt
from src.kestrel.adapters.inference.analysis import BASELINE
from src.kestrel.adapters.inference.private import TurnBudget
from src.kestrel.http.contract import ROOT, decode, encode


class _Transport(SingleTurn):
    def _received(self, raw):
        # The worker parses these same bytes before marking a journal entry answered.
        return raw


class BrowserDelivery(Delivery):
    __slots__ = ()
    positions = 1


@dataclass(slots=True, repr=False)
class _Record:
    """Transport witness. Only the worker writes the actual ledger."""

    check: Callable[[], tuple[Receipt, ...]]
    ticket: UUID | None = None
    probe: UUID | None = None
    issued: bool = False
    outcome: str | None = None

    def begin(self, generation):
        require(not self.issued and self.outcome is None)
        rows = self.check()
        if not generation:
            require(self.probe is None and self.ticket is None and len(rows) == 1)
            self.probe = rows[0].attempt
            return None
        require(
            self.ticket is not None
            and self.probe is not None
            and len(rows) == 2
            and self.ticket == rows[1].attempt
            and self.probe == rows[0].attempt
            and rows[1].status == "issued"
        )
        self.issued = True
        return self.ticket

    def finish(self, key, outcome):
        require(self.issued and self.outcome is None and key == self.ticket)
        self.outcome = outcome


class Operator:
    def __init__(self, grant: TrialGrant, identity, inspect):
        require(type(grant) is TrialGrant)
        self.grant = grant
        self.runtime = grant.check()
        self.identity = identity
        self.inspect = inspect
        self.turn = self.key = self.transport = self.budget = None
        self.record = _Record(self._read)
        self.held = False
        with (ROOT / "eval/memory/v1/adapter.json").open("rb") as stream:
            data = stream.read(476)
        require(len(data) == 475 and data.endswith(b"\n") and sha256(data).hexdigest() == PIN)
        self.wire = data[:-1]

    def _read(self, final=False):
        rows = self.inspect(self.turn, self.key, final)
        require(type(rows) is tuple and 1 <= len(rows) <= 2)
        for index, row in enumerate(rows, 1):
            require(
                type(row) is Receipt
                and row.position == 1
                and row.transport == index
                and row.runtime == self.runtime.run_id
                and row.correlation == self.key
                and row.attempt != self.turn
            )
            row.private()
        require(len({row.attempt for row in rows}) == len(rows))
        return rows

    def current(self):
        require(self.grant.check() == self.runtime)
        if self.transport:
            self.transport._still_authorized(self.transport.original)

    async def respond(self, message):
        require(not self.held)
        self.held = True
        self.current()
        packet = decode(message, 512)
        require(type(packet) is dict and message == encode(packet, 512))
        if self.transport is None:
            require(packet["action"] == "authority")
            require(uuid4_text(packet["turn"]) and uuid4_text(packet["key"]))
            self.turn, self.key = UUID(packet["turn"]), UUID(packet["key"])
            require(len({self.turn, self.key, self.runtime.run_id}) == 3)
            self.transport = _Transport(
                self.grant, self.identity, self.key, request_digest=bytes.fromhex(PIN)
            )
            self.budget = TurnBudget(self.key, monotonic() + 25, journal=self.record)
        action = packet["action"]
        expected = {"action": action, "turn": str(self.turn), "key": str(self.key)}
        if action == "authority":
            require(packet == expected)
            raw = encode(
                {
                    "run": str(self.runtime.run_id),
                    "expires": self.runtime.expires_at.isoformat(),
                    "identity": list(BASELINE),
                },
                1024,
            )
        else:
            expected.update(run=str(self.runtime.run_id))
            body = None
            if action == "generate":
                require(self.record.ticket is None)
                require(uuid4_text(packet["attempt"]))
                self.record.ticket = UUID(packet["attempt"])
                expected.update(attempt=str(self.record.ticket), digest=PIN)
                body = self.wire
            require(action in {"health", "generate"} and packet == expected)
            deadline = min(self.budget.deadline, monotonic() + (15 if body else 3))
            raw = await self.transport._call(self.budget, body, deadline, lambda data: data)
        self.current()
        response = encode(
            {"for": sha256(message).hexdigest(), "data": b64encode(raw).decode("ascii")}, REPLY
        )
        self.held = False
        return response

    def finish(self):
        require(not self.held)
        self.held = True
        self.current()
        c = self.transport
        require(
            c is not None
            and c.phase == "complete"
            and c.returned
            and not c.unsettled
            and c.observed(("resolve", "ok"), ("execute", "ok"))
            and self.record.outcome == "answered"
            and self.budget.answered == self.record.ticket
        )
        rows = self._read(True)
        require(
            len(rows) == 2
            and rows[0].attempt == self.record.probe
            and rows[1].attempt == self.record.ticket
            and rows[1].status == "answered"
        )
        self.current()
        return BrowserDelivery(self.runtime.run_id, rows, True)
