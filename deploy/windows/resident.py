"""Windows host supervisor. A fixed local image, one isolated worker and no published port."""
import argparse
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from time import monotonic_ns
from uuid import uuid4

from . import (checks_image, compose, driver_media, fixture, gpu_kit, offline_checks, pilot_gates,
               proposal, qualify_cuda, readiness, runtime_check, runtime_worker, stage_model, worker_pipe)
from .gpu_kit import require

IMAGE_PIN = "cd5cc17f5168818ffa1daa86c652003302a87be3132ce23cdf3ee17478109d92"
MODEL_PIN = "1f3798743b33857f2a9b4c9b08b42d5e6b87c808c516aa0d33a412459bb41a95"
NAME = compose.RESIDENT
LABEL = compose.LABEL
CID = re.compile("[0-9a-f]{64}")
MODULES = ("context_limit", "fixture", "guest_isolation", "guest_memory", "proposal", "runtime_worker", "stage_model",
           "token_budget", "worker_health")
INPUTS = ("examples/agent.json", "contracts/agent.schema.json", "contracts/workflow.json",
          "deploy/windows/runtime.json", "deploy/windows/qwen4b.files.json")
LIMITS = ("--pull=never", "--network=none", "--read-only", "--cap-drop=ALL",
          "--security-opt=no-new-privileges", "--user=65534:65534", "--log-driver=none",
          "--gpus=device=0", "--memory=12g", "--memory-swap=12g", "--cpus=6", "--pids-limit=384",
          "--shm-size=1g", "--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=1g", "--workdir=/work",
          "--tmpfs=/run/kestrel-cache:rw,exec,nosuid,nodev,size=128m,uid=65534,gid=65534,mode=0700",
          "--tmpfs=/run/kestrel-data:rw,nosuid,nodev,noexec,size=384m,uid=65534,gid=65534,mode=0700",
          "--env=TRITON_CACHE_DIR=/run/kestrel-cache/triton", "--env=TORCHINDUCTOR_CACHE_DIR=/run/kestrel-cache/torch",
          "--env=VLLM_CACHE_ROOT=/run/kestrel-data/vllm", "--env=CUDA_CACHE_PATH=/run/kestrel-data/cuda",
          "--env=HOME=/tmp", "--env=HF_HOME=/run/kestrel-data/hf", "--env=HF_HUB_OFFLINE=1",
          "--env=XDG_CACHE_HOME=/run/kestrel-data",
          "--env=HF_HUB_DISABLE_TELEMETRY=1", "--env=TRANSFORMERS_OFFLINE=1",
          "--env=VLLM_NO_USAGE_STATS=1", "--env=DO_NOT_TRACK=1", "--env=OMP_NUM_THREADS=2",
          "--env=TOKENIZERS_PARALLELISM=false", "--env=VLLM_WORKER_MULTIPROC_METHOD=spawn",
          "--env=VLLM_HOST_IP=127.0.0.1", "--env=VLLM_LOGGING_LEVEL=ERROR",
          *("--env=" + k + "=" + v for k, v in runtime_worker.NO_EXPORT.items()),
          "--env=NVIDIA_DRIVER_CAPABILITIES=compute,utility")


def store():
    return offline_checks.store_root(Path(os.environ["LOCALAPPDATA"]) / "Kestrel/development")


def command(work, model, run):
    require(bool(runtime_worker.IDENTIFIER.fullmatch(run)), "invalid_run")
    require(work.is_dir() and work == work.resolve() and model.is_dir() and model == model.resolve()
            and model.name == stage_model.PIN["revision"] and not model.is_relative_to(fixture.ROOT)
            and not work.is_relative_to(fixture.ROOT), "unexpected_bind")
    return ["docker", "run", "--rm", "-i", "--name=" + NAME, "--label=" + LABEL + "=" + run,
            *LIMITS, checks_image.mount(work, "/work"), checks_image.mount(model, "/models/selected"),
            "--entrypoint=python3", gpu_kit.DIGEST, "-B", "-m", "deploy.windows.runtime_worker"]


def check_machine(host):
    require(not readiness.evaluate(host)["static_blockers"], "host")
    gpu, = host["gpu"]
    require(gpu["driver"] == driver_media.SPEC["release"]["version"] and gpu["utilization_pct"] == 0
            and gpu["free_mib"] > gpu["total_mib"] * 0.85, "device_headroom")
    require(host["engine"]["memory_bytes"] >= 14 * 2**30 and host["available_gib"] >= 6
            and host["free_gib"] >= 40, "capacity")


def check_evidence(root, host, boot):
    """Require a real before/after device pair, in addition to both committed status records."""
    evidence = offline_checks.store_root(root / "evidence")
    previous, current = qualify_cuda.completed_records(evidence)
    later = qualify_cuda.matching_repeat(previous, current, host)
    require(later <= datetime.fromisoformat(boot) and not qualify_cuda.open_pairs(root), "device_evidence")


def docker(*args):
    checks_image.require_local()
    result = subprocess.run(["docker", *args], capture_output=True, timeout=30, check=True)
    require(len(result.stdout) <= 65536, "daemon_response")
    return result.stdout.decode().strip()


def existing():
    raw = docker("container", "ls", "-aq", "--no-trunc", "--filter", "name=^/" + NAME + "$")
    tagged = docker("container", "ls", "-aq", "--no-trunc", "--filter", "label=" + LABEL)
    # A renamed, additional or disappearing worker must never appear to be an empty slot.
    require((not raw or CID.fullmatch(raw)) and raw == tagged, "unexpected_container")
    return raw


def identity(cid, run):
    require(CID.fullmatch(cid) and runtime_worker.IDENTIFIER.fullmatch(run), "container_identity")
    view = '{{.Id}} {{.Name}} {{.Config.Image}} {{index .Config.Labels "' + LABEL + '"}} {{.HostConfig.NetworkMode}}'
    expected = [cid, "/" + NAME, gpu_kit.DIGEST, run, "none"]
    require(docker("container", "inspect", "--format", view, cid).split() == expected,
            "container_identity")


def retire(run, bound=None):
    """Use an immutable container ID. A name collision must never stop someone else's work."""
    cid = existing()
    if cid:
        require(bound is None or cid == bound, "replaced_container")
        identity(cid, run)
        docker("stop", "--time=15", cid)
    require(not existing(), "container_still_present")


def receipt(root):
    return offline_checks.store_root(root / "evidence") / "resident-open.json"


def mark(root, run):
    require(type(run) is str and runtime_worker.IDENTIFIER.fullmatch(run), "invalid_run")
    with receipt(root).open("xb") as handle:
        handle.write(fixture.encode({"image": gpu_kit.DIGEST, "run": run}))
        handle.flush()
        os.fsync(handle.fileno())


def pending(root):
    path = receipt(root)
    if not path.exists():
        return None
    gpu_kit.regular(path)
    require(path.stat().st_size <= 256, "uncertain_receipt")
    body = fixture.decode(path.read_bytes())
    require(set(body) == {"image", "run"} and body["image"] == gpu_kit.DIGEST
            and runtime_worker.IDENTIFIER.fullmatch(body["run"]), "uncertain_receipt")
    return body["run"]


def binding(root, run):
    require(type(run) is str and runtime_worker.IDENTIFIER.fullmatch(run), "invalid_run")
    return receipt(root).with_name("resident-" + run + "-bound.json")


def bound_id(root, run):
    path = binding(root, run)
    if not path.exists():
        return None
    gpu_kit.regular(path)
    require(path.stat().st_size == 64, "invalid_binding")
    cid = path.read_bytes().decode("ascii")
    require(CID.fullmatch(cid), "invalid_binding")
    return cid


def bind(root, run, cid):
    require(pending(root) == run and CID.fullmatch(cid), "wrong_admission")
    with binding(root, run).open("xb") as handle:
        handle.write(cid.encode("ascii"))
        handle.flush()
        os.fsync(handle.fileno())
    require(bound_id(root, run) == cid, "binding_not_confirmed")


def close_receipt(root, run):
    require(pending(root) == run and not existing(), "unsettled")
    current = receipt(root)
    target = current.with_name("resident-" + run + "-retired.json")
    require(not target.exists(), "prior_receipt")
    current.rename(target)


def recover(root, stop=False, expected_run=None):
    """Reconcile only local computation. A failed job never causes an automatic rerun."""
    run = pending(root)
    require(run is not None and (expected_run is None or expected_run == run), "no_matching_receipt")
    cid = bound_id(root, run)
    if stop:
        retire(run, cid)
    require(not existing(), "still_resident")
    state = driver_media.probe("driver")
    require(state["idle"] is True and state["installer_active"] is False, "confirm_idle")
    close_receipt(root, run)


def preflight():
    pilot_gates.check("K21")
    require(os.name == "nt", "windows_only")
    root = store()
    require(not pending(root) and not existing(), "recover_before_start")
    require(shutil.disk_usage(root).free >= 40 * 2**30, "storage")
    host = driver_media.probe("host")
    check_machine(host)
    boot = qualify_cuda.check_stability(driver_media.probe("stability"))
    check_evidence(root, host, boot)
    gpu_kit.inspect_local()
    gpu_kit.verify(root, "vllm", IMAGE_PIN)
    gpu_kit.verify(root, "4b", MODEL_PIN)
    driver_media.check("after", root)
    if runtime_check.current(root, host, boot) is None:
        runtime_check.run(device=True)
        require(runtime_check.current(root, host, boot) is not None, "runtime_probe")
        check_machine(driver_media.probe("host"))
    require(not existing(), "already_resident")
    return root


async def finish(child, backend, root, run):
    backend.withdraw()
    try:
        async with asyncio.timeout(30):
            await child.wait()
    except TimeoutError:
        await asyncio.to_thread(retire, run, bound_id(root, run))
        await asyncio.wait_for(child.wait(), 10)
    # Confirm retirement independently before clearing the durable admission guard.
    require(child.returncode == 0, "review_worker_exit")
    await asyncio.to_thread(recover, root, expected_run=run)


def check_started(root, run, project, cid):
    """Only this supervisor can release the load frame after Docker creates the worker."""
    identity(cid, run)
    data, = json.loads(docker("container", "inspect", cid))
    require(data["Id"] == cid, "container_identity")
    compose.validate_running(data, project.worker, compose.PROJECT, run)
    require(project.model is not None and "deploy" in project.worker, "device_required")
    pilot_gates.check(compose.model_gate(project.model))
    check_machine(driver_media.probe("host"))
    bind(root, run, cid)


async def wait_for_worker(child, run):
    require(runtime_worker.IDENTIFIER.fullmatch(run), "invalid_run")
    async with asyncio.timeout(45):
        while child.returncode is None:
            cid = await asyncio.to_thread(docker, "container", "ls", "-q", "--no-trunc",
                                          "--filter", "label=" + LABEL + "=" + run)
            if cid:
                require(CID.fullmatch(cid) and await asyncio.to_thread(existing) == cid, "unexpected_container")
                return cid
            await asyncio.sleep(0.2)
    raise ValueError("compose_startup_failed")


@asynccontextmanager
async def resident(watch, *, challenger=False, dynamic=False):
    require(type(dynamic) is bool and not (challenger and dynamic), "worker_scope")
    require(not watch.held and watch.worker is None, "launch_pressure")
    backend_type = worker_pipe.Backend
    revision = stage_model.PIN["revision"]
    inputs = INPUTS + tuple(f"deploy/windows/{name}.py" for name in MODULES)
    if dynamic:
        await asyncio.to_thread(pilot_gates.human)
        backend_type = worker_pipe.Interactive
        inputs += ("deploy/windows/dynamic_plan.py", "deploy/windows/catalogue_scope.py",
                   "deploy/windows/plan_labels.py", "deploy/windows/plan_periods.py",
                   "deploy/windows/plan_constraints.py")
    if challenger:
        from . import challenger_backend, challenger_profile
        require(challenger is True, "candidate_scope")
        await asyncio.to_thread(pilot_gates.check, "K26")
        backend_type = challenger_backend.Candidate
        revision = challenger_profile.REVISION
        inputs += ("deploy/windows/challenger_profile.py", "deploy/windows/fp8_probe.py",
                   "deploy/windows/qwen9b.files.json")
    root = await asyncio.to_thread(preflight)
    if challenger:
        await asyncio.to_thread(gpu_kit.verify, root, "9b", challenger_profile.MEDIA_PIN)
    require(not watch.held, "launch_pressure")
    with tempfile.TemporaryDirectory(prefix="kestrel-service-") as tmp:
        work = Path(tmp).resolve() / "work"
        require(not work.is_relative_to(fixture.ROOT), "use_external_store")
        checks_image.copy_inputs(work, inputs)
        run = uuid4().hex
        model = root / "models" / revision
        project = await asyncio.to_thread(compose.Project, work, model, challenger=challenger)
        cmd = project.command("resident", NAME, run=run)
        require(not watch.held, "launch_pressure")
        mark(root, run)
        start = monotonic_ns()
        child = await asyncio.create_subprocess_exec(
            *cmd, env=project.env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, limit=runtime_worker.OUT_CAP)
        backend = backend_type(child)
        try:
            cid = await wait_for_worker(child, run)
            await asyncio.to_thread(check_started, root, run, project, cid)
            if dynamic:
                await asyncio.to_thread(pilot_gates.human)
            await watch.start(backend)
            require(await asyncio.to_thread(existing) == cid and bound_id(root, run) == cid, "replaced_container")
            await asyncio.to_thread(identity, cid, run)
            await backend.check()
            backend.run_id = run
            backend.startup_ns = monotonic_ns() - start
            yield backend
        finally:
            await finish(child, backend, root, run)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("status", "check", "stop", "reconcile"), default="status", nargs="?")
    args = parser.parse_args()
    if args.action == "status":
        print(json.dumps({"receipt": bool(pending(store())), "named_container": bool(existing()),
                          "service": proposal.MODEL, "health_tested": False}))
    elif args.action == "check":
        preflight()
        print("Preflight passed. No model started.")
    else:
        recover(store(), stop=args.action == "stop")
        print("Local worker absent and device idle. Reconcile the Mac turn before any new attempt.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, IndexError, RuntimeError, TypeError, subprocess.SubprocessError):
        sys.exit("Service held. Check K21 gates, prior receipt, media and device state.")
