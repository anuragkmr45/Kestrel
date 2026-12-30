"""Offline interactive grammar proof with structural controls only. No weight or user data access."""
from . import dynamic_plan as plan, fixture, proposal, runtime_worker, token_budget
from .gpu_kit import require


def vector(**changes):
    return dict(dict(intent="query", metric="net_revenue", grouping="product", start="2025-01-01",
                     end_exclusive="2026-01-01", filter="exclude", products=["C"],
                     rank="top", limit=3, comparison="prior_year", chart="bar", follow_up=False, reason="none"),
                **changes)


def request(**changes):
    return proposal.request(dict(dict(version=1, question="synthetic", today="2026-01-01",
                                      catalogue="net_revenue@5, product, country, month, day",
                                      products=list("ABC"), state=None, summary="", recent=[]), **changes))


def report(value):
    require(type(value) is dict and set(value) == {"counts", "mask", "rejections"}
            and value["mask"] == plan.MASK and value["rejections"] == 5, "dynamic_control")
    rows = value["counts"]
    require(type(rows) is list and len(rows) == 3, "dynamic_count")
    for row in rows:
        require(type(row) is list and len(row) == 2, "token_pair")
        token_budget.enforce_count(*row)
    return value


def measure(tokenizer, compiler):
    import xgrammar as xgr
    from vllm.v1.structured_output.backend_xgrammar import (
        has_xgrammar_unsupported_json_features as unsupported, validate_xgrammar_grammar)

    spec = plan.grammar()
    require(not unsupported(spec), "dynamic_grammar_support")
    compiled = compiler.compile_json_schema(spec)
    rows = []
    rejected = 0
    empty = dict(start="", end_exclusive="", filter="inherit", products=[], rank="inherit",
                 limit=0, comparison="inherit", grouping="inherit", follow_up=True)
    for payload, answer in (
        (request(), vector()),
        (request(state=vector(), recent=["context"]), vector(**empty, intent="explain", reason="calculation")),
        (request(question="\u0935\u0930\u094d\u0937"), vector(**empty, intent="clarify", reason="date")),
    ):
        job = plan.prepare(tokenizer, payload)
        params = runtime_worker.sampling(job, dynamic=True)
        require(params.n == 1 and params.temperature == 0 and params.max_tokens == 2048
                and params.structured_outputs.json == spec and params.structured_outputs.json is not job.schema,
                "dynamic_sampler")
        validate_xgrammar_grammar(params)
        match = xgr.GrammarMatcher(compiled, terminate_without_stop_token=True)
        text = fixture.encode(answer).decode()
        tokens = tokenizer.encode(text, add_special_tokens=False)
        require(all(match.accept_token(i) for i in tokens) and match.is_terminated(), "dynamic_grammar")
        require(plan.validate_output(job, tokenizer, text, len(tokens), "stop") == answer, "dynamic_plan")
        rows.append([len(job.ids), len(tokens)])
    for body, count, finish in ((vector(limit=0), 100, "stop"), (vector(products=["X"]), 100, "stop"),
                                (vector(start="2025-02-30"), 100, "stop"), (vector(), 2049, "stop"),
                                (vector(), 100, "length")):
        try:
            plan.validate_output(job, tokenizer, fixture.encode(body).decode(), count, finish)
        except fixture.Rejected:
            rejected += 1
    return report({"mask": plan.MASK, "counts": rows, "rejections": rejected})
