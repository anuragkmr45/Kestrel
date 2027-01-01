"""Model-free compatibility of the immutable K19 runtime. No image changes or model mount."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
from uuid import uuid4

from . import (attention_probe, checks_image as kit, compose, driver_media, fp8_probe, gpu_kit, offline_checks, pilot_gates,
               qualify_cuda, runtime_log, runtime_probe)
from .gpu_kit import require

PROBE = Path(runtime_probe.__file__).resolve()
ATTENTION = Path(attention_probe.__file__).resolve()
FP8 = Path(fp8_probe.__file__).resolve()
LABEL = "org.kestrel.runtime-probe"
COMMON = {"packages": 277, "selected": 199, "pip_conflicts": 2, "nccl_runtime": 23102, "nccl_headers": 23007,
          "in_memory_spans": 0, "external_export": False, "weights": False}
FIELDS = {"operation_ns", "free_mib", "total_mib", "peak_allocated_bytes"}


def isolated_run(name, device):
    args = ["docker", "run", "--rm", "--pull=never", "--name=" + name, "--label=" + LABEL + "=" + name,
            "--platform=linux/amd64", "--network=none", "--cap-drop=ALL", "--security-opt=no-new-privileges",
            "--read-only", "--user=65534:65534", "--memory=5g", "--memory-swap=5g", "--pids-limit=128", "--cpus=2",
            "--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=256m", "--log-driver=none", "--env=HOME=/tmp",
            "--env=PIP_NO_INDEX=1", "--env=PIP_DISABLE_PIP_VERSION_CHECK=1", "--env=HF_HUB_OFFLINE=1",
            "--env=VLLM_NO_USAGE_STATS=1", "--env=OMP_NUM_THREADS=1", "--env=VLLM_LOGGING_LEVEL=ERROR",
            "--env=DO_NOT_TRACK=1", "--env=HF_HUB_DISABLE_TELEMETRY=1", "--env=CUDA_CACHE_DISABLE=1"]
    args.extend("--env=" + k + "=" + v for k, v in runtime_probe.DISABLED.items())
    if device:
        # Triton maps its compiled cuda_utils shared object. Keep /tmp non-executable.
        args.extend(("--tmpfs=/run/kestrel-cache:rw,exec,nosuid,nodev,size=128m,uid=65534,gid=65534,mode=0700",
                     "--env=TRITON_CACHE_DIR=/run/kestrel-cache/triton"))
        args.extend(("--gpus=device=0", "--env=NVIDIA_DRIVER_CAPABILITIES=compute,utility", "--env=NCCL_DEBUG=WARN",
                     "--env=NCCL_SOCKET_IFNAME=lo", "--env=VLLM_HOST_IP=127.0.0.1"))
    return args


def command(name, device, *, fp8=False, attention=None):
    require(attention is None or (attention in ("flash", "gdn") and device and not fp8), "invalid_mode")
    args = isolated_run(name, device)
    args.append(kit.mount(PROBE, "/probe.py"))
    script = "/probe.py"
    if fp8:
        script = "/fp8.py"
        args.append(kit.mount(FP8, script))
    if attention:
        script = "/attention.py"
        args.append(kit.mount(ATTENTION, script))
    mode = "--recurrent" if attention == "gdn" else "--device" if device else "--cpu"
    return [*args, "--entrypoint=python3", gpu_kit.DIGEST, "-I", "-B", script, mode]


def validate_fp8(row, host=None):
    require(type(row) is dict and set(row) == {"packages", "files", "mode", "matrices", "exact",
                                                 "model_loaded", "fit_tested", "device"}
            and row["packages"] == fp8_probe.VERSIONS and type(row["files"]) is type(row["matrices"]) is int
            and row["files"] == len(fp8_probe.PINS) and row["matrices"] == 2 and row["exact"] is True
            and row["model_loaded"] is row["fit_tested"] is False, "fp8_report")
    info = row["device"]
    if host is None:
        require(row["mode"] == "cpu_reference" and info is None, "unexpected_device")
    else:
        require(row["mode"] == "cutlass_sm89" and type(info) is dict and info.keys() == FIELDS
                and all(type(v) is int and v > 0 for v in info.values()), "fp8_native")
        validate_bounds(info, host)
    return row


def validate_bounds(data, host):
    require(abs(data["total_mib"] - host["gpu"][0]["total_mib"]) <= 2
            and data["total_mib"] >= data["free_mib"] > data["total_mib"] * .85
            and data["operation_ns"] <= 60 * 10**9 and data["peak_allocated_bytes"] <= 256 * 2**20,
            "device_bounds")


def validate_attention(data, host, attention="flash"):
    require(attention in ("flash", "gdn") and type(data) is dict, "attention_probe")
    expected = dict(decode=1, guard_intact=True, weights=False, engine_started=False)
    tuning = set()
    if attention == "gdn":
        expected.update(backend="triton_gdn", prefill=65, conv_exact=True, zero_value=True)
        bounds = dict(conv_error=1/128, prefill_error=1/1024, decode_error=1/1024, state_before_error=1/256,
                      state_after_error=1/256, decode_signal=1.)
        minimum = 2 * 32 * 128 * 128 * 4
        require(type(data.get("decode_signal")) is float and data["decode_signal"] > 1/256, "decode_signal")
        tuning = {"cold_peak_bytes", "cold_other_bytes", "tuning_cycles", "cold_ns"}
        require(all(type(data.get(k)) is int and data[k] > 0 for k in tuning)
                and data["cold_ns"] <= 60 * 10**9 and data["tuning_cycles"] < attention_probe.EVENT_LIMIT // 2
                and minimum <= data["cold_other_bytes"] <= 32 * 2**20
                and 256 * 2**20 < data["cold_peak_bytes"] <= 288 * 2**20, "tuning_budget")
    else:
        expected.update(fa=2, prefill=528, cache_exact=True)
        bounds = dict(prefill_error=1/128, decode_error=1/128)
        minimum = 3 * 528 * 4 * 512 * 2
    require(set(data) == FIELDS | set(bounds) | set(expected) | tuning
            and all(type(data[k]) is type(v) and data[k] == v for k, v in expected.items())
            and all(type(data[k]) is int and data[k] > 0 for k in FIELDS)
            and all(type(data[k]) is float and 0 <= data[k] <= limit for k, limit in bounds.items())
            and data["peak_allocated_bytes"] >= minimum, "attention_probe")
    validate_bounds(data, host)
    require(not tuning or data["peak_allocated_bytes"] <= 32 * 2**20, "warm_peak")
    return data


def validate(row, host=None):
    require(type(row) is dict and set(row) == {*COMMON, "device"}
            and all(type(row[k]) is type(v) and row[k] == v for k, v in COMMON.items()), "dependency_probe")
    data = row["device"]
    if host is None:
        require(data is None, "unexpected_device")
    else:
        require(type(data) is dict and set(data) == FIELDS | {"collective", "kernel", "kernel_equal"}
                and all(type(data[k]) is int and data[k] > 0 for k in FIELDS)
                and data["kernel_equal"] is True and data["kernel"] == "bf16_rms_norm"
                and data["collective"] == "one_rank", "device_probe")
        validate_bounds(data, host)
    return row


def stop_own(name):
    records = kit.docker("container", "ls", "-aq", "--no-trunc", "--filter", "name=^/" + name + "$",
                         capture=True, timeout=10)
    if not records:
        return
    require(re.fullmatch("[a-f0-9]{64}", records), "container_identity")
    item, = json.loads(kit.docker("container", "inspect", records, capture=True, timeout=10))
    require(item["Config"]["Labels"].get(LABEL) == name and item["Name"] == "/" + name
            and item["Id"] == records and item["Config"]["Image"] == gpu_kit.DIGEST, "container_identity")
    kit.docker("stop", "--time=10", records, capture=True, timeout=20)


def execute(host, *, fp8=False, attention=None):
    if attention is not None:
        require(attention in ("flash", "gdn") and host is not None and not fp8, "invalid_mode")
        pilot_gates.check("K19")
        gpu_kit.regular(ATTENTION)
    if fp8:
        if host is not None:
            pilot_gates.check("R11")
        gpu_kit.regular(FP8)
    gpu_kit.inspect_local()
    gpu_kit.regular(PROBE)
    name = "kestrel-runtime-" + uuid4().hex
    try:
        result = subprocess.run(command(name, host is not None, fp8=fp8, attention=attention),
                                timeout=150, capture_output=True)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        stop_own(name)
        raise
    require(0 < len(result.stdout) <= 2048, runtime_log.device_error(result.stderr))
    data = gpu_kit.parse(result.stdout)
    if (result.returncode != 0 and attention == "gdn" and type(data) is dict and set(data) == {"failure"}
            and type(data["failure"]) is str and data["failure"] in attention_probe.HISTORY_FAILURES):
        raise ValueError(data["failure"])
    require(result.returncode == 0, "runtime_failed")
    if attention:
        return validate_attention(data, host, attention)
    return validate_fp8(data, host) if fp8 else validate(data, host)


def attention_check(device, attention="flash"):
    """Stationary K19 diagnostic. Never write a restart, dependency or serving receipt."""
    from . import cache_profile, resident, stage_model

    require(device, "device_required")
    require(attention in ("flash", "gdn"), "invalid_mode")
    with runtime_log.measure("bf16_recurrent" if attention == "gdn" else "bf16_attention"):
        host, boot = compose.device_preflight()
        resident.check_machine(host)
        root = resident.store()
        kit.require_local()
        require(not resident.pending(root) and not resident.existing(), "resident")
        directory = root / "models" / stage_model.PIN["revision"]
        spec = directory / "config.json"
        require(spec.resolve(strict=True) == spec, "config_path")
        stage_model.verify_file(spec, stage_model.expected_files()["config.json"])
        config = gpu_kit.parse(spec.read_bytes())["text_config"]
        if attention == "gdn":
            require((config["linear_num_key_heads"], config["linear_num_value_heads"], config["linear_key_head_dim"],
                     config["linear_value_head_dim"], config["linear_conv_kernel_dim"], config["mamba_ssm_dtype"],
                     config["hidden_act"]) == (attention_probe.KEYS, attention_probe.VALUES, attention_probe.DIM,
                     attention_probe.DIM, attention_probe.TAPS, "float32", "silu"), "recurrent_dimensions")
        else:
            require((cache_profile.reference()["full_block"], config["num_attention_heads"],
                     config["num_key_value_heads"], config["head_dim"]) ==
                    (attention_probe.PAGE, attention_probe.QUERIES, attention_probe.KV, attention_probe.WIDTH),
                    "attention_dimensions")
        before = [kit.hash_file(p) for p in (PROBE, ATTENTION)]
        result = execute(host, attention=attention)
        require(qualify_cuda.check_stability(driver_media.probe("stability")) == boot
                and [kit.hash_file(p) for p in (PROBE, ATTENTION)] == before
                and not resident.pending(root) and not resident.existing(), "probe_changed")
        return result


def fp8_check(device):
    """R11 checks a weightless operator after K21 and K22. No challenger media or dispatch."""
    from . import resident

    with runtime_log.measure("fp8_device" if device else "fp8_cpu"):
        if not device:
            return execute(None, fp8=True)
        pilot_gates.check("R11")
        root = resident.preflight()
        host, boot = compose.device_preflight()
        resident.check_machine(host)
        require(not resident.pending(root) and not resident.existing(), "resident")
        result = execute(host, fp8=True)
        require(qualify_cuda.check_stability(driver_media.probe("stability")) == boot
                and not resident.pending(root) and not resident.existing(), "probe_changed")
        return result


def current(root, host, boot):
    """Only consume an observation for this exact image, probe and Windows boot."""
    folder = offline_checks.store_root(root / "evidence")
    latest = max(folder.glob("runtime-compat-*.json"), key=lambda p: p.stat().st_mtime_ns, default=None)
    if latest is None:
        return None
    gpu_kit.regular(latest)
    require(latest.stat().st_size <= 4096, "bad_receipt")
    rec = gpu_kit.parse(latest.read_bytes())
    require(type(rec) is dict and set(rec) == {"image", "script_sha256", "observed", "boot_utc", "result"},
            "bad_receipt")
    if rec["boot_utc"] != boot or rec["image"] != gpu_kit.DIGEST or rec["script_sha256"] != kit.hash_file(PROBE):
        return None
    require(datetime.fromisoformat(boot) <= datetime.fromisoformat(rec["observed"]) <= datetime.now(timezone.utc),
            "stale_receipt")
    return validate(rec["result"], host)


def device_check():
    from . import resident

    host, boot = compose.device_preflight()
    resident.check_machine(host)
    root = resident.store()
    folder = offline_checks.store_root(root / "evidence")
    kit.require_local()
    require(not resident.pending(root) and not resident.existing(), "resident")
    digest = kit.hash_file(PROBE)
    result = execute(host)
    require(qualify_cuda.check_stability(driver_media.probe("stability")) == boot and kit.hash_file(PROBE) == digest,
            "probe_changed")
    record = dict(image=gpu_kit.DIGEST, script_sha256=digest, boot_utc=boot,
                  observed=datetime.now(timezone.utc).isoformat(), result=result)
    path = folder / ("runtime-compat-" + uuid4().hex + ".json")
    with path.open("x", encoding="utf8") as out:
        json.dump(record, out, sort_keys=True)
        out.flush()
        os.fsync(out.fileno())
    require(current(root, host, boot) == result, "receipt")
    return result


def run(device=False):
    with runtime_log.measure("runtime_device" if device else "runtime_cpu"):
        return device_check() if device else execute(None)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--device", action="store_true", help="Require K19 prerequisites and an idle GPU")
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--fp8", action="store_true", help="CPU reference or gated R11 native arithmetic only")
    mode.add_argument("--attention", action="store_const", const="flash", help="With --device, test BF16 attention")
    mode.add_argument("--recurrent", action="store_const", dest="attention", const="gdn",
                      help="With --device, test synthetic gated delta recurrence")
    try:
        args = cli.parse_args()
        if args.attention:
            result = attention_check(args.device, args.attention)
        else:
            result = fp8_check(args.device) if args.fp8 else run(args.device)
        print(json.dumps(result, sort_keys=True))
    except (ValueError, RuntimeError, OSError, KeyError, TypeError, IndexError, subprocess.SubprocessError):
        raise SystemExit("Compatibility check held. Inspect local prerequisite, device and dependency results.") from None
