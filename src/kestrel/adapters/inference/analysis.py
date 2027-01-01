"""Private K21 analysis client. Unwired until a reviewed deployment supplies identity and meter."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from time import monotonic
from uuid import UUID

from jsonschema import Draft202012Validator

from ...domain.proposal import Meter, Prompt
from ...http.contract import decode
from .private import Client, TurnBudget, Unavailable, remaining
from .projection import LIVE_HEALTH, project, read_output, year_decoder

# Pinned by the paired Windows receiver and the CPU rendering review (939b219).
BASELINE = (
    "851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a",
    "5f9e4d4901a92b997e463c1f46055088b6cca5ca61a6522d1b9f64c4bb81cb42",
    "a585dec894e63da457d9440ec6aa7caa16d20860",
    "0.33.0",
)


@dataclass(frozen=True, slots=True)
class Runtime:
    """Trusted deployment observation independent of the remote HTTP health body."""

    model_revision: str
    tokenizer_sha256: str
    template_blob: str
    engine: str
    expires_at: datetime
    run_id: UUID | None = None

    def verify(self):
        if (
            (self.model_revision, self.tokenizer_sha256, self.template_blob, self.engine) != BASELINE
            or not self.expires_at.tzinfo
            or self.expires_at <= datetime.now(UTC)
        ):
            raise Unavailable("unqualified_runtime")


class AnalysisClient:
    """A failed or stale probe removes eligibility. No automatic model switch."""

    runtime_type = Runtime
    health = LIVE_HEALTH

    def __init__(self, channel: Client, observe: Callable[[], Runtime], meter: Meter):
        self.channel = channel
        self.observe = observe
        self.meter = meter
        self._valid_until = 0.0
        self._runtime: Runtime | None = None

    def _verify(self):
        runtime = self.observe()
        if runtime is None or runtime != self._runtime or monotonic() >= self._valid_until:
            raise Unavailable("probe_required")
        runtime.verify()

    def require_runtime(self, expected: Runtime):
        self._verify()
        if expected != self._runtime:
            raise Unavailable("unqualified_runtime")

    async def probe(self, budget: TurnBudget):
        self._runtime = None
        self._valid_until = 0.0
        cutoff = min(budget.deadline, monotonic() + 3)
        runtime = self.observe()
        if type(runtime) is not self.runtime_type:
            raise Unavailable("unqualified_runtime")
        runtime.verify()

        def ready(raw):
            try:
                doc = decode(raw, 1024)
            except ValueError:
                raise Unavailable("invalid_health") from None
            if (
                doc != self.health
                or doc.get("ready") is not True
                or doc.get("synthetic") is not self.health["synthetic"]
            ):
                raise Unavailable("invalid_health")

        await self.channel._call(budget, None, cutoff, ready)
        if self.observe() != runtime or self.channel.unsettled:
            raise Unavailable("unqualified_runtime")
        runtime.verify()
        remaining(cutoff)
        self._runtime = runtime
        self._valid_until = monotonic() + 30

    async def propose(self, budget: TurnBudget, prompt: Prompt):
        # Only this decoder subset has passed the paired grammar review.
        # No live factory or implicit activation. Worker rebinds the result.
        cutoff = min(budget.deadline, monotonic() + 15)
        decoder = Draft202012Validator(year_decoder(prompt))
        self._verify()
        if self.channel.unsettled or budget.uncertain:
            raise Unavailable("reconciliation_required")
        if self.channel._slot.locked():
            raise Unavailable("capacity")
        async with self.channel._slot:
            call = project(prompt, self.meter)

            def parse(raw):
                try:
                    content = read_output(call, raw, self.meter)
                    if not decoder.is_valid(decode(content, 8192)):
                        raise ValueError("decoder_mismatch")
                    return content
                except ValueError as exc:
                    code = "incomplete" if str(exc) == "malformed_json" else "invalid_completion"
                    raise Unavailable(code) from None

            self._verify()
            remaining(cutoff)
            try:
                content = await self.channel._call(budget, call.wire, cutoff, parse)
                self._verify()
                remaining(cutoff)
                return content
            except BaseException:
                self._runtime = None
                self._valid_until = 0.0
                raise
