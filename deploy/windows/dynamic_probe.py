"""Offline catalogue grammar controls. No question-specific code is staged in the model worker."""
from . import catalogue_scope, dynamic_plan as plan, fixture, proposal, runtime_worker, token_budget
from .gpu_kit import require


def vector(**changes):
    return dict(dict(intent="query", source="t1", measures=[{"ref": "m1", "aggregate": "metric"}],
                     dimensions=["c3"], links=[], date="c1", grain="month", start="2030-01-01",
                     end_exclusive="2031-01-01", edit="add", filters=[dict(column="c3", op="ne", value="v1")],
                     rank="top", limit=3, order="desc", comparison="prior_year", calculation="none",
                     chart="bar", follow_up=False, reason="none"), **changes)


def metadata():
    return dict(
        version=3, question="synthetic", today="2031-06-07", locale="en-US", timezone="UTC",
        snapshot="sample-1", state=None, summary="", recent=[], budget=dict(input=6144, output=2048, rows=100),
        capabilities=list(catalogue_scope.CAPABILITIES),
        tables=[dict(id="t1", name="measurements", kind="table", description="sensor readings")],
        columns=[dict(id="c1", table="t1", name="captured", type="date", unit="", description="",
                      roles=["date"], aggregates=[]),
                 dict(id="c2", table="t1", name="depth", type="number", unit="cm", description="",
                      roles=["filter"], aggregates=["avg", "max", "min"]),
                 dict(id="c3", table="t1", name="zone", type="text", unit="", description="",
                      roles=["group", "filter"], aggregates=["count_distinct"])],
        metrics=[dict(id="m1", table="t1", name="mean depth", definition="mean per reading v1",
                      unit="cm", date="c1", dimensions=["c3"])],
        links=[], values=[dict(id="v1", column="c3", label="west")])


def request(**changes):
    context = metadata() | changes
    return proposal.request(context, limit=context["budget"]["output"])


def report(value):
    require(type(value) is dict and set(value) == {"counts", "mask", "rejections"}
            and value["mask"] == plan.MASK and value["rejections"] == 5, "dynamic_control")
    rows = value["counts"]
    require(type(rows) is list and len(rows) == 5, "dynamic_count")
    for row in rows:
        require(type(row) is list and len(row) == 2, "token_pair")
        token_budget.enforce_count(*row)
    return value


def measure(tokenizer, compiler):
    import xgrammar as xgr
    from vllm.v1.structured_output.backend_xgrammar import (
        has_xgrammar_unsupported_json_features as unsupported, validate_xgrammar_grammar)

    spec = plan.grammar(metadata())
    require(not unsupported(spec), "dynamic_grammar_support")
    # Mirror the vLLM XGrammar backend's compact mode.
    compiled = compiler.compile_json_schema(spec, any_whitespace=False, separators=(",", ":"))
    rows = []
    rejected = 0
    empty = dict(source="", measures=[], dimensions=[], date="", grain="none", start="", end_exclusive="",
                 edit="inherit", filters=[], rank="none", order="auto", limit=0,
                 comparison="none", chart="auto", follow_up=True)
    linked = metadata()
    linked["tables"].append(dict(id="t2", kind="table", name="geography", description=""))
    linked["columns"].append(dict(linked["columns"][2], table="t2", id="c4", name="district"))
    linked["metrics"][0]["dimensions"].append("c4")
    linked["links"] = [dict(id="j1", left="c3", right="c4", kind="many_one")]
    for payload, answer in (
        (request(**linked), vector(dimensions=["c4"], links=["j1"])),
        (request(state=vector()), vector(**(empty | {"edit": "add", "filters": vector()["filters"]}))),
        (request(), vector()),
        (request(state=vector(), recent=["context"], question="Explain this result"),
         vector(**empty, intent="explain", reason="calculation")),
        (request(question="\u0935\u0930\u094d\u0937"), vector(**(empty | {"follow_up": False}),
                                                      intent="clarify", reason="date")),
    ):
        job = plan.prepare(tokenizer, payload)
        if job.schema != spec:
            spec = job.schema
            compiled = compiler.compile_json_schema(spec, any_whitespace=False, separators=(",", ":"))
        params = runtime_worker.sampling(job, dynamic=True)
        require(params.n == 1 and params.temperature == 0 and params.max_tokens == 2048
                and params.structured_outputs.json == job.schema and params.structured_outputs.json is not job.schema,
                "dynamic_sampler")
        validate_xgrammar_grammar(params)
        match = xgr.GrammarMatcher(compiled, terminate_without_stop_token=True)
        text = fixture.encode({k: answer[k] for k in plan.DECODE_ORDER}).decode()
        tokens = tokenizer.encode(text, add_special_tokens=False)
        require(all(match.accept_token(i) for i in tokens) and match.is_terminated(), "dynamic_grammar")
        verified = plan.validate_output(job, tokenizer, text, len(tokens), "stop")
        require(verified == answer and tuple(verified) == plan.ORDER, "dynamic_plan")
        rows.append([len(job.ids), len(tokens)])
    for body, count, finish in ((vector(limit=0), 100, "stop"), (vector(dimensions=["c9"]), 100, "stop"),
                                (vector(start="2030-02-30"), 100, "stop"), (vector(), 2049, "stop"),
                                (vector(), 100, "length")):
        try:
            plan.validate_output(job, tokenizer, fixture.encode(body).decode(), count, finish)
        except fixture.Rejected:
            rejected += 1
    return report({"mask": plan.MASK, "counts": rows, "rejections": rejected})
