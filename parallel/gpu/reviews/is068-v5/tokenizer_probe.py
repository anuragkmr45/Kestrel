"""Actual approved tokenizer/SDK grammar review, with no GPU or weight access."""
from copy import deepcopy
import json
from pathlib import Path

import xgrammar as xgr
from vllm.v1.structured_output.backend_xgrammar import validate_xgrammar_grammar

from deploy.windows import (catalogue_tokens, dynamic_plan as plan, fixture, runtime_worker,
                            token_budget)
from native_cases import (answer, base, collision, column_collision, inner, maximum, metric, positive_cases,
                          replaced, wrap)

assert {p.name for p in Path("/sys/class/net").iterdir()} == {"lo"}
assert not Path("/dev/dxg").exists() and not Path("/dev/nvidia0").exists()
assert {p.name for p in Path("/tokenizer").iterdir()} == set(catalogue_tokens.FILES)
tokenizer = token_budget.load_local("/tokenizer")
compiler = xgr.GrammarCompiler(xgr.TokenizerInfo.from_huggingface(tokenizer),
                               max_threads=2, cache_enabled=False)


class Measured:
    def __init__(self, codec):
        self.codec = codec
        self.last_count = None
        self.section_counts = []

    def __getattr__(self, name):
        return getattr(self.codec, name)

    def apply_chat_template(self, *args, **kwargs):
        ids = self.codec.apply_chat_template(*args, **kwargs)
        self.last_count = len(ids)
        return ids

    def encode(self, *args, **kwargs):
        ids = self.codec.encode(*args, **kwargs)
        self.section_counts.append(len(ids))
        return ids


def diagnostic_prompt(payload):
    """Render the same synthetic data without admitting a job or overriding a guard."""
    context, columns, metrics = plan._parse_bound(payload)
    scope = plan.Scope(context, field_aliases=columns, metric_aliases=metrics)
    metadata = {key: context[key] for key in (*plan.catalogue.OBJECTS, "capabilities")}
    for name, aliases, objects, label in (("column_aliases", columns, scope.columns, "column"),
                                         ("metric_aliases", metrics, scope.metrics, "metric")):
        if aliases:
            metadata[name] = [{label: key, "labels": [term for term, ids in aliases.items() if key in ids]}
                              for key in objects if any(key in ids for ids in aliases.values())]
    options = plan.choices(scope)
    system = plan.RULES + "\n" + fixture.encode({"fields": plan.DECODE_ORDER, "options": options}).decode()
    user = {"today": context["today"], "calendar": plan.calendar(context["today"]),
            **{key: context[key] for key in ("locale", "timezone", "budget")},
            **metadata, "state": context["state"],
            **{key: context[key] for key in ("summary", "recent", "question")}}
    bindings = plan.plan_constraints.inspect(scope).describe()
    if bindings:
        user["bindings"] = bindings
    return tokenizer.apply_chat_template(
        [{"role": "system", "content": system}, {"role": "user", "content": fixture.encode(user).decode()}],
        tokenize=True, return_dict=False, enable_thinking=False, add_generation_prompt=True, truncation=False)


codec = Measured(tokenizer)
rows, negatives = [], []
compiled_rejections = 0
cases = positive_cases()
for domain in range(3):
    context = base(domain)
    context["question"] = "Show माप by " + context["columns"][2]["name"]
    context["locale"] = "hi-IN"
    cases.append((f"domain{domain}-unicode-metric", wrap(context, metrics=[metric("माप")]), answer()))
clarify = plan.DEFAULTS | dict(intent="clarify", reason="ambiguous")
cases += [("metric-collision", collision(), clarify),
          ("column-collision", column_collision(), clarify),
          ("maximum-compact-relevant-aliases", maximum("compact"), clarify),
          ("maximum-relevant-aliases", maximum(), clarify),
          ("maximum-relevant-rare-labels", maximum("rare"), clarify)]

for name, payload, expected in cases:
    raw = payload["messages"][0]["content"].encode()
    row = dict(case=name, inner_bytes=len(raw), outer_bytes=len(fixture.encode(payload)),
               configured_input=6144, configured_output=2048)
    codec.last_count, codec.section_counts = None, []
    diagnostic = diagnostic_prompt(payload)
    try:
        job = plan.prepare(codec, payload)
    except fixture.Rejected as exc:
        row.update(result="controlled_hold", category=exc.code,
                   admitted_input_tokens=None, diagnostic_input_tokens=len(diagnostic),
                   section_tokens=dict(zip(("instructions_and_state", "schema", "recent_and_summary"),
                                           codec.section_counts)), schema_section_cap=2048)
        assert name.startswith("maximum-") and exc.code == "input_budget"
        rows.append(row)
        continue
    row.update(input_tokens=len(job.ids), result="passed")
    assert job.ids == diagnostic
    assert len(job.ids) <= 6144 and row["inner_bytes"] <= 24000 and row["outer_bytes"] <= 32768
    params = runtime_worker.sampling(job, dynamic=True)
    assert params.n == 1 and params.max_tokens == 2048 and params.temperature == 0
    assert params.structured_outputs.json == job.schema
    validate_xgrammar_grammar(params)
    compiled = compiler.compile_json_schema(job.schema, any_whitespace=False, separators=(",", ":"))
    text = fixture.encode({key: expected[key] for key in plan.DECODE_ORDER}).decode()
    tokens = tokenizer.encode(text, add_special_tokens=False)
    matcher = xgr.GrammarMatcher(compiled, terminate_without_stop_token=True)
    assert all(matcher.accept_token(t) for t in tokens) and matcher.is_terminated()
    assert plan.validate_output(job, tokenizer, text, len(tokens), "stop") == expected
    row["output_tokens"] = len(tokens)
    wrong = deepcopy(expected) if expected["intent"] == "query" else answer()
    if expected["intent"] == "query":
        wrong["measures"][0]["ref"] = "m999"
    bad = fixture.encode({key: wrong[key] for key in plan.DECODE_ORDER}).decode()
    invalid = xgr.GrammarMatcher(compiled, terminate_without_stop_token=True)
    assert not all(invalid.accept_token(t) for t in tokenizer.encode(bad, add_special_tokens=False))
    compiled_rejections += 1
    if expected["intent"] == "query":
        wrong = deepcopy(expected)
        wrong["measures"][0]["aggregate"] = "sum" if expected["measures"][0]["aggregate"] == "avg" else "avg"
        bad = fixture.encode({key: wrong[key] for key in plan.DECODE_ORDER}).decode()
        invalid = xgr.GrammarMatcher(compiled, terminate_without_stop_token=True)
        assert not all(invalid.accept_token(t) for t in tokenizer.encode(bad, add_special_tokens=False))
        compiled_rejections += 1
    rows.append(row)

# Actual token accounting must reject even a valid, byte-bounded small request
# when its declared input allowance is insufficient. Do not use a byte estimate.
payload = cases[2][1]
envelope = inner(payload)
envelope["base_v4"]["context"]["budget"]["input"] = 512
small = replaced(payload, envelope)
try:
    plan.prepare(codec, small)
except fixture.Rejected as exc:
    assert exc.code == "input_budget" and codec.last_count > 512
    negatives.append(dict(case="insufficient-token-budget", measured_input_tokens=codec.last_count,
                          configured_input=512, category=exc.code,
                          outer_bytes=len(fixture.encode(small))))
else:
    raise AssertionError("Actual token cap was not enforced")

# A separate helper boundary proves the configured default total cap with the
# actual chat template. This is not a valid application request or a generation.
codec.last_count = None
try:
    token_budget.rendered(codec, "Return typed data only.", "माप " * 4000, 2048)
except fixture.Rejected as exc:
    assert exc.code == "input_budget" and codec.last_count > 6144
    negatives.append(dict(case="default-total-token-cap-helper", measured_input_tokens=codec.last_count,
                          configured_input=6144, category=exc.code, admitted=False))
else:
    raise AssertionError("Default 6144-token cap was not enforced")

print(json.dumps(dict(policy=plan.MASK, cases=rows, token_negatives=negatives,
                     compiled_rejections=compiled_rejections, weights_loaded=False,
                     gpu_requests=0, source="Windows Docker Linux AMD64")))
