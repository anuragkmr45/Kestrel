"""MAC-K25-002. Frozen CPU input reconstruction only. No answers, service access or state writes."""
from hashlib import sha256
import re

from . import fixture, history_budget, period_cases, proposal, qualification_case as seed, token_budget

REVISION = "c8b8634ee41ae5baefaecbbe4984a95680636678"
INPUT = "92041b30fada48c9b6fb62b0682f89b3cf95b5406799803628041afd592a8918"
REQUESTS = "898f9f2ec3a85fc83caec86e5a4775f3ea9a5d699d28803297fd6d6da15552fe"
LIMIT = 8192
COUNT = 10
# Observed under the pinned CPU Qwen template and checked against vLLM for this revision only.
RENDERED = (402, 412, 420, 421, 421, 421, 422, 474, 473, 477)
RECENT = (29, 39, 47, 48, 48, 48, 49, 101, 100, 104)


def read():
    """Use one reviewed input blob only. No evaluation reference enters this path."""
    from . import coordination as peer

    peer.require_reviewed(REVISION, seed.ANCHOR)
    ref = REVISION + ":eval/period/v1/cases.json"
    seed.check(0 < int(peer.git("cat-file", "-s", ref)) <= LIMIT, "input_size")
    return project(peer.git("cat-file", "blob", ref))


def year(text):
    matches = re.findall(r"(?<!\d)(202[45])(?!\d)", text)
    seed.check(len(matches) == 1, "ambiguous_period")
    return int(matches[0])


def project(raw):
    """Reconstruct a successful synthetic branch for template preflight, never for live progression."""
    seed.check(type(raw) is bytes and 0 < len(raw) <= LIMIT and sha256(raw).hexdigest() == INPUT, "input_pin")
    family = fixture.decode(raw, LIMIT)
    seed.check(family["split"] == "validation" and family["family"] == "india-positive-annual"
               and family["schema"] == 1 and len(family["cases"]) == COUNT, "family")
    previous = year(family["setup"])
    seed.check(previous == 2024, "initial_period")
    frames = []
    for index, (label, language, statement) in enumerate(family["cases"], 1):
        seed.check(label == f"P{index:02d}" and language == period_cases.MIX[index - 1], "case_order")
        # The deterministic setup contributes the first topic, never a request or a result.
        cues = [dict(source=n, topic="annual") for n in history_budget.sources(index)]
        state = dict(year=previous, population="all_permitted", top_n=None,
                     comparison="none", products=["e8"], excluded=[])
        context = dict(version=1, action="analysis", request=statement, summary=fixture.encode(cues).decode(),
                       aliases=["e1", "e2", "e6", "e7", "e8"], state=state, editable=["period"])
        frames.append(fixture.encode(proposal.request(context)))
        previous = year(statement)
    result = b"\n".join(frames) + b"\n"
    packets(result)
    return result


def packets(raw):
    """Check the ordered full set *before* interpreting or rendering even the first request."""
    seed.check(type(raw) is bytes and 0 < len(raw) <= LIMIT and sha256(raw).hexdigest() == REQUESTS,
               "request_digest")
    rows = raw.split(b"\n")
    seed.check(len(rows) == COUNT + 1 and rows[-1] == b"", "request_count")
    return tuple(fixture.decode(row, 2048) for row in rows[:-1])


def measure(tokenizer, compiler, raw):
    from vllm.v1.structured_output.backend_xgrammar import validate_xgrammar_grammar
    from .runtime_worker import sampler_schema, sampling

    rendered, recent = [], []
    for index, packet in enumerate(packets(raw), 1):
        prep, _ = seed.checked_render(tokenizer, packet)
        state = prep.context["state"]
        seed.check(state["products"] == ["e8"] and state["excluded"] == []
                   and prep.context["editable"] == ["period"] and prep.output == 2048, "membership")
        validate_xgrammar_grammar(sampling(prep))
        if index == 1:  # checked_render verifies the same sealed decoder for every input.
            compiler.compile_json_schema(sampler_schema(prep))
        rendered.append(len(prep.ids))
        recent.append(prep.sections[history_budget.SECTION])
    return report(dict(requests=REQUESTS, rendered=rendered, recent=recent, output_reserve=2048))


def report(data):
    seed.check(type(data) is dict and set(data) == {"requests", "rendered", "recent", "output_reserve"}
               and data["requests"] == REQUESTS and type(data["output_reserve"]) is int
               and data["output_reserve"] == 2048, "positive_report")
    for name, expected in (("rendered", RENDERED), ("recent", RECENT)):
        values = data[name]
        seed.check(type(values) is list and len(values) == COUNT and all(type(n) is int for n in values)
                   and tuple(values) == expected,
                   "positive_count")
    for full, part in zip(data["rendered"], data["recent"], strict=True):
        token_budget.enforce_count(full, data["output_reserve"])
        seed.check(0 < part <= history_budget.CAP and part < full, "positive_section")
    return data
