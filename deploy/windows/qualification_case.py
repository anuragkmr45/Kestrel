"""Read MAC-K21-002 from two pinned data blobs. No imports, tools or evaluation labels from the peer."""
from hashlib import sha256

from . import context_limit, fixture, proposal

ANCHOR = "a88ba1425cebd2b1481f56278081c0ae46376823"
KIT_DIR = "synthetic-k21"
HASHES = {
    "adapter": context_limit.REQUEST_SHA256,
    "decoder": "7305c8ac0614e7769cb1cbab7e2de92061bb481d20695ed4d377db61e363a453",
}


def check(value, reason):
    if not value:
        raise ValueError(reason)


def validate(raw, key):
    check(len(raw) <= 2048 and sha256(raw).hexdigest() == HASHES[key], "fixture_identity")
    data = fixture.decode(raw, 2048)
    check(fixture.encode(data) + b"\n" == raw, "fixture_encoding")
    return data


def peer_data():
    """Both sender and live callers must have the reviewed Git history."""
    from . import coordination as peer
    peer.git("merge-base", "--is-ancestor", ANCHOR, peer.PEER)
    data = {}
    for key in HASHES:
        ref = ANCHOR + ":eval/memory/v1/" + key + ".json"
        check(0 < int(peer.git("cat-file", "-s", ref)) <= 2048, "fixture_size")
        data[key] = validate(peer.git("cat-file", "blob", ref), key)
    checked(data)
    return data


def checked(data):
    request = data["adapter"]
    context = proposal.servable(request)
    check(proposal.guided(context) == data["decoder"], "decoder_mismatch")
    check(fixture.encode(proposal.guided(context)) == fixture.encode(data["decoder"]), "decoder_order")
    return request


def read():
    return peer_data()["adapter"]


def cpu_control():
    """Offline CPU probes only. Live paths retain the peer history requirement."""
    from . import verify_package as manifest
    root = fixture.ROOT / KIT_DIR
    manifest.layout(root, {k + ".json" for k in HASHES})
    data = {}
    for key in HASHES:
        path = root / (key + ".json")
        check(0 < manifest.ordinary(path).st_size <= 2048, "fixture_size")
        with path.open("rb") as stream:
            data[key] = validate(stream.read(2049), key)
    return checked(data)


def assess(value):
    """Score a complete delta independently of any database or final business answer."""
    return (type(value) is dict and set(value) == set(proposal.SPEC["$defs"]["analysis"]["required"])
            and value.get("action") == "analysis" and value.get("metric") == "e1"
            and value.get("period") == {"start": "2024-01-01", "end_exclusive": "2025-01-01"}
            and value.get("changes") == [] and value.get("dimensions") == []
            and value.get("population") in ("all_permitted", "inherit")
            and value.get("comparison") in ("none", "inherit")
            and value.get("source") is None and value.get("top_n") is None)


def checked_render(tokenizer, wire):
    """Check every token against vLLM's own rendering and require the reviewed decoder bytes."""
    from vllm.renderers.hf import safe_apply_chat_template

    context = proposal.servable(wire)
    job = proposal.prepare(tokenizer, wire)
    validate(fixture.encode(job.schema) + b"\n", "decoder")
    policy, schema, recent = proposal.sections(context, job.schema)
    messages = [{"role": "system", "content": fixture.encode(policy).decode() + "\n" + fixture.encode(schema).decode()},
                {"role": "user", "content": fixture.encode(recent).decode()}]
    rendered = safe_apply_chat_template(None, tokenizer, messages, chat_template=tokenizer.chat_template,
                                        add_generation_prompt=True, enable_thinking=False, tokenize=True)
    check(rendered == job.ids, "renderer_mismatch")
    return job, messages


def measure(tokenizer, compiler, raw):
    """Count actual template, separate engine grammar and independently checked application output."""
    import xgrammar as xgr
    from vllm.v1.structured_output.backend_xgrammar import validate_xgrammar_grammar
    from .runtime_worker import sampler_schema, sampling

    job, messages = checked_render(tokenizer, validate(raw, "adapter"))
    validate_xgrammar_grammar(sampling(job))
    compiled = compiler.compile_json_schema(sampler_schema(job))
    candidate = dict(fixture.FIXTURES["fixture:t4"], dimensions=[], source=None, population="all_permitted")
    content = fixture.encode(candidate).decode()
    def count(text):
        return len(tokenizer.encode(text, add_special_tokens=False))

    tokens = tokenizer.encode(content, add_special_tokens=False)
    matcher = xgr.GrammarMatcher(compiled, terminate_without_stop_token=True)
    check(all(matcher.accept_token(i) for i in tokens) and matcher.is_terminated(), "reference_tokens")
    answer = proposal.validate_output(job, tokenizer, content, len(tokens), "stop")
    check(assess(answer), "reference_value")
    for delta in (dict(dimensions=["e2"]), dict(changes=[dict(field="e2", operation="remove", values=[])]),
                  dict(source="e3"), dict(metric="e5"), dict(action="publish")):
        wrong = fixture.encode(dict(candidate, **delta)).decode()
        try:
            proposal.validate_output(job, tokenizer, wrong, count(wrong), "stop")
        except fixture.Rejected:
            continue
        raise ValueError("mutation_accepted")
    return {"rendered": len(job.ids), "decoder": count(fixture.encode(job.schema).decode()),
            "reference_tokens": len(tokens), "reserve": job.output,
            "template_overhead": len(job.ids) - sum(count(m["content"]) for m in messages),
            **job.sections}


def report(row):
    fields = {"rendered", "decoder", "reference_tokens", "reserve", "template_overhead",
              "instructions_and_state", "schema", "recent_and_summary"}
    check(set(row) == fields and all(type(v) is int and 0 < v <= 6144 for v in row.values()), "report")
    check(row["reserve"] == 2048 and row["reference_tokens"] <= row["reserve"], "reserve")
    for key in fields & set(fixture.PROFILE["allocations"]):
        check(row[key] <= fixture.PROFILE["allocations"][key], "budget")
    return row
