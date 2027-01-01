"""Windows-owned Compose jobs. No implicit .env, registry fetches, database, socket or ports."""
import argparse
from contextlib import contextmanager
import json
from math import isfinite
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from . import (checks_image as kit, driver_media, fixture, gpu_kit, offline_checks, pilot_gates,
               qualify_cuda, readiness, r08_probe, runtime_log, runtime_worker, stage_model)
from .gpu_kit import require

FILE = kit.HERE / "compose.gpu.yaml"
PROJECT = "kestrel-windows"
PROFILES = dict(tests="test", transport="mock", benchmark="monitoring", outage="monitoring",
                device="device", resident="gpu")
CPU = {"tests", "transport", "benchmark", "outage"}
RESIDENT = "kestrel-qwen-dev"
LABEL = "org.kestrel.resident"
DEVICES = [{"driver": "nvidia", "capabilities": ["gpu"], "device_ids": ["0"]}]
ALLOWED = {"profiles", "image", "entrypoint", "command", "user", "platform", "volumes", "tmpfs", "logging",
           "working_dir", "pull_policy", "read_only", "network_mode", "cap_drop", "security_opt", "restart",
           "stop_grace_period", "cpus", "mem_limit", "memswap_limit", "pids_limit", "environment"}
COMMANDS = {
    "tests": ["-m", "deploy.windows.container_checks"],
    "transport": ["-m", "deploy.windows.container_checks", "transport"],
    "benchmark": ["-m", "deploy.windows.benchmark", "--stub", "--samples", "100"],
    "outage": ["-m", "deploy.windows.outage"],
    "device": ["/work/deploy/windows/cuda_smoke.py"],
    "resident": [],
}
HEALTH = ["CMD", "python3", "-I", "-B", "/work/deploy/windows/worker_health.py"]
GPU_REQUEST = [{"Driver": "nvidia", "Count": 0, "DeviceIDs": ["0"], "Capabilities": [["gpu"]], "Options": None}]


def clean_environment(work, model):
    # A shell can set profiles, build, orphan removal and extra files via COMPOSE_*.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("COMPOSE_", "KESTREL_"))}
    env.update(COMPOSE_DISABLE_ENV_FILE="1", KESTREL_STAGE=str(work), KESTREL_SNAPSHOT=str(model))
    return env


def validate_service(name, service, work, model):
    cpu, resident = name in CPU, name == "resident"
    extras = set() if cpu else {"deploy"}
    if resident:
        extras.update({"healthcheck", "shm_size", "stdin_open", "tty", "container_name"})
    require(set(service) <= ALLOWED | extras and service["profiles"] == [PROFILES[name]], "unexpected_service")
    require(service["image"] == (offline_checks.CHECKS if cpu else gpu_kit.DIGEST)
            and service["platform"] == "linux/amd64" and service["pull_policy"] == "never", "image_identity")
    require(service["network_mode"] == "none" and service["read_only"] is True
            and service["user"] == "65534:65534" and service["cap_drop"] == ["ALL"]
            and service["security_opt"] == ["no-new-privileges:true"]
            and service["logging"] == {"driver": "none"} and service["working_dir"] == "/work"
            and service["restart"] == "no" and service["stop_grace_period"] == "30s", "isolation")
    cpus, mib, pids = (2, 768, 64) if cpu else (6, 12288, 384) if resident else (2, 4096, 96)
    require(service["cpus"] == cpus and service["pids_limit"] == pids
            and int(service["mem_limit"]) == int(service["memswap_limit"]) == mib * 2**20, "resource_limits")
    binds = [(work, "/work")]
    if resident:
        binds.append((model, "/models/selected"))
    require(len(service["volumes"]) == len(binds), "mount_count")
    for row, (source, target) in zip(service["volumes"], binds):
        require(row == {"source": str(source), "target": target, "read_only": True,
                        "type": "bind", "bind": {"create_host_path": False}}, "unsafe_bind")
    entrypoint = ["python", "-B"] if cpu else ["python3", "-I", "-B"]
    if resident:
        entrypoint = ["python3", "-B", "-m", "deploy.windows.runtime_worker"]
    require(service["entrypoint"] == entrypoint and service.get("command", []) == COMMANDS[name], "unexpected_command")
    allowed = {"HOME": "/tmp"}
    if cpu:
        allowed.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
    else:
        require(service["deploy"]["resources"] == {"reservations": {"devices": DEVICES}}
                and not service["deploy"].get("placement") and set(service["deploy"]) <= {"placement", "resources"},
                "gpu_reservation")
        allowed.update(NVIDIA_DRIVER_CAPABILITIES="compute,utility", HF_HUB_OFFLINE="1",
                       HF_HUB_DISABLE_TELEMETRY="1", TRANSFORMERS_OFFLINE="1", VLLM_NO_USAGE_STATS="1",
                       DO_NOT_TRACK="1")
    if resident:
        require(service["container_name"] == RESIDENT and service["stdin_open"] is True
                and not service.get("tty") and int(service["shm_size"]) == 2**30
                and service["healthcheck"] == dict(test=HEALTH, interval="10s", timeout="3s",
                                                   retries=2, start_period="10m0s"), "resident_control")
        allowed.update(runtime_worker.NO_EXPORT, HF_HOME="/run/kestrel-data/hf", XDG_CACHE_HOME="/run/kestrel-data",
                       VLLM_CACHE_ROOT="/run/kestrel-data/vllm", TRITON_CACHE_DIR="/run/kestrel-cache/triton",
                       TORCHINDUCTOR_CACHE_DIR="/run/kestrel-cache/torch", CUDA_CACHE_PATH="/run/kestrel-data/cuda",
                       VLLM_HOST_IP="127.0.0.1", VLLM_WORKER_MULTIPROC_METHOD="spawn", VLLM_LOGGING_LEVEL="ERROR",
                       OMP_NUM_THREADS="2", TOKENIZERS_PARALLELISM="false", KESTREL_HEALTH="1")
        tmpfs = ["/tmp:rw,nosuid,nodev,noexec,size=1g,mode=1777",
                 "/run/kestrel-cache:rw,exec,nosuid,nodev,size=128m,uid=65534,gid=65534,mode=0700",
                 "/run/kestrel-data:rw,nosuid,nodev,noexec,size=384m,uid=65534,gid=65534,mode=0700",
                 "/run/kestrel-health:rw,nosuid,nodev,noexec,size=1m,uid=65534,gid=65534,mode=0700"]
    else:
        if not cpu:
            allowed.update(CUDA_CACHE_DISABLE="1")
        tmpfs = ["/tmp:rw,nosuid,nodev,noexec,size=" + ("192m" if cpu else "256m") + ",mode=1777"]
    require(service["environment"] == allowed and service["tmpfs"] == tmpfs, "guest_environment")


def validate(config, work, model):
    require(config["name"] == PROJECT and set(config) <= {"name", "services", "x-base", "x-cpu", "x-device"}
            and set(config["services"]) == set(PROFILES), "compose_project")
    for name, service in config["services"].items():
        validate_service(name, service, work, model)


def runtime_environment(actual, requested):
    """Permit only image defaults and exact Compose overrides in the created worker."""
    kit.require_local()
    defaults = json.loads(kit.docker("image", "inspect", gpu_kit.DIGEST, "--format",
                                     "{{json .Config.Env}}", capture=True, timeout=15))

    def parse(entries):
        require(type(entries) is list and entries and all(type(value) is str and "=" in value
                and not value.startswith("=") for value in entries), "runtime_environment")
        result = dict(value.split("=", 1) for value in entries)
        require(len(entries) == len(result), "runtime_environment")
        return result

    require(parse(actual) == (parse(defaults) | requested), "runtime_environment")


def validate_running(data, service, project, run):
    """Check the created process against the approved spec before writing any startup frame."""
    host, guest = data["HostConfig"], data["Config"]
    labels = guest["Labels"]
    require(data["Name"] == "/" + service["container_name"] and data["State"]["Running"] is True
            and labels[LABEL] == run and labels["com.docker.compose.project"] == project
            and data["Image"] == guest["Image"] == service["image"] == gpu_kit.DIGEST, "runtime_identity")
    require(guest["User"] == "65534:65534" and guest["WorkingDir"] == "/work" and not guest["Tty"]
            and guest["OpenStdin"] is True and guest["Entrypoint"] == service["entrypoint"]
            and not guest["Cmd"] and guest["Healthcheck"]["Test"] == HEALTH, "runtime_pipe")
    require(host["NetworkMode"] == "none" and not host["PortBindings"] and not host["PublishAllPorts"]
            and host["ReadonlyRootfs"] is True and not host["Privileged"] and not host["CapAdd"]
            and host["CapDrop"] == ["ALL"] and host["SecurityOpt"] == ["no-new-privileges:true"]
            and host["IpcMode"] == "private" and not host["PidMode"] and not host["Devices"]
            and host["LogConfig"]["Type"] == "none" and host["RestartPolicy"]["Name"] == "no"
            and host["AutoRemove"] is True, "runtime_isolation")
    require(host["NanoCpus"] == service["cpus"] * 10**9 and host["PidsLimit"] == service["pids_limit"]
            and host["Memory"] == host["MemorySwap"] == int(service["mem_limit"])
            and host["ShmSize"] == int(service["shm_size"])
            and host["DeviceRequests"] == (GPU_REQUEST if "deploy" in service else None), "runtime_budget")
    require(host["Tmpfs"] == dict(row.split(":", 1) for row in service["tmpfs"])
            and len(data["Mounts"]) == len(service["volumes"])
            and all(m["Type"] == "bind" and m["RW"] is False for m in data["Mounts"])
            and {m["Destination"]: m["Source"] for m in data["Mounts"]}
            == {m["target"]: m["source"] for m in service["volumes"]}, "runtime_mounts")
    runtime_environment(guest["Env"], service["environment"])


def runtime_image(digest):
    kit.require_local()
    if digest == gpu_kit.DIGEST:
        gpu_kit.inspect_local()
        return
    require(digest == offline_checks.CHECKS, "unapproved_image")
    data, = json.loads(kit.docker("image", "inspect", digest, capture=True, timeout=15))
    require(data["Id"] == data["Descriptor"]["digest"] == digest and data["Os"] == "linux"
            and data["Architecture"] == "amd64" and data["Config"]["User"] == "65534:65534", "checks_identity")


def model_gate(model):
    """Only the two named snapshots have a gate. Recheck before launch and after inspection."""
    if model.name == stage_model.PIN["revision"]:
        return "K21"
    from . import challenger_profile
    require(model.name == challenger_profile.REVISION, "selected_snapshot")
    return "K26"


class Project:
    """Validate a private copy of the deployment before composing any command."""
    def __init__(self, work, model=None, *, challenger=False):
        require(work == work.resolve(strict=True) and work.name == "work"
                and not work.is_relative_to(kit.ROOT), "private_work")
        expected = stage_model.PIN["revision"]
        if challenger:
            from . import challenger_profile
            require(model is not None and challenger is True, "candidate_required")
            pilot_gates.check("K26")
            expected = challenger_profile.REVISION
        if model is not None:
            require(model == model.resolve(strict=True) and not model.is_relative_to(kit.ROOT)
                    and model.name == expected and model.is_dir(), "selected_snapshot")
        self.folder = work.parent
        self.model = model
        self.spec = self.folder / FILE.name
        gpu_kit.regular(FILE)
        raw = FILE.read_bytes()
        require(len(raw) < 16384, "compose_size")
        with self.spec.open("xb") as out:
            out.write(raw)
        self.source = raw
        placeholder = self.folder / "no-model"
        require(not placeholder.exists(), "model_alias")
        self.env = clean_environment(work, model or placeholder)
        self.base = ["docker", "compose", "--project-directory", str(self.folder), "--project-name", PROJECT,
                     "-f", str(self.spec)]
        kit.require_local()
        response = subprocess.run([*self.base, "--profile", "*", "config", "--format", "json"],
                                  env=self.env, capture_output=True, check=True, timeout=30)
        require(0 < len(response.stdout) <= 65536, "compose_output")
        config = gpu_kit.parse(response.stdout)
        validate(config, work, model or placeholder)
        self.worker = config["services"]["resident"]

    def command(self, job, name, *, run=None):
        require(job in PROFILES and re.fullmatch("[a-z0-9-]{3,80}", name), "unknown_job")
        require(self.spec.read_bytes() == self.source, "changed_compose")
        common = [*self.base, "--profile", PROFILES[job], "run", "--rm", "--no-deps", "-T",
                  "--pull", "never", "--name", name]
        if job == "resident":
            require(name == RESIDENT and self.model is not None and type(run) is str
                    and re.fullmatch("[a-f0-9]{32}", run), "supervised_only")
            pilot_gates.check(model_gate(self.model))
            return [*common, "-i", "--label", LABEL + "=" + run, job]
        require(self.model is None and run is None and name.startswith("kestrel-check-"), "job_scope")
        return [*common, "-i=false", "--label", "org.kestrel.check=" + name, job]


@contextmanager
def staged(job):
    require(job in CPU | {"validate", "device"}, "supervised_only")
    with TemporaryDirectory(prefix="kestrel-compose-") as temp:
        work = Path(temp).resolve() / "work"
        require(not work.is_relative_to(kit.ROOT), "private_stage")
        work.mkdir()
        if job == "device":
            kit.copy_inputs(work, ("deploy/windows/cuda_smoke.py",))
        elif job in CPU:
            kit.copy_inputs(work)
        yield Project(work)


def device_preflight():
    pilot_gates.check("K19")
    root = offline_checks.store_root(Path(os.environ["LOCALAPPDATA"]) / "Kestrel/development")
    driver_media.check("after", root)
    host = driver_media.probe("host")
    require(not readiness.evaluate(host)["static_blockers"] and host["gpu"][0]["utilization_pct"] == 0, "device_busy")
    return host, qualify_cuda.check_stability(driver_media.probe("stability"))


def timing(values, count):
    fields = ["min", *(key for key, size in (("p50", 2), ("p95", 20), ("p99", 100)) if count >= size), "max"]
    require(type(values) is dict and set(values) == {"n", *fields}
            and type(values["n"]) is int and values["n"] == count, "stage_samples")
    points = [values[k] for k in fields]
    require(all(type(v) in (float, int) and isfinite(v) and 0 <= v <= 3000 for v in points)
            and points == sorted(points) and (count > 1 or points[0] == points[-1]), "stage_timing")


def outage_report(data):
    """Exact allowlist. Never export operator evidence, child output or request IDs."""
    doc = gpu_kit.parse(data)
    require(type(doc) is dict and set(doc) == {"kind", "synthetic", "full_chat", "generation_limit", "stages"}
            and doc["kind"] == "cpu_outage" and doc["synthetic"] is True and doc["full_chat"] is False
            and type(doc["generation_limit"]) is int and doc["generation_limit"] == 1
            and type(doc["stages"]) is list and len(doc["stages"]) == 12, "outage_scope")
    cases = [(n, f) for n in (1, 5, 10, 20) for f in ("shutdown", "worker_exit", "pressure")]
    for row, (size, fault) in zip(doc["stages"], cases):
        expected = dict(users=size, fault=fault, held=size, peak_waiting=size - 1, dispatches=1, overflow_429=1,
                        unavailable_503=size, accounted=size + 1, visible=0, old_exit_confirmed=True,
                        quarantined=fault != "shutdown", replacement_probe=True, retry_count=0,
                        queue_alert=True, busy_503=1)
        times = {"withdrawal_us", "recovery_us", "failed_ms", "failed_wait_ms", "failed_service_ms"}
        require(type(row) is dict and set(row) == set(expected) | times
                and all(type(row[k]) is type(v) and row[k] == v for k, v in expected.items()), "outage_result")
        require(type(row["withdrawal_us"]) is type(row["recovery_us"]) is int
                and 0 < row["withdrawal_us"] <= row["recovery_us"] < 20_000_000, "outage_clock")
        timing(row["failed_ms"], size)
        timing(row["failed_wait_ms"], size)
        timing(row["failed_service_ms"], 1)
    return doc


def benchmark_report(data):
    """The measurement format permits finite decimals. The inference contract remains integer-only."""
    row = gpu_kit.parse(data)
    require(type(row) is dict and set(row) == {"kind", "stages", "generation_limit", "full_chat", "warehouse"}
            and row["kind"] == "cpu_k05_loopback" and row["full_chat"] is row["warehouse"] is False
            and type(row["generation_limit"]) is int and row["generation_limit"] == 1, "report_scope")
    stages = row["stages"]
    require(type(stages) is list and all(type(r) is dict for r in stages)
            and [r.get("users") for r in stages] == [1, 5, 10, 20], "stage_count")
    series = {"end_to_end_ms", "service_ms", "gateway_queue_ms"}
    for sample in stages:
        require(set(sample) == series | {"dispatches", "failed_ms", "failure_pct", "gateway_idle",
                "generation_limit", "outcomes", "passed", "peak_waiting", "requested", "requests",
                "resources", "structured_success_pct", "successful_per_second", "timeout_pct", "users",
                "wall_seconds", "admission", "peak_running", "finished", "receipts"}, "stage_fields")
        receipts = sample["receipts"]
        require(type(receipts) is dict and all(type(n) is int for n in receipts.values())
                and receipts == dict(matched=100, missing=0, unexpected=0, duplicates=0, dropped=0)
                and type(sample["peak_running"]) is type(sample["finished"]) is int
                and sample["peak_running"] == 1 and sample["finished"] == 100, "stage_receipts")
        for key in series:
            timing(sample[key], 100)
        counts = sample["admission"]
        empty = dict(overflows=0, timeouts=0, cancelled=0, timing_drops=0, failed_wait_ms={"n": 0},
                     failed_service_ms={"n": 0}, queue_alert=sample["gateway_queue_ms"]["max"] >= 1000)
        require(type(counts) is dict and counts == empty
                and all(type(counts[k]) is type(value) for k, value in empty.items())
                and type(counts["failed_wait_ms"]["n"]) is type(counts["failed_service_ms"]["n"]) is int,
                "admission_drift")
        require(sample["passed"] is sample["gateway_idle"] is True and sample["failed_ms"] == {"n": 0}
                and sample["generation_limit"] == 1 and sample["outcomes"] == {"ok": 100}
                and sample["requested"] == sample["requests"] == sample["dispatches"] == 100
                and sample["structured_success_pct"] == 100 and sample["failure_pct"] == sample["timeout_pct"] == 0
                and sample["resources"] == {"fault": False, "samples": 0}
                and type(sample["peak_waiting"]) is int and 0 <= sample["peak_waiting"] < sample["users"],
                "stage_failed")
        require(all(type(sample[key]) is int for key in ("dispatches", "requested", "requests", "users",
                                                          "generation_limit"))
                and all(type(sample[key]) in (int, float) for key in ("failure_pct", "structured_success_pct",
                                                                     "timeout_pct"))
                and type(sample["failed_ms"]["n"]) is type(sample["outcomes"]["ok"]) is int
                and type(sample["resources"]["samples"]) is int and sample["resources"]["fault"] is False,
                "stage_types")
        for key in ("wall_seconds", "successful_per_second"):
            value = sample[key]
            require(type(value) in (int, float) and isfinite(value) and value > 0, "stage_timing")
    return row


def transport_report(data):
    record = fixture.decode(data)
    require(set(record) == {"kind", "paired", "cases"} and record["kind"] == "synthetic_loopback"
            and record["paired"] is False
            and [r["case"] for r in record["cases"]] == list(r08_probe.CASES), "transport_report")
    for row in record["cases"]:
        require(set(row) == {"case", "observations", "requests", "first_admission_ms", "last_admission_ms",
                              "finished", "interrupted", "elapsed_ms", "dispatches", "verified_echoes",
                              "visible", "clean", "retries"}
                and row["clean"] is True and row["retries"] == 0 and row["finished"] == row["dispatches"]
                and tuple(row["observations"]) == r08_probe.CASES[row["case"]]
                and row["requests"] == len(row["observations"]), "transport_case")
        require(all((v is None and k in ("first_admission_ms", "last_admission_ms"))
                    or (type(v) is int and 0 <= v <= 240000)
                    for k, v in row.items() if k not in ("clean", "case", "observations")), "transport_counter")
        items = r08_probe.CASES[row["case"]]
        first, last = row["first_admission_ms"], row["last_admission_ms"]
        expected = sum(v not in ("denied", "capacity") for v in items)
        require(row["dispatches"] == expected and row["visible"] == items.count("ok")
                and row["verified_echoes"] == sum(v in ("ok", "shape", "capacity") for v in items)
                and row["interrupted"] == items.count("cancelled"), "transport_result")
        if expected:
            require(first is not None and last is not None and first <= last <= row["elapsed_ms"]
                    and (expected > 1 or first == last), "transport_clock")
        else:
            require(first is last is None, "transport_clock")
    return record


def finish_job(name, job, *, interrupted):
    """Resolve an interrupted one-shot only by its exact name, label, image and immutable ID."""
    require(job in CPU | {"device"} and re.fullmatch(r"kestrel-check-[a-f0-9]{32}", name), "job_scope")
    kit.require_local()
    args = ("container", "ls", "-aq", "--no-trunc", "--filter", "name=^/" + name + "$")
    cid = kit.docker(*args, capture=True, timeout=10)
    if not cid:
        return
    require(interrupted and re.fullmatch("[a-f0-9]{64}", cid), "job_still_present")
    view = ('{{.Id}} {{.Name}} {{.Config.Image}} {{index .Config.Labels "org.kestrel.check"}} '
            '{{index .Config.Labels "com.docker.compose.project"}} {{.HostConfig.NetworkMode}}')
    expected = [cid, "/" + name, offline_checks.CHECKS if job in CPU else gpu_kit.DIGEST, name, PROJECT, "none"]
    observed = kit.docker("container", "inspect", "--format", view, cid, capture=True, timeout=10)
    require(observed.split() == expected, "unexpected_job")
    kit.docker("stop", "--time=10", cid, capture=True, timeout=20)
    require(not kit.docker(*args, capture=True, timeout=10), "job_still_present")


def run(job):
    with staged(job) as project:
        if job == "validate":
            runtime_image(offline_checks.CHECKS)
            runtime_image(gpu_kit.DIGEST)
            return {"kind": "compose_config", "profiles": sorted(set(PROFILES.values())), "started": 0}
        runtime_image(offline_checks.CHECKS if job in CPU else gpu_kit.DIGEST)
        if job == "device":
            host, boot = device_preflight()
        name = "kestrel-check-" + uuid4().hex
        cmd = project.command(job, name)
        try:
            data = subprocess.run(cmd, env=project.env, capture_output=True, timeout=240)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            finish_job(name, job, interrupted=True)
            raise
        finish_job(name, job, interrupted=False)
        if job == "device" and data.returncode:
            raise ValueError(runtime_log.device_error(data.stderr))
        require(data.returncode == 0 and len(data.stdout) < 262144, "job_" + job)
        if job == "device":
            require(qualify_cuda.check_stability(driver_media.probe("stability")) == boot, "device_stability")
            return {"kind": "compose_device_supplement", "paired": False,
                    "device": qualify_cuda.validate_device(gpu_kit.parse(data.stdout), host)}
        if job == "tests":
            report = re.search(rb"Ran (\d+) tests? in .*?OK(?: \(skipped=(\d+)\))?", data.stderr, re.S)
            require(report and b"PASS 60 tasks" in data.stdout and b"Capacity example" in data.stdout, "missing_tests")
            return {"kind": "isolated_checks", "tests": int(report[1]), "skipped": int(report[2] or b"0"),
                    "verified": True}
        if job == "outage":
            return outage_report(data.stdout)
        return transport_report(data.stdout) if job == "transport" else benchmark_report(data.stdout)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("job", choices=sorted(CPU | {"validate", "device"}))
    args = cli.parse_args()
    with runtime_log.measure("compose_" + args.job):
        report = run(args.job)
    print(json.dumps(report, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        reason = str(error) if type(error) is ValueError else type(error).__name__
        if not re.fullmatch("[a-zA-Z0-9_]{1,48}", reason):
            reason = "invalid_observation"
        sys.exit("Compose held. Check gated inputs and local Docker status. " + reason)
