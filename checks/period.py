"""K23 synthetic development family. Match GPU-K23-004 without using the Windows renderer."""

from hashlib import sha256

from src.kestrel.adapters.inference.projection import project
from src.kestrel.domain.plan import period
from src.kestrel.domain.proposal import BYTE_FIXTURE
from src.kestrel.http.contract import ROOT, decode, encode

FROZEN = "265dd39d319c6ea89efee1ff114433e4554e04ff4fb68da7fd8ee9ebf86b7182"
DECODER = "7305c8ac0614e7769cb1cbab7e2de92061bb481d20695ed4d377db61e363a453"
ANNUAL = "ed2e1b2f24d238366552f79030e566519aeefa17ff0146816a9ad714c10e7dc5"
VARIANTS = (
    ("en", "Keep these filters for 2024."),
    ("en", "Please keep these filters for 2024."),
    ("en", "Keep the same filters for 2024."),
    ("en", "Retain these filters for 2024."),
    ("en", "Reuse these filters for 2024."),
    ("en", "Apply these filters for 2024."),
    ("en", "For 2024, keep these filters."),
    ("hi_en", "2024 ke liye ye filters rakho."),
    ("hi_en", "Same filters 2024 ke liye rakhiye."),
    ("hi", "2024 के लिए यही फ़िल्टर रखें।"),
)


def review_sampler(observed: str):
    """GPU-K23-010. Independent offline comparison, never a request schema.

    Verify the sampler separately from the original renderer and validator.
    The only input is a digest from an independently authenticated observation.
    """
    with (ROOT / "eval/memory/v1/decoder.json").open("rb") as stream:
        original = stream.read(678)
    if len(original) != 677 or sha256(original).hexdigest() != DECODER:
        raise ValueError("decoder_drift")
    schema = decode(original)
    fields = schema["properties"]
    dates = fields["period"]
    alternatives = []
    for year in (2024, 2025):
        required = {name: {"const": date} for name, date in period(year).items()}
        alternatives.append(dates | {"properties": required})
    fields["period"] = {"anyOf": alternatives}
    fields["population"] = {"enum": ["inherit", "all_permitted"]}
    fields["comparison"] = {"enum": ["none", "inherit"]}
    fields["top_n"] = {"enum": [None]}
    raw = encode(schema)
    if (
        type(observed) is not str
        or observed != ANNUAL
        or len(raw) != 769
        or sha256(raw).hexdigest() != observed
    ):
        raise ValueError("sampler_drift")
    return schema


class PeriodReplay:
    """Hash the adapter's actual bytes in order. Never store prompts or identifiers."""

    def __init__(self):
        self._digest = sha256()
        self._count = 0

    def observe(self, prompt):
        if self._count >= 109:
            raise ValueError("extra_projection")
        if self._count < 99:
            group, position, language = "history", self._count + 2, "en"
            target = 2024 + position % 2
        else:
            group, position, target = "languages", self._count - 98, 2024
            language = VARIANTS[position - 1][0]
        wire = project(prompt, BYTE_FIXTURE).wire
        self._digest.update(encode([group, position, language, target, decode(wire)]) + b"\n")
        self._count += 1

    def verify(self):
        if self._count != 109 or self._digest.hexdigest() != FROZEN:
            raise ValueError("period_projection_drift")
