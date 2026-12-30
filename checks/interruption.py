"""K24 worker and replacement transports for a separately authorized drill.

No provisioning, operator credentials, database access, retirement or CLI.
An original must be bound by the independent operator before its one POST.
A replacement can only probe. Neither can return a model answer to the graph.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import Lock
from time import monotonic
from uuid import UUID, uuid4

from checks.model_meter import FROZEN
from checks.one_turn import SingleTurn
from checks.ordered import TrialGrant, require
from checks.paired_command import Bound
from src.kestrel.adapters.inference.analysis import AnalysisClient, Runtime
from src.kestrel.adapters.inference.private import Credential, TurnBudget, Unavailable
from src.kestrel.control.termination import Observation
from src.kestrel.worker.model import ModelRoute, Reservation

# MAC-K21-002 includes a single trailing LF in the fixture, never on the wire.
_PIN = "ca0863f4f41dc646362f1f368ae89f2678b41c853eae5ead818578bf1bf663cc"


class _Trial(SingleTurn):
    def _received(self, raw):
        # A late or unexpectedly complete reply fails this drill. Stop inside
        # admission without inspecting it, retrying or reaching SQL.
        raise Unavailable("interruption_missed")


class Original:
    """The worker signals readiness only. Its operator independently reads PG17."""

    def __init__(
        self,
        grant: TrialGrant,
        identity: Callable[[], Credential],
        correlation: UUID,
        *,
        confirm: Callable[[], bool],
    ):
        self._channel = channel = _Trial(
            grant, identity, correlation, request_digest=bytes.fromhex(_PIN)
        )
        self._turn = correlation
        self._claimed = Lock()
        self._reserved = None

        def register(r):
            require(
                self._claimed.acquire(blocking=False)
                and channel.phase == "pending"
                and type(r) is Reservation
                and r
                == Reservation(
                    r.challenge, correlation, channel.runtime.run_id, 2, channel.runtime.model_revision
                )
                and type(r.challenge) is UUID
                and r.challenge.version == 4
                and r.challenge not in (correlation, channel.runtime.run_id)
                and type(r.transport) is int
                and confirm() is True
            )
            channel._still_authorized(channel.original)
            self._reserved = r
            return True

        self.route = ModelRoute(lambda: AnalysisClient(channel, grant.check, FROZEN), register)

    def pending(self) -> Reservation:
        """Evidence for comparison only. A transport failure never proves a kill."""
        require(
            self._reserved is not None
            and self._channel.phase == "held"
            and not self._channel.returned
            and self._channel.unsettled == self._turn
            and self._channel.observed(("resolve", "ok"), ("execute", "error"))
        )
        return self._reserved


@dataclass(frozen=True, slots=True, repr=False)
class Probe:
    bound: Bound
    runtime: Runtime
    at: datetime

    def witness(self, marker: bytes, observed: Observation) -> Observation:
        """Bind an independent observation to the actual replacement probe."""
        matched = self.bound.witness(marker, observed)
        require(
            matched.replacement == self.runtime.run_id
            and matched.runtime == self.runtime
            and matched.probe_at == self.at
        )
        return matched


class Replacement:
    """Construct only after an independent operator confirms original retirement."""

    def __init__(self, bound: Bound, grant: TrialGrant, identity: Callable[[], Credential]):
        require(type(bound) is Bound and type(grant) is TrialGrant)
        r = bound.reservation
        known = {r.run_id, r.challenge, r.correlation, bound.command}
        correlation = uuid4()
        require(len(known) == 4 and correlation not in known and grant.check().run_id not in known)
        self._channel = _Trial(grant, identity, correlation, request_digest=None)
        self._grant = grant
        self._bound = bound
        self._used = Lock()

    async def once(self) -> Probe:
        require(self._used.acquire(blocking=False))
        channel = self._channel
        client = AnalysisClient(channel, self._grant.check, FROZEN)
        budget = TurnBudget(channel.correlation, monotonic() + 3)
        await client.probe(budget)
        client.require_runtime(channel.runtime)
        require(
            channel.phase == "complete" and budget.attempts == 1 and channel.observed(("resolve", "ok"))
        )
        return Probe(self._bound, channel.runtime, datetime.now(UTC))
