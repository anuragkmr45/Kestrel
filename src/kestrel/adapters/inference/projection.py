"""GPU-K21-001 offline projection. The private adapter owns model-specific rendering."""

import re
from dataclasses import dataclass
from typing import Literal

from pydantic import Field, ValidationError

from ...domain.proposal import Cue, History, Meter, Prompt, analysis_schema, protected, validate_reply
from ...http.contract import WORKFLOW, InvalidWire, decode, encode
from .fixture import Choice, Strict

MODEL = "kestrel-4b"
PROFILE = WORKFLOW["profiles"]["development"]
LIVE_HEALTH = {"model": MODEL, "synthetic": False, "ready": True}


class ModelReply(Strict):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")
    object: Literal["chat.completion"]
    model: Literal["kestrel-4b"]
    choices: list[Choice] = Field(min_length=1, max_length=1)


@dataclass(frozen=True, slots=True, repr=False)
class Projected:
    source: Prompt
    wire: bytes
    max_tokens: int
    input_tokens: int


def year_decoder(prompt: Prompt):
    """A stricter XGrammar copy for one specific path. Never modify the validator."""
    b = prompt.binding
    old = b.evidence.base.plan
    edit = b.request
    if (
        not old
        or old.dimensions
        or old.population != "all_permitted"
        or edit.year is None
        or edit.population is not None
        or edit.top_n is not None
        or edit.comparison is not None
        or edit.edit is not None
    ):
        raise ValueError("unsupported_decoder")
    schema = analysis_schema(b.evidence)
    for name in ("changes", "dimensions"):
        schema["properties"][name] = {"const": []}
    return schema


def _history(doc):
    values = doc.get("prior_topics")
    if not isinstance(values, list) or len(values) > 11:
        raise ValueError("invalid_history")
    cues = []
    for pair in values:
        if type(pair) is not dict or set(pair) != {"source", "topic"} or type(pair["topic"]) is not str:
            raise ValueError("invalid_history")
        cues.append(Cue(pair["source"], pair["topic"]))
    History(tuple(cues[:3]), tuple(cues[3:]))
    return values


def project(prompt: Prompt, meter: Meter, *, max_tokens: int = 2048) -> Projected:
    if type(max_tokens) is not int or not 1 <= max_tokens <= PROFILE["output_cap"]:
        raise ValueError("output_budget")
    b = prompt.binding
    evidence = b.evidence
    plan = evidence.base.plan
    request = b.request
    messages = decode(prompt.messages)
    if type(messages) is not list or len(messages) != 1 or messages[0].get("role") != "user":
        raise ValueError("invalid_message")
    doc = decode(messages[0]["content"].encode())
    if doc.get("state") != protected(evidence) or doc.get("current_request") != b.utterance:
        raise ValueError("stale_message")
    history = _history(doc)
    if history and history[0]["source"] > evidence.base.version:
        raise ValueError("future_history")
    codes = {code: f"e{8 + i}" for i, code in enumerate(evidence.product_codes)}
    text = b.utterance
    if len(text) > 4096:
        raise ValueError("narrow_request")
    # The only explicit product literal grammar authorized by the Mac worker.
    # Replace only the selected token, never emit the product dictionary itself.
    if request.edit and request.edit.values:
        match = re.fullmatch(
            r"show india net revenue in (?:2024|2025) (?:excluding|for) product ([a-z])\.?",
            text,
            flags=re.ASCII | re.I,
        )
        if not match or match[1].upper() not in request.edit.values:
            raise ValueError("unbound_product")
        text = text[: match.start(1)] + codes[match[1].upper()] + text[match.end(1) :]
    state = dict(
        year=plan.year if plan else 2025,
        population=plan.population if plan else "all_permitted",
        top_n=plan.top_n if plan else None,
        comparison=plan.comparison if plan else "none",
        products=[codes[p] for p in plan.products] if plan else [],
        excluded=[codes[p] for p in plan.excluded] if plan else [],
    )
    aliases = ["e1"]
    if codes or evidence.cohort or request.population in {"rank", "fixed"}:
        aliases.append("e2")
    if evidence.cohort:
        aliases.append("e3")
    if state["comparison"] == "prior_year" or request.comparison == "prior_year":
        aliases.append("e5")
    aliases.extend(["e6", "e7", *codes.values()])
    editable = [
        name
        for name, enabled in (
            ("period", request.year is not None),
            ("population", request.population is not None),
            ("comparison", request.comparison is not None),
            ("products", request.edit is not None),
            ("reverse_exclusion", request.edit and request.edit.reverse_exclusion),
        )
        if enabled
    ]
    core = dict(
        version=1,
        action="analysis",
        request=text,
        summary="",
        aliases=aliases,
        state=state,
        editable=editable,
    )
    if meter.units(encode(core)) > PROFILE["allocations"]["instructions_and_state"]:
        raise ValueError("narrow_request")
    while True:
        core["summary"] = encode(history).decode() if history else ""
        # The Windows renderer budgets this complete section as a single unit.
        # Optional evidence may shrink, the current request never does.
        recent = encode({"request": core["request"], "summary": core["summary"]})
        if (
            len(core["summary"]) > 3200
            or meter.units(recent) > PROFILE["allocations"]["recent_and_summary"]
        ):
            if not history:
                raise ValueError("narrow_request")
            history.pop()
            continue
        messages = [dict(role="user", content=encode(core).decode())]
        wire = encode(
            dict(model=MODEL, messages=messages, temperature=0, stream=False, max_tokens=max_tokens)
        )
        tokens = meter.units(encode({"messages": messages}), full=True)
        if tokens <= PROFILE["input_cap"] and tokens + max_tokens <= PROFILE["max_sequence"]:
            return Projected(prompt, wire, max_tokens, tokens)
        if not history:
            raise ValueError("narrow_request")
        history.pop()


def read_output(call: Projected, response: bytes, meter: Meter) -> bytes:
    """Strict transport shape and issued intent. Worker must also rebind before use."""
    try:
        envelope = ModelReply.model_validate(decode(response, 16384))
    except ValidationError:
        raise InvalidWire("malformed_completion") from None
    content = envelope.choices[0].message.content.encode()
    if not 0 < len(content) <= 8192 or meter.units(content) > call.max_tokens:
        raise InvalidWire("output_budget")
    validate_reply(call.source, call.source.binding, content, meter)
    return content
