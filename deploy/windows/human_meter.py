"""MAC-HUMAN-001. Offline synthetic preflight only. No user content, generation or credentials."""
from functools import lru_cache
from hashlib import sha256
import sys

from . import fixture, positive_meter, proposal, qualification_case, template_probe, token_budget
from .template_probe import require

TURNS, VARIANTS = 6, 10
COLUMN_BYTES, WIRE_BYTES = 286080, 33204
COLUMNS = "93f045b0557e1559277d6716e2dfcc39735462d777d089028e7e9bb3517dc8c5"
WIRES = "c95517c3c2b74af48bc19cfce6bf9c13b8e6b666cd87a88c379a0a1669ee1f48"
READINGS = "28d421073956ea517fd1c88da91398de14dc086f9f9949190619d7b92b9db72e"
# GPU-K23-006 measured the full frozen exclusion family.
LANGUAGE_RENDERED = (400, 401, 401, 401, 400, 400, 401, 402, 404, 407)
HISTORY_RENDERED = (400, 410, 420, 420, 420, 420)


def positions(control):
    """Ten synthetic phrasings per eligible state. All ten have the same protected next state."""
    from . import period_cases

    cases = period_cases.frozen(control)
    phrases = [proposal.servable(item.payload)["request"] for item in cases[99:]]
    require(len(phrases) == len(set(phrases)) == VARIANTS)
    for index, item in enumerate(cases[:TURNS], 1):
        base = proposal.servable(item.payload)
        require(item.position == index + 1 and item.target == 2025 - index % 2
                and base["state"]["excluded"] == ["e8"] and base["state"]["year"] != item.target)
        for text in phrases:
            require(text.count("2024") == 1)
            request = text.replace("2024", str(item.target))
            yield index, proposal.request(dict(base, request=request))


def inputs():
    """Reconstruct only the synthetic inputs. Real deployment must supply the actual committed state."""
    from . import period_cases, turn_two

    original = turn_two.original()
    columns, wires = bytearray(), bytearray()
    for index, packet in positions(qualification_case.read()):
        context = proposal.servable(packet)
        template = turn_two.vector(original)
        message, = template["messages"]
        local = fixture.decode(message["content"].encode())
        turn_two.check_state(local)
        local["state"]["branch_version"] = index
        local["state"]["analysis"]["period"] = period_cases.calendar(context["state"]["year"])
        local["current_request"] = context["request"]
        local["prior_topics"] = proposal.summary(context["summary"])
        message["content"] = fixture.encode(local).decode()
        for value in positive_meter.columns(local, template, context, packet):
            columns.extend(fixture.encode(value) + b"\n")
        wires.extend(fixture.encode(packet) + b"\n")
    return bytes(columns), bytes(wires)


def checked_wires(wires):
    require(type(wires) is bytes and len(wires) == WIRE_BYTES and sha256(wires).hexdigest() == WIRES)
    rows = wires.split(b"\n")
    require(len(rows) == TURNS * VARIANTS + 1 and not rows[-1] and len(set(rows[:-1])) == TURNS * VARIANTS)
    return rows[:-1]


def split(raw):
    require(type(raw) is bytes and len(raw) == COLUMN_BYTES + WIRE_BYTES)
    columns = raw[:COLUMN_BYTES]
    require(sha256(columns).hexdigest() == COLUMNS)
    lines = columns.split(b"\n")
    require(len(lines) == TURNS * VARIANTS * 7 + 1 and not lines[-1])
    return lines[:-1], checked_wires(raw[COLUMN_BYTES:])


def previous(version, variant):
    # Zero-based indexes: GPU-K23 measured all ten variants at the first state and the
    # first variant at each later state. Retain those fifteen exact template counts.
    if version == 0:
        return LANGUAGE_RENDERED[variant]
    if variant == 0:
        return HISTORY_RENDERED[version]
    return None


def report(doc):
    require(type(doc) is dict and set(doc) == {"rows"} and type(doc["rows"]) is list
            and len(doc["rows"]) == TURNS * VARIANTS)
    limits = fixture.PROFILE["allocations"]
    for i, row in enumerate(doc["rows"]):
        require(type(row) is list and len(row) == 7 and all(type(n) is int and n > 0 for n in row))
        core, schema, history, local, empty, recent, rendered = row
        require(core <= limits["instructions_and_state"] and schema == 297 <= limits["schema"]
                and max(history, recent) <= limits["recent_and_summary"] and core < local
                and (previous(*divmod(i, VARIANTS)) or rendered) == rendered)
        for length in (local, empty, rendered):
            token_budget.enforce_count(length, 2048)
    require(doc["rows"][0][:4] == [164, 297, 11, 224] and doc["rows"][0][-2:] == [27, 400])
    return doc


def measure(data, tokenizer, render):
    columns, wires = split(data)
    plain, chat = positive_meter.counters(tokenizer, render)
    count = lru_cache(maxsize=420)(plain)
    rows = []
    for i, raw in enumerate(wires):
        core, schema, cues, template, empty, recent, messages = columns[7*i:7*i+7]
        payload = fixture.decode(raw, 2048)
        context = proposal.servable(payload)
        require(payload["max_tokens"] == 2048 and schema == columns[1]
                and messages == fixture.encode(dict(messages=payload["messages"]))
                and recent == fixture.encode({k: context[k] for k in ("request", "summary")}))
        served = previous(*divmod(i, VARIANTS))
        if served is None:
            job, _ = qualification_case.checked_render(tokenizer, payload)
            require(job.sections["recent_and_summary"] == count(recent))
            served = len(job.ids)
        # The first four values at version one, variant one are the unchanged turn_two vector.
        head = [count(core), 297, count(cues), chat(template)] if i else [164, 297, 11, 224]
        rows.append([*head, count(empty), count(recent) if i else 27, served])
    return report({"rows": rows})


def readings(raw=None):
    """Use the measurements only for the corresponding byte-exact private projection set."""
    if raw is None:
        from pathlib import Path
        raw = Path(__file__).with_name("human-meter.json").read_bytes()
    require(type(raw) is bytes and 0 < len(raw) <= 4096 and sha256(raw).hexdigest() == READINGS)
    return report(fixture.decode(raw, 4096))


def run():
    return readings(template_probe.invoke("human_meter"))


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--cpu"]:
            template_probe.check_receiver()
            raw = sys.stdin.buffer.read(COLUMN_BYTES + WIRE_BYTES + 1)
            split(raw)
            from importlib.metadata import version
            from vllm.renderers.hf import safe_apply_chat_template
            require(version("vllm") == "0.33.0" and version("transformers") == "5.20.2")
            result = measure(raw, token_budget.load_local("/tokenizer"), safe_apply_chat_template)
        else:
            require(not sys.argv[1:])
            result = run()
        print(fixture.encode(result).decode())
    except Exception:
        sys.exit("Interactive meter held. Check the pinned inputs and CPU tokenizer.")
