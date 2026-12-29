"""Interpret a redacted K03 snapshot. A static match never grants a live qualification."""
import json
import math
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
RUNTIME = json.loads((HERE / "runtime.json").read_bytes())


def version(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{1,5}(?:\.\d{1,5}){1,3}", value):
        return ()
    return tuple(int(part) for part in value.split("."))


def positive(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def evaluate(snapshot, model="primary"):
    if not isinstance(snapshot, dict) or snapshot.get("schema") != 1:
        raise ValueError("Unknown snapshot version")
    blockers = []
    engine = snapshot.get("engine")
    if snapshot.get("desktop_wsl2") is not True or not version(snapshot.get("wsl")):
        blockers.append("wsl2_missing")
    if (not isinstance(engine, dict) or engine.get("os") != "linux"
            or engine.get("arch") not in ("x86_64", "amd64")
            or "WSL2" not in str(engine.get("kernel")) or not positive(engine.get("memory_bytes"))):
        blockers.append("engine_unverified")
    gpus = snapshot.get("gpu")
    envelope = None
    if not isinstance(gpus, list) or len(gpus) != 1 or not isinstance(gpus[0], dict):
        blockers.append("need_single_visible_gpu")
    else:
        gpu = gpus[0]
        if version(gpu.get("driver")) < (RUNTIME["min_driver_branch"],):
            blockers.append("driver_below_floor_or_unknown")
        if version(snapshot.get("driver_cuda"))[:2] < version(RUNTIME["cuda"])[:2]:
            blockers.append("cuda_api_below_image_or_unknown")
        if version(gpu.get("compute")) < version(RUNTIME["models"][model]["min_compute"]):
            blockers.append("compute_capability")
        total, free = gpu.get("total_mib"), gpu.get("free_mib")
        if not (positive(total) and positive(free) and free <= total):
            blockers.append("vram_unknown")
        else:
            envelope = math.ceil(total * RUNTIME["memory_fraction"])
            if free < envelope:
                blockers.append("insufficient_free_vram")
    if not positive(snapshot.get("free_gib")) or snapshot["free_gib"] < 180:
        blockers.append("review_storage_budget")
    if not positive(snapshot.get("available_gib")):
        blockers.append("host_memory_unknown")
    return {"static_blockers": blockers, "planned_gpu_mib": envelope,
            "passthrough": "untested", "model_fit": "untested", "qualified": False}


if __name__ == "__main__":
    try:
        report = evaluate(json.load(sys.stdin))
        print(json.dumps(report))
        sys.exit(1 if report["static_blockers"] else 0)
    except (ValueError, TypeError, OverflowError):
        sys.exit("Invalid host inventory")
