"""K27 read-only Windows CPU placement estimate. No server launch or acceptance."""
import argparse
from datetime import UTC, datetime
import json
import math
import os
from pathlib import Path
import sys

from . import gpu_kit, offline_checks, offline_manifest, readiness
from .gpu_kit import require

MIB = 1024**2
ROUNDING_MIB = math.ceil(0.01 * 1024)
MAX_AGE = 600  # One coordination interval, for comparing observations from the same run.
PEAKS = {"host_min_available_mib", "guest_peak_used_mib", "bi_peak_mib",
         "host_margin_mib", "guest_margin_mib", "cpu_min_available_millicores",
         "bi_peak_millicores", "bi_storage_mib", "transfer_mib"}
IDENTITY = {"measured_utc", "resident_4b", "model_revision", "runtime", "superset",
            "guest_memory_bytes", "guest_cpus", "pending_other_storage_mib"}


def fresh(stamp, now):
    require(isinstance(stamp, str), "invalid_timestamp")
    try:
        observed = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError:
        raise ValueError("invalid_timestamp") from None
    require(0 <= (now - observed).total_seconds() <= MAX_AGE, "stale_or_future_evidence")


def conservative_mib(value):
    # Get-KestrelHost rounds GiB to two decimals. Subtract a half-unit before flooring.
    require(type(value) in (int, float) and 0 <= value < 2**32, "invalid_capacity")
    return max(0, math.floor((value - 0.005) * 1024))


def estimate(snapshot, sample=None, *, now=None):
    now = now or datetime.now(UTC)
    require(isinstance(snapshot, dict) and type(snapshot.get("schema")) is int
            and snapshot["schema"] == 1, "invalid_snapshot")
    fresh(snapshot.get("observed_utc"), now)
    guest = snapshot.get("engine")
    require(snapshot.get("desktop_wsl2") is True and isinstance(guest, dict)
            and guest.get("os") == "linux" and guest.get("arch") in ("amd64", "x86_64")
            and "WSL2" in str(guest.get("kernel", "")), "local_wsl2_required")
    require(all(type(n) is int and n > 0 for n in
                (guest.get("memory_bytes"), guest.get("cpus"), snapshot.get("threads"))), "invalid_guest")
    cpus = min(guest["cpus"], snapshot["threads"])
    host = conservative_mib(snapshot.get("ram_gib"))
    available = conservative_mib(snapshot.get("available_gib"))
    free = conservative_mib(snapshot.get("free_gib"))
    limit = guest["memory_bytes"] // MIB
    require(host > 0 and 0 < limit <= host + ROUNDING_MIB and available <= host, "inconsistent_memory")
    spec = offline_manifest.bi_spec()
    require(spec["format"] == 2, "connector_required")
    image = spec["images"][0]
    result = dict(observed_utc=snapshot["observed_utc"], host_available_mib=available,
                  guest_limit_mib=limit, cpu_limit=cpus, free_storage_mib=free,
                  unique_layers_and_wheel_bytes=image["compressed_bytes"] + spec["connector"]["bytes"],
                  placement="hold", qualified=False)
    reasons = []
    if sample is None:
        reasons.append("missing_residency_and_bi_peaks")
        required_storage = (30 + 40) * 1024
    else:
        require(isinstance(sample, dict) and sample.keys() == PEAKS | IDENTITY, "invalid_sample")
        fresh(sample["measured_utc"], now)
        require(sample["resident_4b"] is True
                and sample["model_revision"] == readiness.RUNTIME["models"]["primary"]["revision"]
                and sample["runtime"] == readiness.RUNTIME["image"]
                and sample["superset"] == image["origin"], "measurement_profile_mismatch")
        require(all(type(sample[k]) is int and sample[k] > 0 for k in PEAKS | {"guest_memory_bytes", "guest_cpus"})
                and type(sample["pending_other_storage_mib"]) is int
                and sample["pending_other_storage_mib"] >= 0, "invalid_measurement")
        require(sample["guest_memory_bytes"] == guest["memory_bytes"]
                and sample["guest_cpus"] == guest["cpus"], "guest_changed")
        require(sample["guest_peak_used_mib"] <= limit and sample["host_min_available_mib"] <= host + ROUNDING_MIB
                and sample["cpu_min_available_millicores"] <= cpus * 1000, "inconsistent_peaks")
        # The host and guest share physical memory. Never add their free capacities.
        host_left = min(available, sample["host_min_available_mib"]) - sample["host_margin_mib"]
        guest_left = limit - sample["guest_peak_used_mib"] - sample["guest_margin_mib"]
        result["host_slack_mib"] = host_left - sample["bi_peak_mib"]
        result["guest_slack_mib"] = guest_left - sample["bi_peak_mib"]
        result["cpu_slack_millicores"] = sample["cpu_min_available_millicores"] - sample["bi_peak_millicores"]
        required_storage = (max(30 * 1024, sample["bi_storage_mib"])
                            + max(40 * 1024, sample["transfer_mib"])
                            + sample["pending_other_storage_mib"])
        for field in ("host_slack_mib", "guest_slack_mib", "cpu_slack_millicores"):
            if result[field] < 0:
                reasons.append("insufficient_" + field)
    result["storage_floor_mib"] = required_storage
    if free < required_storage:
        reasons.append("insufficient_storage")
    result["reasons"] = reasons
    if not reasons:
        result["placement"] = "candidate_for_joint_test"
    return result


def read_bounded(stream):
    raw = stream.read(64 * 1024 + 1)
    require(len(raw) <= 64 * 1024, "oversize_input")
    return gpu_kit.parse(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measured", action="store_true", help="Read the external bi/placement.json as well")
    args = parser.parse_args()
    try:
        snapshot = read_bounded(sys.stdin.buffer)
        sample = None
        if args.measured:
            root = offline_checks.store_root(Path(os.environ["LOCALAPPDATA"]) / "Kestrel/development")
            path = root / "bi/placement.json"
            gpu_kit.regular(path)
            with path.open("rb") as source:
                sample = read_bounded(source)
        result = estimate(snapshot, sample)
    except (KeyError, ValueError, OSError, RecursionError, OverflowError, TypeError) as error:
        code = str(error) if type(error) is ValueError and str(error).isidentifier() else "invalid_evidence"
        print(json.dumps({"placement": "hold", "qualified": False, "reasons": [code]}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return int(bool(result["reasons"]))


if __name__ == "__main__":
    sys.exit(main())
