"""K25 preflight. Hash metering inputs from the actual deterministic branch.

No oracle, rendering, model access or timing estimate. The byte counter here
is restricted to collecting the offline comparison, never live admission.
"""

from hashlib import sha256

from checks.positive import Requests
from src.kestrel.adapters.inference.projection import project
from src.kestrel.domain.proposal import Cue, History, Meter, Prompt, prepare
from src.kestrel.http.contract import decode

# MAC-K25-004. Position first, compact UTF-8, LF after each of seven inputs.
SECTIONS = "fd2aa3f3adfd4af9839dad09335bc9d78a00338f304136e39062b495f0ecafb9"
# prepare: core, aliases, topics, template. project: core, recent, template.
_FULL = (False, False, False, True, False, False, True)


class Preflight:
    """Compare all ten approved positions before using even the first measurement."""

    def __init__(self):
        self._requests = Requests()
        self._digest = sha256()
        self._inputs = []
        self._pending = []
        self._held = False
        self._capture = Meter(self._add, lambda data: self._add(data, full=True))

    def _check(self, ok):
        if self._held or not ok:
            self._held = True
            raise ValueError("positive_meter_drift")

    def _add(self, data, *, full=False):
        index = len(self._pending)
        self._check(
            index < len(_FULL)
            and len(self._inputs) < 10
            and _FULL[index] is full
            and type(data) is bytes
            and 0 < len(data) <= 4096
            and b"\n" not in data
        )
        self._digest.update(data + b"\n")
        self._pending.append(sha256(data).digest())
        return len(data)

    def project(self, prompt: Prompt):
        # Recompute the metered sections of the issued prompt. Do not
        # reconstruct a branch or read the reference answers.
        data = decode(decode(prompt.messages)[0]["content"].encode())
        cues = tuple(Cue(item["source"], item["topic"]) for item in data["prior_topics"])
        rebuilt = prepare(prompt.binding, self._capture, History(cues[:3], cues[3:]))
        self._check(rebuilt == prompt and len(self._pending) == 4)
        packet = project(prompt, self._capture)
        self._check(len(self._pending) == len(_FULL))
        self._requests.add(packet.wire)
        self._inputs.append(tuple(self._pending))
        self._pending.clear()
        return packet

    def verify(self):
        self._check(
            not self._pending and len(self._inputs) == 10 and self._digest.hexdigest() == SECTIONS
        )
        self._requests.verify()
        return tuple(self._inputs)
