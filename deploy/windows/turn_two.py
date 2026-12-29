"""Offline MAC-K23-002 review only. No model, live schema substitution or effect dispatch."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import fixture, token_budget

ANCHOR = "11761bb4a4ee169246c9d501d5ae756f2f77771c"
DIGEST = "22f4e7d3def2518c0c2168fd8c68eeba94b5fbaf728e2c571e88d622181853ee"
VECTOR = "eval/memory/v1/proposal.json"
PERIOD = {"start": "2024-01-01", "end_exclusive": "2025-01-01"}
METRICS = {"input_tokens", "content_tokens", "template_overhead", "schema_tokens",
           "aliases_and_schema_tokens", "core_tokens", "history_tokens", "candidate_schema_tokens",
           "unsupported_arrays", "state_controls", "grammar_controls", "output_reserve"}


def require(ok):
    if not ok:
        raise ValueError("turn_two_mismatch")


def vector(raw):
    require(len(raw) == 1959 and sha256(raw).hexdigest() == DIGEST)
    doc = fixture.decode(raw)
    require(fixture.encode(doc) + b"\n" == raw)
    return doc


def original():
    from . import coordination as peer

    peer.require_reviewed(ANCHOR, ANCHOR)
    key = ANCHOR + ":" + VECTOR
    require(peer.git("cat-file", "-s", key).strip() == b"1959")
    raw = peer.git("cat-file", "blob", key)
    vector(raw)
    return raw


def candidate(schema):
    """For this year-only test vector, require both mutable lists to be empty."""
    strict = deepcopy(schema)
    fields = strict["properties"]
    require(fields["dimensions"]["uniqueItems"] is True)
    require(fields["changes"]["items"]["properties"]["values"]["uniqueItems"] is True)
    for name in ("dimensions", "changes"):
        fields[name] = {"const": []}
    return strict


def delta():
    return dict(action="analysis", metric="e1", period=dict(PERIOD), dimensions=[], changes=[],
                population="all_permitted", source=None, top_n=None, comparison="none")


def retained(prior, reply, result):
    """An independent fixed-case oracle. No policy, permission or execution decision."""
    def canonical(value):
        return json.dumps(value, sort_keys=True, allow_nan=False)

    return (canonical(reply) == canonical(delta())
            and canonical(dict(prior, period=PERIOD)) == canonical(result))


def check_state(payload):
    prior = payload["state"]["analysis"]
    require(payload["aliases"]["e8"] == "F" and
            prior["filters"][-1] == {"field": "e2", "operator": "exclude", "values": ["e8"]})
    expected = dict(prior, period=PERIOD)
    require(retained(prior, delta(), expected))
    bad = [dict(expected, filters=prior["filters"][:1]), dict(expected, calendar="invalid"),
           dict(expected, population="fixed"), dict(expected, cohort={"source": "e3"}),
           dict(expected, dimensions=["e2"]), dict(expected, period=prior["period"])]
    require(not any(retained(prior, delta(), row) for row in bad))
    require(not retained(prior, dict(delta(), action="create_draft"), expected))
    require(not retained(prior, dict(delta(), metric="e9"), expected))
    return len(bad) + 2


def grammar(tokenizer, schema):
    import xgrammar as xgr
    from jsonschema import Draft202012Validator, FormatChecker
    from vllm.exceptions import VLLMValidationError
    from vllm.sampling_params import SamplingParams, StructuredOutputsParams
    from vllm.v1.structured_output.backend_xgrammar import (
        has_xgrammar_unsupported_json_features, validate_xgrammar_grammar,
    )

    def supported(spec):
        params = SamplingParams(temperature=0, structured_outputs=StructuredOutputsParams(json=spec))
        try:
            validate_xgrammar_grammar(params)
        except VLLMValidationError:
            return False
        return True

    fields = schema["properties"]
    targets = (fields["dimensions"], fields["changes"]["items"]["properties"]["values"])
    require(not supported(schema) and has_xgrammar_unsupported_json_features(schema))
    for array in targets:
        require(has_xgrammar_unsupported_json_features(array))
        require(not has_xgrammar_unsupported_json_features({k: v for k, v in array.items()
                                                           if k != "uniqueItems"}))
    strict = candidate(schema)
    require(supported(strict))
    checker = Draft202012Validator(schema, format_checker=FormatChecker())
    require(checker.is_valid(delta()))
    info = xgr.TokenizerInfo.from_huggingface(tokenizer)
    compiler = xgr.GrammarCompiler(info, max_threads=1)
    compiled = compiler.compile_json_schema(fixture.encode(strict).decode())

    def accepts(row):
        matcher = xgr.GrammarMatcher(compiled)
        tokens = tokenizer.encode(fixture.encode(row).decode(), add_special_tokens=False)
        return all(matcher.accept_token(t) for t in tokens) and matcher.is_completed()

    require(accepts(delta()))
    bad = [dict(delta(), dimensions=["e2", "e2"]), dict(delta(), metric="e9"),
           dict(delta(), action="create_draft"), dict(delta(), unsupported=True),
           dict(delta(), changes=[dict(field="e2", operation="remove", values=[])])]
    # A legal change in the general schema is still outside this authorized turn.
    require(checker.is_valid(bad[-1]) and not any(checker.is_valid(row) for row in bad[:-1]))
    require(not any(accepts(row) for row in bad))
    return len(targets), len(bad)


def measure(doc):
    from importlib.metadata import version
    from vllm.renderers.hf import safe_apply_chat_template

    require([version(k) for k in ("vllm", "transformers", "xgrammar")] == ["0.33.0", "5.20.2", "0.2.8"])
    tokenizer = token_budget.load_local("/tokenizer")
    messages, schema = doc["messages"], doc["schema"]
    require(len(messages) == 1 and messages[0]["role"] == "user")
    content = messages[0]["content"]
    token_budget.check_text(tokenizer, content)
    payload = fixture.decode(content.encode())
    core = {key: payload[key] for key in ("instruction", "state", "current_request")}
    # Explicit pinned template. Do not send the separate decoder schema as message text.
    opts = dict(add_generation_prompt=True, enable_thinking=False, tokenize=True)
    ids = tokenizer.apply_chat_template(messages, **opts, return_dict=False, truncation=False)
    rendered = safe_apply_chat_template(None, tokenizer, messages,
                                        chat_template=tokenizer.chat_template, **opts)
    require(rendered == ids)
    output = fixture.PROFILE["output_cap"]
    token_budget.enforce_count(len(ids), output)
    text_tokens = len(tokenizer.encode(content, add_special_tokens=False))
    count = token_budget.section_size
    arrays, controls = grammar(tokenizer, schema)
    return dict(input_tokens=len(ids), content_tokens=text_tokens, template_overhead=len(ids) - text_tokens,
                output_reserve=output, core_tokens=count(tokenizer, "instructions_and_state", core),
                aliases_and_schema_tokens=count(tokenizer, "schema",
                                                {"aliases": payload["aliases"], "schema": schema}),
                history_tokens=count(tokenizer, "recent_and_summary", payload["prior_topics"]),
                schema_tokens=count(tokenizer, "schema", schema),
                candidate_schema_tokens=count(tokenizer, "schema", candidate(schema)),
                unsupported_arrays=arrays, grammar_controls=controls, state_controls=check_state(payload))


def public_report(raw):
    row = fixture.decode(raw, 2048)
    require(row.keys() == METRICS and all(type(v) is int and 0 <= v <= 65536 for v in row.values()))
    require(row["state_controls"] == 8 and row["grammar_controls"] == 5 and row["unsupported_arrays"] == 2)
    require(row["content_tokens"] + row["template_overhead"] == row["input_tokens"])
    require(row["output_reserve"] == fixture.PROFILE["output_cap"] and row["content_tokens"] > 0)
    token_budget.enforce_count(row["input_tokens"], row["output_reserve"])
    return dict(row, original_xgrammar=False, narrower_fixture_only=True, live_model=False)


def run():
    from . import catalogue_tokens, checks_image as kit, gpu_kit, stage_model

    raw = original()
    gpu_kit.inspect_local()
    folder = Path(os.environ["LOCALAPPDATA"]) / "Kestrel/development/models" / stage_model.PIN["revision"]
    with TemporaryDirectory(prefix="kestrel-k23-") as tmp:
        root = Path(tmp).resolve()
        require(not root.is_relative_to(kit.ROOT))
        catalogue_tokens.copy_checked(folder, root / "tokenizer")
        kit.copy_inputs(root / "work", ("contracts/workflow.json", "examples/agent.json",
                                       "deploy/windows/fixture.py", "deploy/windows/token_budget.py",
                                       "deploy/windows/turn_two.py"))
        command = ["docker", "run", "--rm", "-i", "--network=none", "--pull=never", "--read-only",
                   "--cap-drop=ALL", "--security-opt=no-new-privileges", "--user=65534:65534",
                   "--memory=3g", "--memory-swap=3g", "--cpus=2", "--pids-limit=96",
                   "--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=256m", "--workdir=/work",
                   "--env=HOME=/tmp", "--env=HF_HUB_OFFLINE=1", "--env=HF_HUB_DISABLE_TELEMETRY=1",
                   "--env=TOKENIZERS_PARALLELISM=false", "--env=OMP_NUM_THREADS=1",
                   "--env=VLLM_NO_USAGE_STATS=1", "--env=VLLM_LOGGING_LEVEL=ERROR",
                   "--env=CUDA_VISIBLE_DEVICES=", "--env=VLLM_TARGET_DEVICE=cpu",
                   kit.mount(root / "tokenizer", "/tokenizer"), kit.mount(root / "work", "/work"),
                   "--entrypoint=python3", gpu_kit.DIGEST, "-B", "-m", "deploy.windows.turn_two", "--cpu"]
        result = subprocess.run(command, input=raw, capture_output=True, timeout=180)
        require(result.returncode == 0)
        return public_report(result.stdout)


if __name__ == "__main__":
    if sys.argv[1:] == ["--cpu"]:
        require({p.name for p in Path("/sys/class/net").iterdir()} == {"lo"})
        require(not Path("/dev/dxg").exists() and not Path("/dev/nvidia0").exists())
        require({p.name for p in Path("/tokenizer").iterdir()} ==
                {"config.json", "tokenizer_config.json", "tokenizer.json", "vocab.json", "merges.txt",
                 "chat_template.jinja"})
        print(json.dumps(measure(vector(sys.stdin.buffer.read(1960))), sort_keys=True))
    elif not sys.argv[1:]:
        try:
            print(json.dumps(run(), sort_keys=True))
        except (OSError, RuntimeError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            sys.exit("K23 CPU review held. Check the pinned vector, tokenizer and decoder compatibility.")
    else:
        sys.exit("No host options accepted")
