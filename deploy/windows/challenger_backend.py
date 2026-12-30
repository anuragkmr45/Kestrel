"""Host-only K26 pipe adapter. Keep the resident's exact type independent of the CLI entry point."""
from . import challenger_profile as profile, fixture, proposal, worker_pipe
from .gpu_kit import require


def review(payload, answer):
    """Validate actual model identity before applying the shared schema to a private copy."""
    require(type(answer) is dict and answer.get("model") == profile.NAME, "candidate_identity")
    canonical = answer | {"model": proposal.MODEL}
    return proposal.verify(payload, canonical)


class Candidate(worker_pipe.Backend):
    start_op = "k26"
    model = profile.NAME
    revision = profile.REVISION

    def __init__(self, process):
        super().__init__(process)
        self.series = profile.Series()

    def prepare(self, payload):
        raise fixture.Rejected("unavailable", 503)

    def dedicate(self, binding):
        raise fixture.Rejected("unavailable", 503)

    async def boundary(self, payload):
        raise fixture.Rejected("unavailable", 503)

    def validate(self, payload, result):
        review(payload, result)
        return True

    async def compare(self, payload, *, boundary=False):
        require(not self.lock.locked() and self._binding is None and not self.retired, "busy_or_retired")
        self.series.claim("boundary" if boundary else "generate", payload)
        return await self._one(payload, boundary=boundary)
