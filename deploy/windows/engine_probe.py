"""Resolve the pinned CUDA engine configuration and SDK inputs without mounting weights or starting an engine."""
import inspect
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns
from uuid import uuid4

from . import fixture, runtime_worker as worker

REQUIRED = dict(backend="xgrammar", device="cuda", dtype="bfloat16", text_only=True,
                processor_cache_gib=0, active=1, queued=1, output_reserve=2048,
                reference_tokens=400, boundary_tokens=6144, weights=False, engine_started=False)


def measure(*, cache=False, mask=False, challenger=False):
    worker.require(sum((mask, cache, challenger)) <= 1)
    from . import runtime_probe
    runtime_probe.check_environment(True)
    names = worker.stage_model.TOKENIZER_FILES
    folder = Path("/tokenizer")
    worker.require({file.name for file in folder.iterdir()} == set(names)
                   and len(names) == 6 and all(not name.endswith(".safetensors") for name in names)
                   and os.statvfs(folder).f_flag & os.ST_RDONLY)
    if challenger:
        from . import cache_profile, challenger_profile
        files = challenger_profile.expected_files()
    else:
        files = worker.stage_model.expected_files()
    for name in names:
        worker.stage_model.verify_file(folder / name, files[name])
    worker.check_telemetry(os.environ, sys.modules)
    import torch

    worker.require(torch.cuda.device_count() == 1 and torch.cuda.get_device_capability() == (8, 9)
                   and torch.cuda.is_bf16_supported(including_emulation=False))
    if cache:
        from . import cache_profile

        return cache_profile.validate(cache_profile.plan(worker.resolve_profile(worker.args_for(folder))))
    raw = (Path("/work") / "control.json").read_bytes()
    control = fixture.decode(raw, 2048)
    worker.context_limit.control(control)
    from vllm.v1.engine.async_llm import AsyncLLM
    from vllm.v1.engine.input_processor import InputProcessor

    start = monotonic_ns()
    config = (challenger_profile.resolve(folder) if challenger
              else worker.resolve_profile(worker.args_for(folder)))
    # Bind only. Do not construct AsyncLLM or dispatch a generation.
    inspect.signature(AsyncLLM.from_vllm_config).bind(config, enable_log_requests=False, disable_log_stats=False)
    processor = InputProcessor(config)
    worker.require(processor.supports_mm_inputs is False)
    tokenizer = worker.token_budget.load_local(folder)
    worker.require(worker.token_budget.check_stops(processor.tokenizer) == worker.token_budget.check_stops(tokenizer))
    standard = worker.proposal.prepare(tokenizer, control)
    exact, _, _ = worker.context_limit.boundary(tokenizer, control)
    for job, count in ((standard, 400), (exact, 6144)):
        task = processor.process_inputs("synthetic", worker.engine_input(job), worker.sampling(job),
                                        supported_tasks=("generate",))
        sampling = task.sampling_params
        worker.require(task.prompt_token_ids == job.ids and len(job.ids) == count and task.mm_features is None
                       and sampling.n == 1 and sampling.max_tokens == job.output == 2048
                       and sampling.structured_outputs.json == worker.sampler_schema(job))
        worker.check_exclusion(sampling, tokenizer)
        if job is standard:
            reference = task
    worker.check_telemetry(os.environ, sys.modules)
    if mask:
        from . import grammar_probe
        return grammar_probe.measure(config, reference, tokenizer, standard)
    if challenger:
        # Both profiles have the same KV head and recurrent-state geometry. Require the actual SDK plan.
        return dict(cache=cache_profile.validate(cache_profile.plan(config)),
                    revision=challenger_profile.REVISION, method=config.model_config.quantization,
                    control=len(standard.ids), boundary=len(exact.ids), output=exact.output)
    return dict(backend=config.structured_outputs_config.backend, device=config.device_config.device_type,
                dtype=str(config.model_config.dtype).removeprefix("torch."), text_only=not processor.supports_mm_inputs,
                processor_cache_gib=int(config.model_config.multimodal_config.mm_processor_cache_gb),
                active=config.scheduler_config.max_num_active_seqs, queued=config.scheduler_config.max_num_queued_reqs,
                output_reserve=exact.output, reference_tokens=len(standard.ids), boundary_tokens=len(exact.ids),
                weights=False, engine_started=False, config_and_inputs_ns=monotonic_ns() - start,
                peak_tensor_bytes=torch.cuda.max_memory_allocated())


def validate(row):
    worker.require(type(row) is dict and row.keys() == REQUIRED.keys() | {"config_and_inputs_ns", "peak_tensor_bytes"})
    for key, expected in REQUIRED.items():
        worker.require(type(row[key]) is type(expected) and row[key] == expected)
    worker.require(type(row["config_and_inputs_ns"]) is int and 0 < row["config_and_inputs_ns"] <= 150 * 10**9)
    worker.require(type(row["peak_tensor_bytes"]) is int and row["peak_tensor_bytes"] == 0)
    return row


def command(name, stage, *, cache=False, mask=False, challenger=False):
    from . import checks_image as kit, gpu_kit, runtime_check
    worker.require(sum((mask, cache, challenger)) <= 1)
    receiver = "--mask-receiver" if mask else "--cache-receiver" if cache else "--receiver"
    if challenger:
        receiver = "--candidate-receiver"
    return [*runtime_check.isolated_run(name, True), kit.mount(stage / "work", "/work"),
            kit.mount(stage / "tokenizer", "/tokenizer"), "--workdir=/work", "--entrypoint=python3",
            gpu_kit.DIGEST, "-B", "-m", "deploy.windows.engine_probe", receiver]


def candidate_report(raw, gpu):
    from . import cache_profile, challenger_profile
    worker.require(type(raw) is dict and set(raw) == {"cache", "revision", "method", "control", "boundary", "output"}
                   and raw["revision"] == challenger_profile.REVISION and raw["method"] == "compressed-tensors"
                   and all(type(raw[k]) is int and raw[k] == n
                           for k, n in (("control", 400), ("boundary", 6144), ("output", 2048))))
    return raw | cache_profile.budget(raw["cache"], gpu, challenger_profile.STORED_BYTES)


def run(*, cache=False, mask=False, challenger=False):
    from . import (cache_profile, catalogue_tokens, checks_image as kit, compose, driver_media, gpu_kit,
                   qualification_case, qualify_cuda, resident, runtime_check)
    worker.require(sum((mask, cache, challenger)) <= 1)
    if challenger:
        from . import challenger_profile, pilot_gates
        pilot_gates.check("K26")
    host, boot = compose.device_preflight()
    resident.check_machine(host)
    root = resident.store()
    kit.require_local()
    worker.require(not resident.pending(root) and not resident.existing())
    gpu_kit.inspect_local()
    model = root / "models" / (challenger_profile.REVISION if challenger else worker.PIN["revision"])
    if cache:
        payload = cache_profile.payload_bytes(model)
    else:
        control = qualification_case.read()
    name = "kestrel-runtime-" + uuid4().hex
    with TemporaryDirectory(prefix="kestrel-profile-") as tmp:
        stage = Path(tmp).resolve()
        worker.require(not stage.is_relative_to(fixture.ROOT))
        modules = resident.MODULES + ("runtime_probe", "engine_probe")
        if cache or challenger:
            modules += ("cache_profile",)
        if challenger:
            modules += ("challenger_profile", "fp8_probe")
            kit.copy_inputs(stage / "work", ("deploy/windows/qwen9b.files.json",))
        if mask:
            modules += ("grammar_probe",)
        kit.copy_inputs(stage / "work", resident.INPUTS + tuple(f"deploy/windows/{m}.py" for m in modules))
        if not cache:
            (stage / "work" / "control.json").write_bytes(fixture.encode(control) + b"\n")
        if challenger:
            catalogue_tokens.copy_checked(model, stage / "tokenizer", challenger=True)
        else:
            catalogue_tokens.copy_checked(model, stage / "tokenizer")
        try:
            cmd = command(name, stage, cache=cache, mask=mask, challenger=challenger)
            result = subprocess.run(cmd, timeout=150, capture_output=True)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            runtime_check.stop_own(name)
            raise
        worker.require(result.returncode == 0 and 0 < len(result.stdout) <= 4096)
        raw = fixture.decode(result.stdout.splitlines()[-1], 1024)
        if challenger:
            report = candidate_report(raw, host["gpu"][0])
        elif mask:
            from . import grammar_probe
            report = grammar_probe.validate(raw)
            runtime_check.validate_bounds(report, host)
        else:
            report = cache_profile.budget(raw, host["gpu"][0], payload) if cache else validate(raw)
    worker.require(qualify_cuda.check_stability(driver_media.probe("stability")) == boot)
    if cache or mask or challenger:
        worker.require(not resident.pending(root) and not resident.existing())
        resident.check_machine(driver_media.probe("host"))
    return report


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--candidate-receiver"]:
            result = measure(challenger=True)
        elif sys.argv[1:] == ["--device-candidate"]:
            result = run(challenger=True)
        elif sys.argv[1:] == ["--cache-receiver"]:
            result = measure(cache=True)
        elif sys.argv[1:] == ["--mask-receiver"]:
            result = measure(mask=True)
        elif sys.argv[1:] == ["--device-mask"]:
            result = run(mask=True)
        elif sys.argv[1:] == ["--receiver"]:
            result = validate(measure())
        elif sys.argv[1:] == ["--device-cache"]:
            result = run(cache=True)
        elif sys.argv[1:] == ["--device"]:
            result = run()
        else:
            sys.exit("Use --device, --device-mask, --device-cache or --device-candidate on Windows. No model is started.")
        print(json.dumps(result, sort_keys=True))
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, IndexError, subprocess.SubprocessError):
        sys.exit("Engine profile check held. Review local device, SDK and offline fixture compatibility.")
