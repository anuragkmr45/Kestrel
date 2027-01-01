"""Operator-only render test for the approved 4B snapshot. Never accept a remote padding option."""
from hashlib import sha256

from . import fixture, proposal, token_budget

REQUEST_SHA256 = "ca0863f4f41dc646362f1f368ae89f2678b41c853eae5ead818578bf1bf663cc"
ALLOCATIONS = fixture.PROFILE["allocations"]
CAP = fixture.PROFILE["input_cap"]
OUTPUT = fixture.PROFILE["output_cap"]
SYSTEM = ("instructions_and_state", "schema", "documents", "examples", "result_evidence")
RECENT = "recent_and_summary"


def check(value):
    if not value:
        raise fixture.Rejected("invalid_fields")


def control(payload):
    """Use exactly the reviewed MAC-K21-002 bytes. No parameterized content."""
    check(sha256(fixture.encode(payload) + b"\n").hexdigest() == REQUEST_SHA256)
    context = proposal.servable(payload)
    check(payload["max_tokens"] == OUTPUT and sum(ALLOCATIONS.values()) == CAP
          and CAP + OUTPUT == fixture.PROFILE["max_sequence"])
    return context


def sized(tokenizer, name, data, size):
    """Fill with inert synthetic text. Verify exact component size without truncation."""
    check(0 < size <= ALLOCATIONS[name])
    # Include a token so the adjacent quotes cannot merge as an empty JSON string.
    record = {"synthetic_padding": " x", **data}
    base = token_budget.section_size(tokenizer, name, record)
    check(base <= size)
    record["synthetic_padding"] += " x" * (size - base)
    check(token_budget.section_size(tokenizer, name, record) == size)
    return fixture.encode(record).decode()


def boundary(tokenizer, payload):
    """Return the exact job and a separate one-token overflow control. No engine access."""
    context = control(payload)
    schema = proposal.guided(context)
    policy, evidence, recent = proposal.sections(context, schema)
    data = {"instructions_and_state": policy, "schema": evidence, RECENT: recent}
    sizes = dict(ALLOCATIONS)
    sizes["examples"] -= 128
    parts = {name: sized(tokenizer, name, data.get(name, {}), size) for name, size in sizes.items()}

    def messages():
        return "\n".join(parts[name] for name in SYSTEM), parts[RECENT]

    baseline = token_budget.rendered(tokenizer, *messages(), OUTPUT)
    sizes["examples"] += CAP - len(baseline)
    parts["examples"] = sized(tokenizer, "examples", {}, sizes["examples"])
    exact = messages()
    ids = token_budget.rendered(tokenizer, *exact, OUTPUT)
    check(len(ids) == CAP)
    parts["examples"] = sized(tokenizer, "examples", {}, sizes["examples"] + 1)
    overflow = messages()
    try:
        token_budget.rendered(tokenizer, *overflow, OUTPUT)
    except fixture.Rejected as exc:
        check(exc.code == "input_budget")
    else:
        raise fixture.Rejected("input_budget")
    return proposal.Job(context, OUTPUT, ids, schema, sizes), exact, overflow


def measure(tokenizer, payload):
    from vllm.renderers.hf import safe_apply_chat_template

    def render(system, user):
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        return safe_apply_chat_template(None, tokenizer, messages, chat_template=tokenizer.chat_template,
                                        add_generation_prompt=True, enable_thinking=False, tokenize=True)

    job, exact, overflow = boundary(tokenizer, payload)
    check(render(*exact) == job.ids)
    extra = len(render(*overflow))
    check(extra == CAP + 1)
    standard = proposal.prepare(tokenizer, payload)
    check(job.context == standard.context and job.schema == standard.schema and job.output == standard.output)
    return {"sections": job.sections, "input": len(job.ids), "refused": extra,
            "output_reserve": job.output, "overhead": len(job.ids) - sum(job.sections.values())}


def report(row):
    check(type(row) is dict and set(row) == {"sections", "input", "refused", "output_reserve", "overhead"})
    sections = row["sections"]
    check(type(sections) is dict and set(sections) == set(ALLOCATIONS))
    check(all(type(value) is int and 0 < value <= ALLOCATIONS[key] for key, value in sections.items()))
    check(all(type(row[k]) is int for k in row.keys() - {"sections"}))
    check(row["input"] == CAP and row["refused"] == CAP + 1 and row["output_reserve"] == OUTPUT
          and 0 < row["overhead"] == CAP - sum(sections.values()) < 128)
    check(all(sections[k] == ALLOCATIONS[k] for k in sections if k != "examples"))
    return row
