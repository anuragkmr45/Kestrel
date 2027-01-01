"""Local bounded operational counters. Never store request IDs, free text, Docker output or secrets."""
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import NamedTemporaryFile
from time import monotonic_ns

from . import gpu_kit
from .offline_checks import require, store_root

ACTIONS = {"cuda_before", "cuda_after", "runtime_cpu", "runtime_device", "fp8_cpu", "fp8_device",
           "compose_validate", "compose_tests", "compose_transport", "bf16_attention", "bf16_recurrent",
           "compose_device", "compose_benchmark", "r08_loopback", "r08_pair", "model_smoke", "model_restart",
           "model_pair", "model_history", "model_probe", "model_delay", "model_guard", "model_compare", "compose_outage"}
DEVICE_ERRORS = {"nvml_prestart_fault", "oci_prestart_fault", "gpu_unavailable", "driver_requirement",
                 "device_memory", "docker_failed"}
RESOURCE_ERRORS = {"sample_gap", "sample_timeout", "sample_failed", "invalid_resource",
                   "invalid_sample_delta", "host_memory_pressure", "device_memory_pressure",
                   "windows_counters_unavailable", "single_gpu_required", "unsupported_processor_group"}
OUTCOMES = DEVICE_ERRORS | RESOURCE_ERRORS | {"passed", "prerequisites", "restart_required", "pressure", "timeout",
                            "interrupted", "unavailable", "failed"}
LOG = "windows-operations-v1.jsonl"
KEEP = 256
LINE = 192


def device_error(stderr):
    text = stderr[:65536].lower() if type(stderr) is bytes else b""
    if b"prestart hook" in text:
        if b"sigsegv" in text and b"hasnvml" in text and b"nvidia-container-runtime-hook" in text:
            return "nvml_prestart_fault"
        return "oci_prestart_fault"
    for markers, label in (((b"unsatisfied condition: cuda", b"cuda driver version is insufficient"),
                            "driver_requirement"),
                           ((b"could not select device driver", b"no cuda gpus are available",
                             b"unresolvable cdi devices"), "gpu_unavailable"),
                           ((b"cuda out of memory", b"cuda error: out of memory"), "device_memory")):
        if any(key in text for key in markers):
            return label
    return "docker_failed"


def outcome(exc):
    if isinstance(exc, KeyboardInterrupt):
        return "interrupted"
    if isinstance(exc, (TimeoutError, subprocess.TimeoutExpired)):
        return "timeout"
    if isinstance(exc, subprocess.CalledProcessError):
        return "docker_failed" if exc.cmd and exc.cmd[0] == "docker" else "failed"
    if isinstance(exc, (ValueError, RuntimeError)):
        code = str(exc)
        if code in DEVICE_ERRORS or code in RESOURCE_ERRORS:
            return code
        if code.startswith("waiting_for ") or code == "review_required":
            return "prerequisites"
        if code == "manual_restart_required":
            return "restart_required"
        if code in {"capacity", "initial_pressure", "device_headroom", "launch_pressure", "resource_or_engine"}:
            return "pressure"
        if code in {"unavailable", "compose_startup_failed", "device_busy"}:
            return "unavailable"
    return "failed"


def encode(entry):
    require(set(entry) == {"utc", "action", "outcome", "elapsed_ms"} and entry["action"] in ACTIONS
            and entry["outcome"] in OUTCOMES and type(entry["elapsed_ms"]) is int
            and 0 <= entry["elapsed_ms"] <= 86400000
            and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", entry["utc"]),
            "invalid_operation_record")
    datetime.strptime(entry["utc"], "%Y-%m-%dT%H:%M:%SZ")
    data = json.dumps(entry, sort_keys=True, separators=(",", ":")).encode("ascii") + b"\n"
    require(len(data) <= LINE, "oversize_record")
    return data


def read(folder):
    path = store_root(folder) / LOG
    if not os.path.lexists(path):
        return []
    gpu_kit.regular(path)
    require(0 < path.stat().st_size <= KEEP * LINE, "unexpected_operations_file")
    raw = path.read_bytes().splitlines(keepends=True)
    require(0 < len(raw) <= KEEP, "operations_limit")
    rows = [gpu_kit.parse(line) for line in raw]
    require([encode(item) for item in rows] == raw, "unexpected_operations_format")
    return rows


@contextmanager
def exclusive(folder):
    # A byte lock releases on process death. Never remove a concurrent writer's lock file.
    path = store_root(folder) / (LOG + ".lock")
    if os.path.lexists(path):
        gpu_kit.regular(path)
        require(path.stat().st_size == 0, "unexpected_lock")
    with path.open("ab") as handle:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def record(folder, action, result, ms):
    entry = dict(utc=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                 action=action, outcome=result, elapsed_ms=ms)
    new = encode(entry)
    with exclusive(folder):
        prior = read(folder)
        temp = NamedTemporaryFile(dir=folder, prefix="operation-", delete=False)
        target = Path(temp.name)
        try:
            with temp:
                temp.writelines(encode(row) for row in prior[-(KEEP - 1):])
                temp.write(new)
                temp.flush()
                os.fsync(temp.fileno())
            os.replace(target, folder / LOG)
        finally:
            target.unlink(missing_ok=True)


def evidence():
    return store_root(Path(os.environ["LOCALAPPDATA"]) / "Kestrel/development/evidence")


@contextmanager
def measure(action):
    """Best-effort reporting. An event can neither prove acceptance nor change a failed operation."""
    require(action in ACTIONS, "unknown_action")
    start, result = monotonic_ns(), "passed"
    try:
        yield
    except BaseException as error:
        result = outcome(error)
        raise
    finally:
        try:
            record(evidence(), action, result, (monotonic_ns() - start) // 10**6)
        except Exception:
            print("Private operations log unavailable. Check the evidence directory.", file=sys.stderr)


def summary(folder):
    rows = read(folder)
    return dict(retained=len(rows), limit=KEEP, actions=dict(Counter(item["action"] for item in rows)),
                outcomes=dict(Counter(item["outcome"] for item in rows)))


if __name__ == "__main__":
    try:
        print(json.dumps(summary(evidence()), sort_keys=True))
    except Exception:
        raise SystemExit("Private operations log unavailable.") from None
