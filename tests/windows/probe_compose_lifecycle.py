"""Run a disposable stdin/health/retirement exercise on the pinned image, without a device or model."""
import asyncio
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from time import monotonic
from unittest.mock import patch
from uuid import uuid4

from deploy.windows import compose, gpu_kit, guest_memory, resident
from deploy.windows.gpu_kit import require


CHILD = r"""
import errno
import json
import os
from pathlib import Path
import signal
import sys

from deploy.windows import guest_memory, worker_health

if (os.geteuid() != 65534 or {p.name for p in Path("/sys/class/net").iterdir()} != {"lo"}
        or any(Path(p).exists() for p in ("/dev/dxg", "/dev/nvidia0", "/var/run/docker.sock",
                                          "/work/.git"))
        or not all(os.statvfs(p).f_flag & os.ST_RDONLY for p in ("/work", "/"))
        or not all(os.statvfs(p).f_flag & os.ST_NOEXEC for p in ("/tmp", "/run/kestrel-data", "/run/kestrel-health"))
        or os.statvfs("/run/kestrel-cache").f_flag & os.ST_NOEXEC
        or {k: v for k, v in os.environ.items() if k.startswith("OTEL_")} != {
            "OTEL_SDK_DISABLED": "true", "OTEL_TRACES_EXPORTER": "none", "OTEL_METRICS_EXPORTER": "none",
            "OTEL_LOGS_EXPORTER": "none"}):
    raise SystemExit(2)
signal.alarm(60)
if sys.argv[1:] == ["--storage"]:
    from deploy.windows import guest_isolation, runtime_worker

    guest_isolation.verify()
    runtime_worker.check_telemetry(os.environ, sys.modules)
    marker = runtime_worker.MODEL_DIR / "offline-control"
    if list(marker.parent.iterdir()) != [marker] or marker.read_bytes() != b"disposable":
        raise SystemExit(6)
    try:
        with marker.open("r+b"):
            raise SystemExit(7)
    except OSError as exc:
        if exc.errno not in (errno.EROFS, errno.EACCES):
            raise
    for directory in ("cache", "data", "health"):
        with (Path("/run/kestrel-" + directory) / "ephemeral").open("xb") as handle:
            handle.write(b"local")
elif sys.argv[1:] or Path("/models/selected").exists():
    raise SystemExit(8)
budget = guest_memory.Budget()
budget.sample()
with Path("/run/kestrel-cache/ok").open("xb") as out:
    out.write(b"ok")
if worker_health.current() or sys.stdin.buffer.readline() != b"check\n":
    raise SystemExit(3)
worker_health.publish(True)
print("ready", flush=True)
if sys.stdin.buffer.readline() != b"withdraw\n":
    raise SystemExit(4)
worker_health.publish(False)
print(json.dumps(budget.sample()), flush=True)
print("offline", flush=True)
if sys.stdin.buffer.readline() != b"":
    raise SystemExit(5)
"""


def setup(folder, name, label, *, protocol=False, storage=False):
    require(not (protocol and storage), "exclusive_control")
    work = folder / "work"
    if storage:
        compose.kit.copy_inputs(work, resident.INPUTS + tuple(f"deploy/windows/{m}.py" for m in resident.MODULES))
    else:
        compose.kit.copy_inputs(work, ("deploy/windows/worker_health.py", "deploy/windows/guest_memory.py"))
    if protocol:
        source = Path(__file__).resolve().with_name("sdk_pipe_child.py")
        gpu_kit.regular(source)
        (work / "control.py").write_bytes(source.read_bytes())
    else:
        (work / "control.py").write_text(CHILD, encoding="utf8")
    project = compose.Project(work)
    config = gpu_kit.parse(subprocess.check_output(
        [*project.base, "--profile", "*", "config", "--format", "json"], timeout=20, env=project.env))
    compose.validate(config, work, project.model or folder / "no-model")
    service = config["services"]["resident"]
    del service["deploy"]
    if storage:
        control = folder / "disposable"
        control.mkdir()
        (control / "offline-control").write_bytes(b"disposable")
        service["volumes"][1]["source"] = str(control)
    else:
        service["volumes"] = service["volumes"][:1]
    # Retain all resident limits. Only the measurement program runs in this CPU-only child.
    service.update(container_name=name, profiles=["test"], entrypoint=["python3", "-B", "/work/control.py"])
    if storage:
        service["entrypoint"].append("--storage")
    service["healthcheck"].update(interval="1s", start_period="2s", timeout="1s", retries=1)
    # Build a separate CPU-only test specification. The original remains immutable and gated.
    spec = folder / "control.json"
    spec.write_text(json.dumps({"services": {"control": service}}), encoding="utf8")
    require("deploy" not in service and len(service["volumes"]) == (2 if storage else 1)
            and service["volumes"][0]["target"] == "/work" and service["network_mode"] == "none", "cpu_only")
    return ["docker", "compose", "--project-directory", str(folder), "--project-name", name,
            "-f", str(spec), "--profile", "test", "run", "--rm", "--no-deps", "-T", "--pull", "never",
            "--name", name, "-i", "--label", resident.LABEL + "=" + label, "control"], project.env, service


async def observe(cid, status):
    end = monotonic() + 8
    while monotonic() < end:
        state = await asyncio.to_thread(resident.docker, "container", "inspect",
                                        "--format", "{{.State.Health.Status}}", cid)
        if state == status:
            return
        await asyncio.sleep(0.25)
    raise RuntimeError("health_transition")


async def interact(child, cmd, reply):
    child.stdin.write(cmd + b"\n")
    await child.stdin.drain()
    require(await asyncio.wait_for(child.stdout.readline(), 20) == reply + b"\n", "pipe_protocol")


async def run_case(folder, forced, *, storage=False):
    name, label = "kestrel-pipe-check-" + uuid4().hex, uuid4().hex
    cmd, env, service = setup(folder, name, label, storage=storage)
    with patch.object(resident, "NAME", name):
        require(not resident.existing(), "name_in_use")
        child = await asyncio.create_subprocess_exec(*cmd, env=env, stdin=asyncio.subprocess.PIPE,
                                                     stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        try:
            cid = await resident.wait_for_worker(child, label)
            resident.identity(cid, label)
            data, = json.loads(resident.docker("container", "inspect", cid))
            compose.validate_running(data, service, name, label)
            for section, prop, invalid in (("Config", "User", "root"), ("HostConfig", "DeviceRequests",
                                              compose.GPU_REQUEST), ("HostConfig", "NetworkMode", "bridge"),
                                            ("Config", "Env", data["Config"]["Env"] + ["UNDECLARED=extra"]),
                                            ("HostConfig", "MemorySwap", 0), ("HostConfig", "Tmpfs", {})):
                wrong = deepcopy(data)
                wrong[section][prop] = invalid
                try:
                    compose.validate_running(wrong, service, name, label)
                except ValueError:
                    continue
                raise RuntimeError("runtime_drift_accepted")
            await interact(child, b"check", b"ready")
            await observe(cid, "healthy")
            try:
                resident.retire(uuid4().hex)
            except ValueError as exc:
                require(str(exc) == "container_identity", "unexpected_guard")
            else:
                raise RuntimeError("foreign_label_accepted")
            require(resident.existing() == cid, "foreign_label_stop")
            child.stdin.write(b"withdraw\n")
            await child.stdin.drain()
            raw = await asyncio.wait_for(child.stdout.readline(), 5)
            require(0 < len(raw) <= 256, "guest_summary")
            memory = guest_memory.checked(gpu_kit.parse(raw))
            require(memory["samples"] == 2 and await asyncio.wait_for(child.stdout.readline(), 5) == b"offline\n",
                    "guest_withdrawal")
            print("Guest MiB", memory, flush=True)
            await observe(cid, "unhealthy")
            if forced:
                await asyncio.to_thread(resident.retire, label)
        finally:
            child.stdin.close()
            try:
                await asyncio.wait_for(child.wait(), 8)
            except TimeoutError:
                await asyncio.to_thread(resident.retire, label)
                await asyncio.wait_for(child.wait(), 20)
                raise RuntimeError("stdin_eof_timeout") from None
        require(not resident.existing(), "cleanup")
        require(child.returncode != 0 if forced else child.returncode == 0, "exit_status")
        if storage:
            marker = folder / "disposable" / "offline-control"
            require(list(marker.parent.iterdir()) == [marker] and marker.read_bytes() == b"disposable",
                    "storage_control")
            print("PASS offline role, effective limits, no IP endpoints, read-only surrogate, ephemeral cache")
        print("PASS Compose CPU", "scoped stop" if forced else "stdin EOF",
              "ready, wrong label refused, readiness withdrawn, no survivor", flush=True)


async def main():
    require(sys.argv[1:] in ([], ["--storage"]), "unknown_control")
    require((os.name != "nt" or not resident.pending(resident.store())) and not resident.existing(), "slot_busy")
    gpu_kit.inspect_local()
    for forced in (False, True):
        with tempfile.TemporaryDirectory(prefix="kestrel-pipe-") as tmp:
            await run_case(Path(tmp).resolve(), forced, storage=bool(sys.argv[1:]))


if __name__ == "__main__":
    asyncio.run(main())
