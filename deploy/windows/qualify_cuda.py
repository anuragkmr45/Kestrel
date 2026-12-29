"""K19 only. Compare a bounded BF16 operation on both sides of an owner-managed restart."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from uuid import uuid4

from . import checks_image as engine, driver_media, gpu_kit, pilot_gates, readiness
from .gpu_kit import require
from .offline_checks import store_root

SMOKE = Path(__file__).resolve().with_name("cuda_smoke.py")
PAIR = re.compile("[a-f0-9]{32}")
LIMITS = ("--pull=never", "--network=none", "--read-only", "--gpus=device=0",
          "--user=65534:65534", "--cap-drop=ALL", "--security-opt=no-new-privileges",
          "--memory=4g", "--memory-swap=4g", "--cpus=2", "--pids-limit=96",
          "--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=256m", "--workdir=/tmp",
          "--env=HOME=/tmp", "--env=HF_HUB_OFFLINE=1", "--env=VLLM_NO_USAGE_STATS=1",
          "--env=CUDA_CACHE_DISABLE=1", "--env=NVIDIA_DRIVER_CAPABILITIES=compute,utility")


def validate_device(data, host):
    """Only return the expected small counters and version strings."""
    gpu = host["gpu"][0]
    require(data["wsl_device"] is True and data["bf16_equal"] is True
            and data["shape"] == [512, 512], "bf16_or_wsl")
    require(data["name"] == gpu["model"] == driver_media.SPEC["product"]
            and data["driver"] == gpu["driver"] == driver_media.SPEC["release"]["version"]
            and data["compute"] == gpu["compute"] == "8.9", "device_mismatch")
    require(data["vllm"] == readiness.RUNTIME["vllm"]
            and re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:[+.a-z0-9-]+)?", data["torch"])
            and readiness.version(data["torch_cuda"])[:2] == (13, 0), "runtime_drift")
    require(type(data["cuda_api"]) is int and type(data["cuda_runtime"]) is int
            and 13000 == data["cuda_runtime"] <= data["cuda_api"] < 14000, "cuda_version")
    require(type(data["total_mib"]) is int and type(data["free_before_mib"]) is int
            and abs(gpu["total_mib"] - data["total_mib"]) <= 1024
            and 2048 < data["free_before_mib"] <= data["total_mib"], "device_memory")
    require(type(data["operation_ns"]) is int and 0 < data["operation_ns"] < 120 * 10**9
            and type(data["peak_tensor_bytes"]) is int and 0 < data["peak_tensor_bytes"] <= 512 * 2**20,
            "probe_counters")
    keys = ("driver", "compute", "vllm", "torch", "torch_cuda", "cuda_api", "cuda_runtime",
            "total_mib", "free_before_mib", "operation_ns", "peak_tensor_bytes", "bf16_equal", "wsl_device")
    return {key: data[key] for key in keys}


def check_stability(state):
    require(state["adapter_healthy"] is True and state["display_healthy"] is True, "display_health")
    require(state["hardware_errors"] == 0 and state["display_faults"] == 0, "recent_device_events")
    require(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", state["boot_utc"]), "boot_marker")
    return state["boot_utc"]


def check_pair(prior, boot):
    require(prior["phase"] == "before" and prior["image"] == gpu_kit.IMAGE
            and prior["script_sha256"] == engine.hash_file(SMOKE)
            and prior["device"]["driver"] == driver_media.SPEC["release"]["version"]
            and prior["device"]["bf16_equal"] is True and prior["device"]["wsl_device"] is True,
            "unmatched_initial_run")
    require(datetime.fromisoformat(prior["boot_utc"]) < datetime.fromisoformat(boot), "manual_restart_required")


def run_device():
    """Run only our read-only test. On timeout stop the exact container created for this invocation."""
    gpu_kit.inspect_local()
    name = "kestrel-cuda-" + uuid4().hex
    cmd = ["docker", "run", "--rm", "--name=" + name, "--label=org.kestrel.smoke=" + name,
           *LIMITS, engine.mount(SMOKE, "/probe.py"), "--entrypoint=python3", gpu_kit.DIGEST,
           "-I", "-B", "/probe.py"]
    try:
        result = subprocess.run(cmd, timeout=180, check=True, capture_output=True)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        inspect = json.loads(engine.docker("container", "inspect", name, capture=True, timeout=10))[0]
        require(inspect["Config"]["Labels"].get("org.kestrel.smoke") == name
                and inspect["Config"]["Image"].split("@")[-1] == gpu_kit.DIGEST
                and re.fullmatch("[0-9a-f]{64}", inspect["Id"]), "container_identity")
        engine.docker("stop", "--time=10", inspect["Id"], capture=True, timeout=20)
        raise
    require(len(result.stdout) <= 4096, "bad_probe_response")
    return gpu_kit.parse(result.stdout)


def qualify(store, pair=None):
    pilot_gates.check("K19")
    store = store_root(store)
    evidence = store_root(store / "evidence")
    phase = "after" if pair else "before"
    pair = pair or uuid4().hex
    require(PAIR.fullmatch(pair), "bad_pair")
    record = evidence / f"cuda-{pair}-{phase}.json"
    require(not record.exists(), "prior_result_exists")
    boot = check_stability(driver_media.probe("Get-KestrelStability.ps1"))
    if phase == "after":
        reference = evidence / f"cuda-{pair}-before.json"
        gpu_kit.regular(reference)
        require(reference.stat().st_size <= 16384, "oversized_private_record")
        check_pair(gpu_kit.parse(reference.read_bytes()), boot)
    driver_media.check("after", store)
    host = driver_media.probe("Get-KestrelHost.ps1")
    require(not readiness.evaluate(host)["static_blockers"]
            and host["gpu"][0]["utilization_pct"] == 0, "gpu_unavailable")
    device = validate_device(run_device(), host)
    require(check_stability(driver_media.probe("Get-KestrelStability.ps1")) == boot, "unexpected_boot_change")
    payload = {"phase": phase, "image": gpu_kit.IMAGE, "script_sha256": engine.hash_file(SMOKE),
               "device": device, "boot_utc": boot, "observed": datetime.now(timezone.utc).isoformat()}
    with record.open("x", encoding="utf8") as f:
        json.dump(payload, f, sort_keys=True)
    return {"phase": phase, "pair": pair, "device": device, "restart_observed": phase == "after"}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--after", metavar="PAIR", help="Reference a private pre-restart run after a manual restart")
    opts = cli.parse_args()
    try:
        folder = Path(os.environ["LOCALAPPDATA"]) / "Kestrel/development"
        print(json.dumps(qualify(folder, opts.after), sort_keys=True))
    except (OSError, ValueError, IndexError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        reason = str(exc) if type(exc) in (ValueError, pilot_gates.peer.Invalid) else type(exc).__name__
        if not re.fullmatch("[A-Za-z0-9_/ ]{1,150}", reason):
            reason = "device_or_input_error"
        sys.exit("K19 stopped: " + reason)
