"""Offline CPU-only proposal template, grammar and SDK checks. No model, GPU or service."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from . import (catalogue_tokens, checks_image, context_limit, development_cases, fixture, history_budget,
               gpu_kit, period_cases, positive_cases, proposal, qualification_case, runtime_worker,
               stage_model, stream_probe, token_budget)
from .gpu_kit import require

EXPECTED = {"t4", "t5", "clarify", "lookup", "edit", "retention", "exclude", "rank", "monthly"}


def verify_controls(tokenizer, compiler):
    import xgrammar as xgr
    from vllm.v1.structured_output.backend_xgrammar import (
        has_xgrammar_unsupported_json_features as unsupported, validate_xgrammar_grammar)

    counts = {}
    for name, context, expected in development_cases.controls():
        payload = proposal.request(context)
        job = proposal.prepare(tokenizer, payload)
        require(not unsupported(job.schema), name + "_unsupported")
        params = runtime_worker.sampling(job)
        require(params.n == 1 and params.max_tokens == 2048 and params.temperature == 0
                and params.structured_outputs.json == runtime_worker.sampler_schema(job)
                and params.structured_outputs.json is not job.schema,
                "sampling_profile")
        validate_xgrammar_grammar(params)
        compiled = compiler.compile_json_schema(runtime_worker.sampler_schema(job))
        match = xgr.GrammarMatcher(compiled, terminate_without_stop_token=True)
        content = fixture.encode(expected).decode()
        tokens = tokenizer.encode(content, add_special_tokens=False)
        require(all(match.accept_token(i) for i in tokens) and match.is_terminated(),
                name + "_grammar")
        answer = proposal.validate_output(job, tokenizer, content, len(tokens), "stop")
        reply = proposal.completion("f" * 32, answer)
        require(proposal.verify(payload, reply) == expected, "proposal_changed")
        for finish, count, raw in (("length", len(tokens), content), ("stop", 2049, content),
                                   ("stop", len(tokens), content[:-1]), ("stop", len(tokens), "{}")):
            try:
                proposal.validate_output(job, tokenizer, raw, count, finish)
            except fixture.Rejected:
                continue
            raise ValueError("invalid_proposal_accepted")
        counts[name] = [len(job.ids), len(tokens)]
    for key in ("request", "summary"):
        context = development_cases.context()
        context[key] = " अ" * (1250 if key == "request" else 1601)
        try:
            proposal.prepare(tokenizer, proposal.request(context))
        except fixture.Rejected as exc:
            require(exc.code == "input_budget", "invalid_narrowing")
        else:
            raise ValueError("missing_input_cap")
    return counts


def measure(tokenizer, paired=False, *, history=False, positive=False, dynamic=False):
    import xgrammar as xgr

    args = runtime_worker.args_for(Path("/tokenizer"), dynamic=dynamic)
    require(args.structured_outputs_config.disable_any_whitespace is dynamic, "whitespace_policy")
    require(args.max_model_len == 8192 and args.dtype == "bfloat16" and args.language_model_only
            and args.max_num_seqs == args.max_num_active_seqs == args.max_num_queued_reqs == 1
            and args.max_num_queued_tokens == 6144 and args.gpu_memory_utilization == 0.80
            and args.structured_outputs_config.backend == "xgrammar" and not args.trust_remote_code
            and not args.enable_log_requests and not args.enable_prefix_caching, "engine_profile")
    info = xgr.TokenizerInfo.from_huggingface(tokenizer)
    compiler = xgr.GrammarCompiler(info, max_threads=2, cache_enabled=False)
    if dynamic:
        from . import dynamic_probe
        return dynamic_probe.measure(tokenizer, compiler)
    if positive:
        with Path("/work/requests.bin").open("rb") as f:
            return positive_cases.measure(tokenizer, compiler, f.read(positive_cases.LIMIT + 1))
    if history:
        control = qualification_case.validate(Path("/work/control.json").read_bytes(), "adapter")
        return period_cases.measure(tokenizer, compiler, control)
    if paired:
        return qualification_case.measure(tokenizer, compiler, Path("/work/control.json").read_bytes())
    return verify_controls(tokenizer, compiler)


def report(data):
    require(type(data) is dict and set(data) == EXPECTED, "report_fields")
    for pair in data.values():
        require(type(pair) is list and len(pair) == 2 and all(type(v) is int for v in pair),
                "report_values")
        token_budget.enforce_count(*pair)
    return data


def run(paired=False, *, limits=False, history=False, stream=False, schedule=False, positive=False, dynamic=False, from_kit=False):
    from . import dynamic_probe
    modes = ((paired, "--projection", qualification_case.report), (limits, "--limits", context_limit.report),
             (history, "--history", period_cases.report), (stream, "--stream", stream_probe.report),
             (schedule, "--schedule", history_budget.schedule_report), (positive, "--positive", positive_cases.report),
             (dynamic, "--dynamic", dynamic_probe.report))
    require(type(from_kit) is bool and all(type(enabled) is bool for enabled, *_ in modes), "single_check")
    selected = [(option, check) for enabled, option, check in modes if enabled]
    require(len(selected) <= 1, "single_check")
    require(not from_kit or selected, "control_required")
    require(not ((positive or dynamic) and from_kit), "reviewed_inputs_required")
    option, reporting = selected[0] if selected else (None, report)
    control = None
    if positive:
        control = positive_cases.read()
    elif option is not None and not dynamic:
        control = qualification_case.cpu_control() if from_kit else qualification_case.read()
    gpu_kit.inspect_local()
    folder = Path(os.environ["LOCALAPPDATA"]) / "Kestrel/development/models" / stage_model.PIN["revision"]
    with tempfile.TemporaryDirectory(prefix="kestrel-grammar-") as temporary:
        root = Path(temporary).resolve()
        require(not root.is_relative_to(fixture.ROOT), "private_scratch")
        catalogue_tokens.copy_checked(folder, root / "tokenizer")
        work = root / "work"
        inputs = ("checks/queue.py", "contracts/agent.schema.json", "contracts/workflow.json",
                  "examples/agent.json", "deploy/windows/Dockerfile.checks", "deploy/windows/checks.lock",
                  "deploy/windows/runtime.json", "deploy/windows/qwen4b.files.json")
        modules = ("catalogue_tokens", "checks_image", "context_limit", "coordination", "development_cases",
                   "fixture", "gpu_kit", "history_budget", "period_cases", "positive_cases", "template_probe",
                   "proposal", "qualification_case", "runtime_worker",
                   "pilot_gates", "readiness", "schema_probe", "stage_model", "stream_probe", "token_budget")
        if dynamic:
            modules += ("dynamic_plan", "dynamic_probe", "catalogue_scope", "plan_labels",
                        "plan_constraints", "plan_periods")
        checks_image.copy_inputs(work, inputs + tuple(f"deploy/windows/{name}.py" for name in modules))
        cmd = ["docker", "run", "--rm", "--network=none", "--pull=never", "--read-only", "--user=65534:65534",
               "--cap-drop=ALL", "--security-opt=no-new-privileges", "--workdir=/work", "--log-driver=none",
               "--memory=5g", "--memory-swap=5g", "--pids-limit=128", "--cpus=2",
               "--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=256m", "--env=HOME=/tmp", "--env=OMP_NUM_THREADS=1",
               "--env=TOKENIZERS_PARALLELISM=false", "--env=HF_HUB_OFFLINE=1", "--env=CUDA_VISIBLE_DEVICES=",
               "--env=HF_HUB_DISABLE_TELEMETRY=1", "--env=VLLM_NO_USAGE_STATS=1", "--env=VLLM_LOGGING_LEVEL=ERROR",
               *("--env=" + k + "=" + v for k, v in runtime_worker.NO_EXPORT.items()),
               checks_image.mount(root / "tokenizer", "/tokenizer"), checks_image.mount(work, "/work"),
               "--entrypoint=python3", gpu_kit.DIGEST, "-B", "-m", "deploy.windows.schema_probe", "--receiver"]
        if dynamic:
            cmd.append(option)
        elif control is not None:
            if positive:
                (work / "requests.bin").write_bytes(control)
            else:
                (work / "control.json").write_bytes(fixture.encode(control) + b"\n")
            cmd.append(option)
        result = subprocess.run(cmd, capture_output=True, timeout=180)
        if result.returncode:
            # Report only exception types and fixed check names. Do not copy logs or vector content.
            import re
            lines = result.stderr.decode(errors="ignore").splitlines()
            for line in reversed(lines):
                match = re.fullmatch(r"([A-Za-z]+Error): (.*)", line)
                if match:
                    reason, detail = match.groups()
                    if reason == "ValueError" and re.fullmatch(r"[a-z_]{1,64}", detail):
                        reason = detail
                    raise ValueError("grammar_probe_" + reason)
            raise ValueError("grammar_receiver")
        return reporting(fixture.decode(result.stdout.splitlines()[-1], 4096))


if __name__ == "__main__":
    try:
        if sys.argv[1:] in (["--receiver"], ["--receiver", "--projection"], ["--receiver", "--limits"],
                            ["--receiver", "--history"], ["--receiver", "--stream"], ["--receiver", "--schedule"],
                            ["--receiver", "--positive"], ["--receiver", "--dynamic"]):
            require({p.name for p in Path("/sys/class/net").iterdir()} == {"lo"}, "network")
            require(not Path("/dev/dxg").exists() and not Path("/dev/nvidia0").exists(), "unexpected_device")
            require({p.name for p in Path("/tokenizer").iterdir()} == set(catalogue_tokens.FILES), "unexpected_file")
            tokenizer = token_budget.load_local("/tokenizer")
            if "--dynamic" in sys.argv:
                result = measure(tokenizer, dynamic=True)
            elif "--positive" in sys.argv:
                result = measure(tokenizer, positive=True)
            elif "--schedule" in sys.argv:
                control = qualification_case.validate(Path("/work/control.json").read_bytes(), "adapter")
                result = history_budget.schedule(tokenizer, control)
            elif "--stream" in sys.argv:
                control = qualification_case.validate(Path("/work/control.json").read_bytes(), "adapter")
                result = asyncio.run(stream_probe.measure(tokenizer, control))
            elif "--limits" in sys.argv:
                control = qualification_case.validate(Path("/work/control.json").read_bytes(), "adapter")
                result = context_limit.report(context_limit.measure(tokenizer, control))
            elif "--history" in sys.argv:
                result = measure(tokenizer, history=True)
            else:
                paired = "--projection" in sys.argv
                reporting = qualification_case.report if paired else report
                result = reporting(measure(tokenizer, paired))
            print(json.dumps(result, sort_keys=True))
        else:
            args = sys.argv[1:]
            from_kit = args[:1] == ["--from-kit"]
            if from_kit:
                args = args[1:]
            if args not in ([], ["--projection"], ["--limits"], ["--history"], ["--stream"], ["--schedule"],
                            ["--positive"], ["--dynamic"]):
                sys.exit("Use --dynamic, --positive or [--from-kit] with --projection, --limits, --history, --schedule or --stream")
            print(json.dumps(run("--projection" in args, limits="--limits" in args, history="--history" in args,
                                 stream="--stream" in args, schedule="--schedule" in args,
                                 positive="--positive" in args, dynamic="--dynamic" in args, from_kit=from_kit),
                             sort_keys=True))
    except (OSError, ValueError, IndexError, subprocess.SubprocessError) as error:
        if "--receiver" in sys.argv:
            raise
        sys.exit(str(error) if type(error) is ValueError else "Offline schema check failed")
