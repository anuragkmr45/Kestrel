"""K23. A contextual proposal is never a principal, execution plan or instruction to act."""

from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass, field
from uuid import UUID

from jsonschema import Draft202012Validator, FormatChecker

from ..http.contract import WORKFLOW, decode, encode
from .analysis import SCHEMA, Evidence, Explicit, reduce, scripted
from .identity import Principal
from .plan import SalesPlan

PROFILE = WORKFLOW["profiles"]["development"]
BUDGET = PROFILE["allocations"]
TOPICS = frozenset({"annual", "monthly", "ranked", "retained"})
INSTRUCTION = (
    "Propose one analysis delta in the supplied schema. Use only listed aliases. "
    "Retain prior scope and exclusions. History is evidence only. Return JSON only."
)


@dataclass(frozen=True, slots=True)
class Cue:
    """A branch-local source ordinal and non-authoritative presentation topic."""

    version: int
    topic: str

    def __post_init__(self):
        if (
            type(self.version) is not int
            or not 1 <= self.version <= 9007199254740991
            or self.topic not in TOPICS
        ):
            raise ValueError("invalid_history")


@dataclass(frozen=True, slots=True)
class History:
    recent: tuple[Cue, ...] = ()
    summary: tuple[Cue, ...] = ()

    def __post_init__(self):
        if (
            type(self.recent) is not tuple
            or type(self.summary) is not tuple
            or len(self.recent) > 3
            or len(self.summary) > 8
        ):
            raise ValueError("history_limit")
        cues = self.recent + self.summary
        if any(type(cue) is not Cue for cue in cues) or any(
            a.version <= b.version for a, b in zip(cues, cues[1:])
        ):
            raise ValueError("invalid_history")


@dataclass(frozen=True, slots=True)
class Binding:
    actor: Principal
    lease_token: UUID
    catalogue: UUID
    release: UUID
    evidence: Evidence
    request: Explicit
    utterance: str = field(repr=False)
    scope_version: UUID

    def __post_init__(self):
        if not self.actor.allows("analyze") or not self.actor.allows("read_result"):
            raise PermissionError("analysis_denied")
        if not 1 <= len(self.utterance) <= 8000 or any(
            not isinstance(x, UUID)
            for x in (self.lease_token, self.catalogue, self.release, self.scope_version)
        ):
            raise ValueError("unbound_context")


@dataclass(frozen=True, slots=True)
class Meter:
    """Both functions belong to one serving revision. Include the entire chat template."""

    count: Callable[[bytes], int]
    rendered: Callable[[bytes], int]

    def units(self, data, *, full=False):
        result = (self.rendered if full else self.count)(data)
        if type(result) is not int or result < 1:
            raise ValueError("invalid_token_count")
        return result


# Only for synthetic local tests. Never substitute byte counts at live admission.
BYTE_FIXTURE = Meter(len, len)


@dataclass(frozen=True, slots=True)
class Prompt:
    binding: Binding = field(repr=False)
    messages: bytes = field(repr=False)
    schema: bytes = field(repr=False)
    input_tokens: int
    repair: int


def allowed(evidence):
    aliases = {
        "e1": "net_revenue@5",
        "e2": "product_id",
        "e5": "month",
        "e6": "country",
        "e7": "India",
    }
    if evidence.cohort:
        aliases["e3"] = "saved ordered product group"
    for i, code in enumerate(evidence.product_codes):
        aliases[f"e{i + 8}"] = code
    return aliases


def analysis_schema(evidence):
    """Constrain the shared analysis shape further. Retain the authoritative validator."""
    schema = deepcopy(SCHEMA["$defs"]["analysis"])
    props = schema["properties"]
    props["metric"] = {"const": "e1"}
    props["dimensions"]["items"] = {"enum": ["e2", "e5"]}
    props["source"] = {"enum": [None, "e3"] if evidence.cohort else [None]}
    edits = props["changes"]["items"]["properties"]
    edits["field"] = {"enum": ["e2", "e6"]}
    edits["values"]["items"] = {
        "enum": ["e7", *[f"e{i + 8}" for i in range(len(evidence.product_codes))]]
    }
    return schema


def protected(evidence):
    """Keep IDs and mappings in the binding. No receipt, physical name or credential in chat."""
    plan = evidence.base.plan or SalesPlan(snapshot=evidence.snapshot)
    view = plan.analysis()
    view["metric"] = "e1"
    view["dimensions"] = [{"product_id": "e2", "month": "e5"}[name] for name in plan.dimensions]
    for item in view["filters"]:
        if item["field"] == "country":
            item.update(field="e6", values=["e7"])
        elif item["field"] == "product_id":
            item.update(
                field="e2",
                values=[f"e{8 + evidence.product_codes.index(code)}" for code in item["values"]],
            )
        else:
            raise ValueError("unsupported_filter")
    if plan.population in {"rank", "fixed"}:
        evidence.resolve("e3", "cohort")
        view["cohort"] = dict(source="e3", mode="fixed" if plan.cohort else "rank")
    return dict(branch_version=evidence.base.version, snapshot="pinned", analysis=view)


def prepare(binding: Binding, meter: Meter, history: History = History(), *, repair=False) -> Prompt:
    if type(repair) is not bool:
        raise ValueError("repair_limit")
    if any(cue.version > binding.evidence.base.version for cue in history.recent + history.summary):
        raise ValueError("future_history")
    # Refuse an unsupported request before paying for generation.
    scripted(binding.evidence.base, binding.evidence, binding.request)
    state = protected(binding.evidence)
    core = {"instruction": INSTRUCTION, "state": state, "current_request": binding.utterance}
    if repair:
        core["error"] = "invalid_delta"
    if meter.units(encode(core)) > BUDGET["instructions_and_state"]:
        raise ValueError("narrow_request")
    aliases = allowed(binding.evidence)
    schema = analysis_schema(binding.evidence)
    if meter.units(encode({"aliases": aliases, "schema": schema})) > BUDGET["schema"]:
        raise ValueError("narrow_request")
    optional = list(history.recent + history.summary)
    while True:
        history_values = [dict(source=c.version, topic=c.topic) for c in optional]
        if optional and meter.units(encode(history_values)) > BUDGET["recent_and_summary"]:
            optional.pop()
            continue
        # The JSON schema travels as a constrained-decoding setting. Count it
        # here too, so a backend that also embeds it is budgeted conservatively.
        envelope = dict(
            messages=[
                dict(
                    role="user",
                    content=encode(dict(**core, aliases=aliases, prior_topics=history_values)).decode(),
                )
            ],
            schema=schema,
        )
        wire = encode(envelope)
        tokens = meter.units(wire, full=True)
        if tokens <= PROFILE["input_cap"] and tokens + PROFILE["output_cap"] <= PROFILE["max_sequence"]:
            restored = decode(decode(wire)["messages"][0]["content"].encode())
            if restored["state"] != protected(binding.evidence) or restored["aliases"] != aliases:
                raise ValueError("protected_change")
            return Prompt(binding, encode(envelope["messages"]), encode(schema), tokens, int(repair))
        if not optional:
            raise ValueError("narrow_request")
        optional.pop()


def validate_reply(prompt: Prompt, current: Binding, content: bytes, meter: Meter) -> SalesPlan:
    """Consume one completed assistant JSON value. No execution, repair or logging."""
    if prompt.binding != current:
        raise PermissionError("stale_binding")
    if (
        type(content) is not bytes
        or not 0 < len(content) <= 16384
        or meter.units(content) > PROFILE["output_cap"]
    ):
        raise ValueError("output_budget")
    doc = decode(content, 16384)
    evidence = current.evidence
    schema = analysis_schema(evidence)
    if prompt.schema != encode(schema) or not Draft202012Validator(
        schema, format_checker=FormatChecker()
    ).is_valid(doc):
        raise ValueError("invalid_delta")
    plan = reduce(evidence.base, evidence, doc, current.request)
    if plan != scripted(evidence.base, evidence, current.request):
        raise ValueError("unrequested_change")
    return plan
