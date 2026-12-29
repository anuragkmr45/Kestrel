"""K19 supplemental Compose control. No model, server, generation, receipt or qualification pair."""
import asyncio
from copy import deepcopy
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic_ns
from uuid import uuid4

from deploy.windows import (checks_image as kit, compose, driver_media, gpu_kit, guest_memory,
                            metrics, qualify_cuda, resident, runtime_worker)
from deploy.windows.gpu_kit import require
from tests.windows.probe_compose_lifecycle import observe

CHILD = "tests/windows/device_role_child.py"
INPUTS = ("deploy/windows/guest_isolation.py", "deploy/windows/guest_memory.py", "deploy/windows/worker_health.py")


def check_stage(folder):
    """The live worker, configuration, secrets and weight files cannot appear in either mount."""
    work, dummy = folder / "work", folder / "empty"
    require(not folder.is_relative_to(kit.ROOT) and folder.resolve(strict=True) == folder
            and work.resolve(strict=True) == work and dummy.resolve(strict=True) == dummy, "stage")
    files = {work / key: kit.ROOT / key for key in INPUTS}
    files[work / "probe.py"] = kit.ROOT / CHILD
    require(set(work.rglob("*")) == set(files) | {work / "deploy", work / "deploy/windows"}
            and list(dummy.iterdir()) == [dummy / "sentinel"], "mount_contents")
    for target, source in files.items():
        gpu_kit.regular(target)
        gpu_kit.regular(source)
        require(target.read_bytes() == source.read_bytes(), "changed_control")
    gpu_kit.regular(dummy / "sentinel")
    require((dummy / "sentinel").read_bytes() == b"empty test mount", "mount_contents")


def stage(folder, name, label):
    require(re.fullmatch(r"kestrel-check-[a-f0-9]{32}", name)
            and runtime_worker.IDENTIFIER.fullmatch(label), "control_identity")
    require(folder.is_absolute() and folder.resolve(strict=True) == folder and not folder.is_relative_to(kit.ROOT)
            and not any(folder.iterdir()), "private_scratch")
    work, dummy = folder / "work", folder / "empty"
    kit.copy_inputs(work, INPUTS)
    (work / "probe.py").write_bytes((kit.ROOT / CHILD).read_bytes())
    dummy.mkdir()
    (dummy / "sentinel").write_bytes(b"empty test mount")
    check_stage(folder)
    # Use a separate test-only service derived from the validated limits. No resident launch command.
    template = compose.Project(work)
    service = deepcopy(template.worker)
    compose.validate_service("resident", service, work, folder / "no-model")
    service.update(container_name=name, profiles=["test"], entrypoint=["python3", "-B", "/work/probe.py"])
    service["volumes"][1]["source"] = str(dummy)
    service["healthcheck"].update(interval="1s", start_period="2s", timeout="1s", retries=1)
    spec = folder / "role.json"
    spec.write_text(json.dumps({"services": {"device-role": service}}), encoding="utf8")
    command = ["docker", "compose", "--project-directory", str(folder), "--project-name", compose.PROJECT,
               "-f", str(spec), "--profile", "test", "run", "--rm", "--no-deps", "-T", "--pull", "never",
               "--name", name, "-i", "--label", compose.LABEL + "=" + label,
               "--label", "org.kestrel.check=" + name, "device-role"]
    rendered = subprocess.run([*command[:command.index("run")], "config", "--format", "json"],
                              env=template.env, capture_output=True, check=True, timeout=20)
    require(len(rendered.stdout) < 65536 and gpu_kit.parse(rendered.stdout)["services"] == {"device-role": service},
            "role_configuration")
    return command, template.env, service


def validate(data, host):
    expected = dict(torch=runtime_worker.VERSIONS["torch"], vllm=runtime_worker.VERSIONS["vllm"],
                    cuda="13.0", compute=[8, 9], bf16=True, tensor_bytes=0)
    require(type(data) is dict and data.keys() == expected.keys() | {"guest", "free_mib", "total_mib"}
            and all(type(data[k]) is type(v) and data[k] == v for k, v in expected.items())
            and all(type(v) is int for v in data["compute"]), "device_version")
    total, free = data["total_mib"], data["free_mib"]
    require(type(total) is type(free) is int and abs(total - host["gpu"][0]["total_mib"]) <= 2
            and total * 0.85 < free <= total and guest_memory.checked(data["guest"])["samples"] == 2,
            "device_memory")
    return data


async def exercise(child, folder, name, label, service, host):
    async with asyncio.timeout(30):
        while child.returncode is None:
            cid = await asyncio.to_thread(resident.docker, "container", "ls", "-q", "--no-trunc",
                                          "--filter", "label=org.kestrel.check=" + name)
            if cid:
                break
            await asyncio.sleep(0.2)
        else:
            raise ValueError("device_start")
    require(resident.CID.fullmatch(cid), "device_identity")
    data, = json.loads(await asyncio.to_thread(resident.docker, "container", "inspect", cid))
    require(data["Id"] == cid and data["Config"]["Labels"]["org.kestrel.check"] == name, "device_identity")
    compose.validate_running(data, service, compose.PROJECT, label)
    check_stage(folder)
    await observe(cid, "unhealthy")
    child.stdin.write(b"inspect\n")
    await child.stdin.drain()
    raw = await asyncio.wait_for(child.stdout.readline(), 45)
    require(0 < len(raw) <= 1024, "no_device_result")
    result = validate(gpu_kit.parse(raw), host)
    await observe(cid, "healthy")
    child.stdin.write(b"withdraw\n")
    await child.stdin.drain()
    require(await asyncio.wait_for(child.stdout.readline(), 5) == b"withdrawn\n", "withdrawal")
    await observe(cid, "unhealthy")
    return result


async def run_case(folder, host):
    name, label = "kestrel-check-" + uuid4().hex, uuid4().hex
    command, env, service = await asyncio.to_thread(stage, folder, name, label)
    require(not resident.pending(resident.store()) and not await asyncio.to_thread(resident.existing), "occupied_slot")
    check_stage(folder)
    spec = folder / "role.json"
    gpu_kit.regular(spec)
    require(spec.read_bytes() == json.dumps({"services": {"device-role": service}}).encode(), "role_drift")
    child = await asyncio.create_subprocess_exec(*command, env=env, stdin=asyncio.subprocess.PIPE,
                                                 stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                                                 limit=2048)
    try:
        async with asyncio.timeout(100):
            result = await exercise(child, folder, name, label, service, host)
    finally:
        child.stdin.close()
        try:
            await asyncio.wait_for(child.wait(), 12)
        except TimeoutError:
            await asyncio.to_thread(compose.finish_job, name, "device", interrupted=True)
            await asyncio.wait_for(child.wait(), 20)
            raise ValueError("device_shutdown") from None
        await asyncio.to_thread(compose.finish_job, name, "device", interrupted=child.returncode != 0)
    require(child.returncode == 0 and await asyncio.wait_for(child.stdout.read(1), 2) == b"", "device_exit")
    check_stage(folder)
    return result


async def run():
    host, boot = compose.device_preflight()
    resident.check_machine(host)
    gpu_kit.inspect_local()
    started = monotonic_ns()
    with TemporaryDirectory(prefix="kestrel-device-") as tmp:
        operation = None

        def withdraw():
            if operation is not None and not operation.done():
                operation.cancel()

        async with metrics.monitor(required=True, active=withdraw) as peaks:
            operation = asyncio.create_task(run_case(Path(tmp).resolve(), host))
            result = await operation
    require(not peaks.fault and not peaks.pressure and peaks.samples >= 2, "device_pressure")
    require(not resident.existing() and not resident.pending(resident.store()), "device_retirement")
    require(qualify_cuda.check_stability(driver_media.probe("stability")) == boot, "boot_change")
    resident.check_machine(driver_media.probe("host"))
    return dict(kind="device_role", model_loaded=False, engine_started=False, retired=True,
                paired=False, device=result, resources=peaks.public(), elapsed_ms=(monotonic_ns() - started) // 10**6)


if __name__ == "__main__":
    if sys.argv[1:] != ["--device"]:
        raise SystemExit("Use --device on the approved K19 host. No inference or model mount.")
    try:
        print(json.dumps(asyncio.run(run()), allow_nan=False, sort_keys=True))
    except (Exception, KeyboardInterrupt, asyncio.CancelledError) as exc:
        code = str(exc) if type(exc) is ValueError and re.fullmatch("[a-z_]{1,48}", str(exc)) else type(exc).__name__
        sys.exit("Device role held. Inspect local job and resource state. " + code)
