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

from . import checks_image as engine, driver_media, gpu_kit, pilot_gates, readiness, runtime_log
from .gpu_kit import require
from .offline_checks import store_root
from .runtime_worker import VERSIONS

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
            and data["shape"] == [512, 512] and all(type(n) is int for n in data["shape"]), "bf16_or_wsl")
    require(data["name"] == gpu["model"] == driver_media.SPEC["product"]
            and data["driver"] == gpu["driver"] == driver_media.SPEC["release"]["version"]
            and data["compute"] == gpu["compute"] == "8.9", "device_mismatch")
    require(data["vllm"] == readiness.RUNTIME["vllm"] == VERSIONS["vllm"]
            and data["torch"] == VERSIONS["torch"] and data["torch_cuda"] == "13.0", "runtime_drift")
    require(type(data["cuda_api"]) is int and type(data["cuda_runtime"]) is int
            and 13000 == data["cuda_runtime"] <= data["cuda_api"] < 14000, "cuda_version")
    require(type(data["total_mib"]) is int and type(data["free_before_mib"]) is int
            and abs(gpu["total_mib"] - data["total_mib"]) <= 1024
            and 2048 < data["free_before_mib"] <= data["total_mib"], "device_memory")
    require(type(data["operation_ns"]) is int and 0 < data["operation_ns"] < 120 * 10**9
            and type(data["peak_tensor_bytes"]) is int and 0 < data["peak_tensor_bytes"] <= 512 * 2**20,
            "probe_counters")
    keys = ("name", "shape", "driver", "compute", "vllm", "torch", "torch_cuda", "cuda_api", "cuda_runtime",
            "total_mib", "free_before_mib", "operation_ns", "peak_tensor_bytes", "bf16_equal", "wsl_device")
    return {key: data[key] for key in keys}


def check_stability(state):
    require(state["adapter_healthy"] is True and state["display_healthy"] is True, "display_health")
    require(state["hardware_errors"] == 0 and state["display_faults"] == 0, "recent_device_events")
    require(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", state["boot_utc"]), "boot_marker")
    return state["boot_utc"]


def recorded(row, phase, host):
    require(set(row) == {"phase", "image", "script_sha256", "device", "boot_utc", "observed"}
            and row["phase"] == phase and row["image"] == gpu_kit.IMAGE
            and row["script_sha256"] == engine.hash_file(SMOKE), "unmatched_device_run")
    device = row["device"]
    require(validate_device(device, host) == device, "device_fields")
    boot, seen = (datetime.fromisoformat(row[k]) for k in ("boot_utc", "observed"))
    require(boot.tzinfo == seen.tzinfo == timezone.utc and boot <= seen <= datetime.now(timezone.utc),
            "invalid_observation_time")
    return boot, seen


def check_pair(prior, boot, host):
    earlier, seen = recorded(prior, "before", host)
    current = datetime.fromisoformat(boot)
    require(current.tzinfo == timezone.utc and earlier < current and seen < current, "manual_restart_required")
    return current, seen


def matching_repeat(prior, repeat, host):
    """An API may satisfy the version floor separately but differ across a restart."""
    check_pair(prior, repeat["boot_utc"], host)
    later, _ = recorded(repeat, "after", host)
    fixed = ("name", "driver", "compute", "vllm", "torch", "torch_cuda", "cuda_api", "cuda_runtime")
    require(all(prior["device"][k] == repeat["device"][k] for k in fixed), "changed_runtime")
    return later


def read_record(path):
    gpu_kit.regular(path)
    require(0 < path.stat().st_size <= 16384, "device_evidence_size")
    return gpu_kit.parse(path.read_bytes())


def open_pairs(store):
    """Discover incomplete records without displaying private IDs or inferring success."""
    evidence = store_root(store_root(store) / "evidence")
    found = set()
    for path in evidence.glob("cuda-*-before.json"):
        match = re.fullmatch(r"cuda-([a-f0-9]{32})-before\.json", path.name)
        require(match is not None, "unexpected_device_record")
        if not path.with_name("cuda-" + match[1] + "-after.json").exists():
            gpu_kit.regular(path)
            found.add(match[1])
    return sorted(found)


def resume(store):
    pairs = open_pairs(store)
    require(len(pairs) == 1, "need_one_open_pair")
    return qualify(store, pairs[0])


def boot_events(store, pairs, current, seen):
    """Read only the current boot and reject changes while collecting its evidence."""
    from . import windows_probe

    facts = windows_probe.restart_history(current, seen)
    require(windows_probe.boot(windows_probe.query("os")) == current and open_pairs(store) == pairs,
            "review_changed")
    return facts


def orderly_restart(facts):
    return (facts["orderly_sequence"] and facts["requested_after_observation"]
            and facts["unexpected_events"] == 0)


def restart_status(store):
    """Read the existing boot comparison without launching a container or changing either record."""
    pairs = open_pairs(store)
    require(len(pairs) == 1, "need_one_open_pair")
    first = read_record(store / "evidence" / ("cuda-" + pairs[0] + "-before.json"))
    boot = check_stability(driver_media.probe("stability"))
    host = driver_media.probe("host")
    previous, observed = recorded(first, "before", host)
    current = datetime.fromisoformat(boot)
    require(previous <= current <= datetime.now(timezone.utc), "invalid_boot_time")
    action = "manual_restart_required"
    if current > observed:
        check_pair(first, boot, host)
        facts = boot_events(store, pairs, current, observed)
        if orderly_restart(facts):
            action = "resume_existing_pair"
        elif not facts["unexpected_events"]:
            action = "review_restart_evidence"
    return {"open_pairs": 1, "same_boot": current == previous, "later_than_observation": current > observed,
            "next": action}


def completed_records(evidence):
    runs = sorted(evidence.glob("cuda-*-after.json"), key=lambda item: item.stat().st_mtime_ns)
    require(bool(runs), "missing_device_evidence")
    after = runs[-1]
    require(re.fullmatch(r"cuda-[a-f0-9]{32}-after\.json", after.name), "device_evidence")
    before = after.with_name(after.name.replace("-after.", "-before."))
    return read_record(before), read_record(after)


def restart_review(store):
    """Corroborate a clean reboot with Windows events. No launch, new pair or status change."""
    pairs = open_pairs(store)
    require(len(pairs) <= 1, "ambiguous_records")
    evidence = store_root(store / "evidence")
    if pairs:
        prior = read_record(evidence / ("cuda-" + pairs[0] + "-before.json"))
        repeat = None
    else:
        prior, repeat = completed_records(evidence)
    boot = check_stability(driver_media.probe("stability"))
    current = datetime.fromisoformat(boot)
    host = driver_media.probe("host")
    previous, seen = recorded(prior, "before", host)
    require(previous <= current <= datetime.now(timezone.utc), "invalid_boot_time")
    matched = repeat is not None and matching_repeat(prior, repeat, host) == current
    facts = boot_events(store, pairs, current, seen)
    return dict(facts, later_than_observation=current > seen, after_present=repeat is not None,
                matched_current_boot=matched, clean_repeat=matched and current > seen
                and orderly_restart(facts))


def run_device():
    """Run only our read-only test. On timeout stop the exact container created for this invocation."""
    gpu_kit.inspect_local()
    name = "kestrel-cuda-" + uuid4().hex
    cmd = ["docker", "run", "--rm", "--name=" + name, "--label=org.kestrel.smoke=" + name,
           *LIMITS, engine.mount(SMOKE, "/probe.py"), "--entrypoint=python3", gpu_kit.DIGEST,
           "-I", "-B", "/probe.py"]
    try:
        result = subprocess.run(cmd, timeout=180, check=True, capture_output=True)
    except subprocess.CalledProcessError as exc:
        raise ValueError(runtime_log.device_error(exc.stderr)) from None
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
    boot = check_stability(driver_media.probe("stability"))
    if phase == "after":
        reference = evidence / f"cuda-{pair}-before.json"
        prior = read_record(reference)
        current, seen = check_pair(prior, boot, driver_media.probe("host"))
        require(orderly_restart(boot_events(store, [pair], current, seen)), "clean_restart_required")
    else:
        require(not open_pairs(store), "initial_run_already_recorded")
    driver_media.check("after", store)
    host = driver_media.probe("host")
    require(not readiness.evaluate(host)["static_blockers"]
            and host["gpu"][0]["utilization_pct"] == 0, "gpu_unavailable")
    device = validate_device(run_device(), host)
    require(check_stability(driver_media.probe("stability")) == boot, "unexpected_boot_change")
    payload = {"phase": phase, "image": gpu_kit.IMAGE, "script_sha256": engine.hash_file(SMOKE),
               "device": device, "boot_utc": boot, "observed": datetime.now(timezone.utc).isoformat()}
    recorded(payload, phase, host)
    with record.open("x", encoding="utf8") as f:
        json.dump(payload, f, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    if phase == "after":
        # Retain the actual observation even if comparison fails. Never repeat on a mismatch.
        require(read_record(reference) == prior and read_record(record) == payload, "device_record_changed")
        matching_repeat(prior, payload, host)
    return {"phase": phase, "pair": pair, "device": device, "restart_observed": phase == "after"}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    actions = cli.add_mutually_exclusive_group()
    actions.add_argument("--after", metavar="PAIR", help="Reference a private pre-restart run after a manual restart")
    actions.add_argument("--resume", action="store_true", help="Repeat the single pending test after manual restart")
    actions.add_argument("--pending", action="store_true", help="Only count unfinished pairs. No container launch.")
    actions.add_argument("--restart-status", action="store_true", help="Check the open record and restart events")
    actions.add_argument("--restart-review", action="store_true", help="Read boot events and compare existing records only")
    opts = cli.parse_args()
    try:
        folder = Path(os.environ["LOCALAPPDATA"]) / "Kestrel/development"
        if opts.pending:
            report = {"open_pairs": len(open_pairs(folder))}
        elif opts.restart_status:
            report = restart_status(folder)
        elif opts.restart_review:
            report = restart_review(folder)
        else:
            with runtime_log.measure("cuda_after" if opts.resume or opts.after else "cuda_before"):
                report = resume(folder) if opts.resume else qualify(folder, opts.after)
                del report["pair"]
        print(json.dumps(report, sort_keys=True))
    except (OSError, ValueError, IndexError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        reason = str(exc) if type(exc) in (ValueError, pilot_gates.peer.Invalid) else type(exc).__name__
        if not re.fullmatch("[A-Za-z0-9_/ ]{1,150}", reason):
            reason = "device_or_input_error"
        sys.exit("K19 stopped: " + reason)
