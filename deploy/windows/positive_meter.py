"""MAC-K25-004. Private offline template counts only. No weights, generation or application state."""
from hashlib import sha256
import sys

from . import fixture, template_probe, token_budget
from .template_probe import require

POSITIONS = "fd2aa3f3adfd4af9839dad09335bc9d78a00338f304136e39062b495f0ecafb9"
ANSWERS = "6fbb1e83a58cd7605901a589f951e50cedfddd8d29ae124b3cf39673d2e02138"
SIZE = 50211
LIMIT = SIZE + 802
# Measured under the exact six-file tokenizer, no answer ever passed to a generation API.
OBSERVED = (
    (166, 297, 11, 226, 80),
    (166, 297, 19, 234, 80),
    (164, 297, 27, 240, 78),
    (165, 297, 27, 241, 79),
    (165, 297, 27, 241, 79),
    (165, 297, 27, 241, 79),
    (166, 297, 27, 242, 80),
    (168, 297, 67, 284, 82),
    (167, 297, 67, 283, 81),
    (170, 297, 68, 288, 84),
)
COMPACT = (65, 65, 63, 63)


def columns(local, template, context, packet):
    """Seven compact values in the agreed metering order. No delimiters."""
    return (
        {k: local[k] for k in ("instruction", "state", "current_request")},
        dict(aliases=local["aliases"], schema=template["schema"]),
        local["prior_topics"], template, dict(context, summary=""),
        {k: context[k] for k in ("request", "summary")},
        dict(messages=packet["messages"]),
    )


def inputs():
    """Read two pinned synthetic data blobs. Each position starts with a fresh template."""
    from . import period_cases, positive_cases, proposal, turn_two

    original = turn_two.original()
    data = bytearray()
    for index, packet in enumerate(positive_cases.packets(positive_cases.read()), 1):
        context = proposal.servable(packet)
        template = turn_two.vector(original)
        message, = template["messages"]
        local = fixture.decode(message["content"].encode())
        local["state"]["branch_version"] = index
        state = local["state"]["analysis"]
        state["period"] = period_cases.calendar(context["state"]["year"])
        state["filters"][-1]["operator"] = "eq"
        local["current_request"] = context["request"]
        local["aliases"]["e8"] = "C"
        local["prior_topics"] = proposal.summary(context["summary"])
        message["content"] = fixture.encode(local).decode()
        for value in columns(local, template, context, packet):
            data.extend(fixture.encode(value) + b"\n")
    answers = b"".join(fixture.encode(dict(turn_two.delta(), period=period_cases.calendar(2025),
                                          population=p, comparison=c)) + b"\n"
                       for p in ("all_permitted", "inherit") for c in ("none", "inherit"))
    return bytes(data), answers

def split(raw):
    """Verify the exact order and bytes before measuring even the first item."""
    require(type(raw) is bytes and len(raw) == LIMIT)
    values, answers = raw[:SIZE], raw[SIZE:]
    require(sha256(values).hexdigest() == POSITIONS and sha256(answers).hexdigest() == ANSWERS)
    rows, tail = values.split(b"\n"), answers.split(b"\n")
    require(len(rows) == 71 and len(tail) == 5 and not rows[-1] and not tail[-1])
    return [rows[i:i + 5] for i in range(0, 70, 7)], tail[:-1]


def report(value):
    require(type(value) is dict and set(value) == {"positions", "answers"})
    rows, answers = value["positions"], value["answers"]
    require(type(rows) is list and len(rows) == 10 and type(answers) is list and len(answers) == 4)
    for row in rows:
        require(type(row) is list and len(row) == 5 and all(type(n) is int and n > 0 for n in row))
        core, catalogue, history, prompt, empty = row
        budgets = fixture.PROFILE["allocations"]
        require(core <= budgets["instructions_and_state"] and catalogue <= budgets["schema"]
                and history <= budgets["recent_and_summary"] and core < prompt and catalogue == rows[0][1])
        for count in (prompt, empty):
            token_budget.enforce_count(count, fixture.PROFILE["output_cap"])
    require(all(type(n) is int and 0 < n <= fixture.PROFILE["output_cap"] for n in answers))
    return value


def counters(tokenizer, render):
    def count(raw):
        text = raw.decode("utf-8")
        token_budget.check_text(tokenizer, text)
        return len(tokenizer.encode(text, add_special_tokens=False, truncation=False))

    def chat(raw):
        # Only the local messages go into the template. The schema remains separate.
        messages = fixture.decode(raw)["messages"]
        single, = messages
        require(single["role"] == "user")
        token_budget.check_text(tokenizer, single["content"])
        opts = dict(add_generation_prompt=True, enable_thinking=False, tokenize=True)
        ids = tokenizer.apply_chat_template(messages, **opts, return_dict=False, truncation=False)
        require(render(None, tokenizer, messages, chat_template=tokenizer.chat_template, **opts) == ids)
        return len(ids)

    return count, chat


def measure(rows, answers, tokenizer, render):
    count, chat = counters(tokenizer, render)
    counts = [[count(core), count(schema), count(topics), chat(prompt), count(empty)]
              for core, schema, topics, prompt, empty in rows]
    return report(dict(positions=counts, answers=[count(answer) for answer in answers]))


def run():
    data = template_probe.invoke("positive_meter")
    result = report(fixture.decode(data, 1024))
    require(tuple(map(tuple, result["positions"])) == OBSERVED and tuple(result["answers"]) == COMPACT)
    return result


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--cpu"]:
            template_probe.check_receiver()
            parts = split(sys.stdin.buffer.read(LIMIT + 1))
            from importlib.metadata import version
            from vllm.renderers.hf import safe_apply_chat_template
            require(version("vllm") == "0.33.0" and version("transformers") == "5.20.2")
            outcome = measure(*parts, token_budget.load_local("/tokenizer"), safe_apply_chat_template)
        else:
            require(not sys.argv[1:])
            outcome = run()
        print(fixture.encode(outcome).decode())
    except Exception:
        sys.exit("Positive meter held. Check the two pinned inputs and isolated tokenizer.")
