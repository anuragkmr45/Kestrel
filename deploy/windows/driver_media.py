"""Verify official NVIDIA media, rollback, exact display adapter and live Windows state."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from . import checks_image, gpu_kit, pilot_gates, readiness
from .gpu_kit import require, regular
from .offline_checks import store_root

HERE = Path(__file__).resolve().parent
SPEC = json.loads((HERE / "driver-packages.json").read_bytes())
SIGNATURES = {"candidate", "rollback", "setup", "catalog", "rollback_catalog", "exported_catalog"}


def verify_tree(directory, limit, pin):
    """Hash every file, including setup dependencies. Refuse links and extra files."""
    require(directory.is_dir() and directory.resolve() == directory.absolute(), "unsafe_driver_directory")
    records = {}
    for file in directory.rglob("*"):
        require(not file.is_symlink() and file.resolve() == file.absolute(), "driver_link")
        if file.is_dir():
            continue
        regular(file)
        require(len(records) < limit and file.stat().st_size < 2**32, "unexpected_driver_file")
        records[file.relative_to(directory).as_posix()] = {
            "bytes": file.stat().st_size, "sha256": checks_image.hash_file(file)}
    encoded = json.dumps(records, sort_keys=True, separators=(",", ":")).encode()
    require(len(records) == limit and hashlib.sha256(encoded).hexdigest() == pin, "driver_tree_mismatch")
    return records


def verify_packages(drivers):
    release, rollback = SPEC["release"], SPEC["rollback"]
    require(release["version"] == readiness.RUNTIME["candidate_driver"], "driver_pin_drift")
    require(drivers.resolve() == drivers.absolute(), "redirected_driver_store")
    for row in (release, rollback):
        v = row["version"]
        name = f"{v}-quadro-rtx-desktop-notebook-win10-win11-64bit-international-dch-whql.exe"
        require(row["source"] == f"https://us.download.nvidia.com/Windows/Quadro_Certified/{v}/{name}",
                "unexpected_driver_source")
        file = drivers / name
        regular(file)
        require(file.stat().st_size == row["bytes"] and checks_image.hash_file(file) == row["sha256"],
                "installer_mismatch")
    tree = verify_tree(drivers / ("setup-" + release["version"]), 398, release["extracted_sha256"])
    require(tree["setup.exe"]["sha256"] == release["setup_sha256"]
            and tree["EULA.txt"]["sha256"] == release["eula_sha256"], "setup_mismatch")
    verify_tree(drivers / ("review-" + rollback["version"]), 5, rollback["review_sha256"])
    verify_tree(drivers / ("previous-" + rollback["version"]), 299, rollback["export_sha256"])


def inspect_state(state, host, after=False):
    signatures = state["signatures"]
    require(signatures.keys() == SIGNATURES and all(ok is True for ok in signatures.values()),
            "publisher_or_timestamp")
    require(state["amd64"] is True and "Windows 11" in host["os"] and state["build"] == host["build"]
            and int(state["build"]) >= 22631, "unsupported_host")
    require(state["device_healthy"] is True and state["display_signed"] is True
            and state["matches_all_inf"] is True, "display_health_or_identity")
    require(len(host["gpu"]) == 1, "gpu_count")
    gpu = host["gpu"][0]
    expected = SPEC["release" if after else "rollback"]
    require(gpu["model"] == SPEC["product"] and gpu["compute"] == "8.9"
            and gpu["driver"] == expected["version"] and state["display_version"] == expected["windows_version"],
            "unexpected_display_driver")
    require(state["installer_active"] is False and state["reboot_pending"] is False, "maintenance_conflict")
    require(state["idle"] is True and gpu["utilization_pct"] == 0, "gpu_in_use")
    blockers = readiness.evaluate(host)["static_blockers"]
    allowed = set() if after else {"driver_below_floor_or_unknown", "cuda_api_below_image_or_unknown"}
    require(not set(blockers) - allowed and host["available_gib"] >= 4, "host_capacity")
    return {"driver": gpu["driver"], "driver_cuda": host["driver_cuda"], "free_mib": gpu["free_mib"],
            "idle": True, "signatures": len(signatures), "qualification": "pending"}


def probe(kind):
    """Read only fixed, local inventory fields. No PowerShell file execution."""
    from . import windows_probe
    checks = {"host": windows_probe.host, "driver": windows_probe.state, "stability": windows_probe.stability}
    require(kind in checks, "unknown_probe")
    try:
        return checks[kind]()
    except Exception:
        raise ValueError("windows_" + kind + "_query_failed") from None


def check(action, store):
    require(action in ("before", "install-check", "after"), "bad_action")
    store = store_root(store)
    if action == "install-check":
        pilot_gates.check("K19")
        gpu_kit.inspect_local()
    verify_packages(store / "drivers")
    host = probe("host")
    state = probe("driver")
    summary = inspect_state(state, host, action == "after")
    destination = store / "evidence"
    require(destination.is_dir() and destination.resolve() == destination, "external_evidence")
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    with (destination / f"driver-{action}-{now}.json").open("x", encoding="utf8") as report:
        json.dump({"host": host, "state": state}, report, sort_keys=True)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("before", "install-check", "after"))
    args = parser.parse_args()
    try:
        root = Path(os.environ["LOCALAPPDATA"]) / "Kestrel/development"
        print(json.dumps(check(args.action, root)))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        safe = str(exc) if type(exc) in (ValueError, pilot_gates.peer.Invalid) else type(exc).__name__
        sys.exit("Driver preflight stopped: " + safe)
