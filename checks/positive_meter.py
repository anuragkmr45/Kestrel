"""K25 preflight. Bind measured counts to the actual deterministic branch.

No oracle, rendering, model access or timing estimate. The byte counter here
is restricted to collecting the offline comparison, never live admission.
"""

from hashlib import sha256

from checks.model_meter import FROZEN
from checks.positive import Requests
from src.kestrel.adapters.inference.projection import project
from src.kestrel.domain.proposal import Cue, History, Meter, Prompt, prepare
from src.kestrel.http.contract import decode

# MAC-K25-004. Position first, compact UTF-8, LF after each of seven inputs.
SECTIONS = "fd2aa3f3adfd4af9839dad09335bc9d78a00338f304136e39062b495f0ecafb9"
# prepare: core, aliases, topics, template. project: core, recent, template.
_FULL = (False, False, False, True, False, False, True)
# GPU-K25-008 columns 1–5 and GPU-K25-004 columns 6–7. The two chat
# templates include the generation prefix. Other columns use no special tokens.
_TOKENS = (
    (166, 297, 11, 226, 80, 29, 402),
    (166, 297, 19, 234, 80, 39, 412),
    (164, 297, 27, 240, 78, 47, 420),
    (165, 297, 27, 241, 79, 48, 421),
    (165, 297, 27, 241, 79, 48, 421),
    (165, 297, 27, 241, 79, 48, 421),
    (166, 297, 27, 242, 80, 49, 422),
    (168, 297, 67, 284, 82, 101, 474),
    (167, 297, 67, 283, 81, 100, 473),
    (170, 297, 68, 288, 84, 104, 477),
)
# Compact 2025 proposals. The same eight possible replies are metered at
# every position, including the four 2024 forms from MAC-K21-006. Only the
# semantic validator binds the requested year. No target enters the sampler.
_ADDITIONAL = {
    "a7993676b81c8a3a5496170882fb4616da373437e10fd683e1faa01dec2938bf": 65,
    "edcc35b2d2bc5954e5b610abadb7b789f7061bcb52536f3c439309062eb15884": 65,
    "2b5db4fa747e35930d326ddf1d234f3601d7c6ef953e93b0629b8cce3e4954fb": 63,
    "e15e6db84c50bfe292d24435a559c75533fcaa267ac7eb71f9c963d97a568d6a": 63,
}


class Preflight:
    """Compare all ten approved positions before using even the first measurement."""

    def __init__(self):
        self._requests = Requests()
        self._digest = sha256()
        self._inputs = []
        self._packets = []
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
        self._packets.append(sha256(packet.wire + b"\n").digest())
        self._inputs.append(tuple(self._pending))
        self._pending.clear()
        return packet

    def verify(self):
        self._check(
            not self._pending
            and len(self._inputs) == len(self._packets) == 10
            and self._digest.hexdigest() == SECTIONS
        )
        self._requests.verify()
        return tuple(self._inputs)

    def request_digest(self, position: int) -> bytes:
        self._check(type(position) is int and 1 <= position <= len(_TOKENS))
        self.verify()
        return self._packets[position - 1]

    def meter(self, position: int) -> Meter:
        """Return only exact measurements for one fully verified P01–P10 position."""
        self._check(type(position) is int and 1 <= position <= len(_TOKENS))
        inputs = self.verify()[position - 1]
        counts = dict(zip(zip(_FULL, inputs, strict=True), _TOKENS[position - 1], strict=True))
        self._check(len(counts) == len(_FULL))

        def measured(data, *, full=False):
            if type(data) is bytes and 0 < len(data) <= 4096:
                digest = sha256(data)
                value = counts.get((full, digest.digest()))
                if value is not None:
                    return value
                if not full and data.startswith((b'["net_revenue",', b'{"action":"analysis",')):
                    if (value := _ADDITIONAL.get(digest.hexdigest())) is not None:
                        return value
                    # Only the two independently measured catalogue paths and
                    # compact answers can use K21's exact fingerprint lookup.
                    return FROZEN.units(data)
            raise ValueError("unmeasured_positive_input")

        return Meter(measured, lambda raw: measured(raw, full=True))
