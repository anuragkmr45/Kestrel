"""Private analyst sessions on the persistent synthetic core. No QA or GPU access."""

import argparse
import asyncio
import hashlib
import json
import os
import re
import socket
import subprocess
import time
from pathlib import Path

import httpx

from scripts.portable.images import LOCK, LOCK_PIN, engine
from scripts.validation.compose_core import posture, require, session
from scripts.validation.load_resources import host, safe
from scripts.validation.project import ROOT, docker, resources

PROJECT = "kestrel-human"
COMPOSE_PIN = "ded171d17bcbb6ae38933de11eea5b3d396e5b8a7e87efa20db472befc431649"
PORT = "3180"
ORIGIN = "http://127.0.0.1:" + PORT
ROLES = {
    "api": "api",
    "worker": "api",
    "migrate": "api",
    "web": "web",
    "control": "postgres",
    "warehouse": "postgres",
}
PORTS = [
    {"mode": "ingress", "host_ip": "127.0.0.1", "target": 3080, "published": PORT, "protocol": "tcp"}
]
STORES = {
    "api-socket",
    "mock-socket",
    "control-data",
    "control-socket",
    "warehouse-data",
    "warehouse-socket",
}


def compose(*args, **kwargs):
    env = {
        k: v for k, v in os.environ.items() if not k.startswith(("COMPOSE_", "KESTREL_", "INFERENCE_"))
    }
    env.update(KESTREL_WEB_PORT=PORT, INFERENCE_MODE="mock")
    return docker(
        "compose",
        "-p",
        PROJECT,
        "--env-file",
        os.devnull,
        "-f",
        "compose.yaml",
        "--profile",
        "core",
        *args,
        env=env,
        **kwargs,
    )


class Analyst:
    compose = staticmethod(compose)


def validate(plan):
    """Reject a wider or shared profile before asking Compose to create anything."""
    require(plan["name"] == PROJECT and plan["services"].keys() == ROLES.keys(), "human core only")
    require(plan["volumes"].keys() == STORES, "private stores")
    for name, volume in plan["volumes"].items():
        require(volume == {"name": PROJECT + "_" + name}, "owned volumes")
    require(plan["networks"].keys() == {"ingress"}, "one private network")
    net = plan["networks"]["ingress"]
    require(
        net["name"] == PROJECT + "_ingress" and net["driver"] == "bridge" and not net.get("external"),
        "project network",
    )
    for key, expected in (
        ("enable_ip_masquerade", "false"),
        ("enable_icc", "false"),
        ("host_binding_ipv4", "127.0.0.1"),
    ):
        require(net["driver_opts"]["com.docker.network.bridge." + key] == expected, "loopback gateway")
    for name, service in plan["services"].items():
        require(
            service["pull_policy"] == "never"
            and service["read_only"] is True
            and not any(
                service.get(k)
                for k in ("privileged", "devices", "cap_add", "secrets", "configs", "volumes_from")
            )
            and service["cap_drop"] == ["ALL"]
            and all(m["type"] == "volume" and m["source"] in STORES for m in service["volumes"]),
            "service isolation",
        )
        if name == "web":
            require(
                service["ports"] == PORTS and list(service["networks"]) == ["ingress"],
                "private listener",
            )
        else:
            require(
                service.get("network_mode") == "none" and not service.get("ports"), "backend isolation"
            )
        if ROLES[name] == "api":
            require(
                service["environment"]
                == {
                    "INFERENCE_MODE": "mock",
                    "KESTREL_ENVIRONMENT": "development",
                    "KESTREL_DATA_CLASS": "synthetic_only",
                    "KESTREL_RUNTIME": "compose_synthetic",
                },
                "deterministic core",
            )


def images():
    raw = (ROOT / LOCK).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == LOCK_PIN, "reviewed Docker images")
    selected = json.loads(raw)["images"]
    return {name: selected[role]["index"] for name, role in ROLES.items()}


def inventory(plan, approved):
    """Inspect only this project's stack. A partial install is never an empty project."""
    ids = (
        docker("ps", "-aq", "--no-trunc", "--filter", "label=com.docker.compose.project=" + PROJECT)
        .stdout.decode()
        .splitlines()
    )
    if not ids:
        return {}
    require(
        len(ids) == len(ROLES) and all(re.fullmatch("[0-9a-f]{64}", i) for i in ids),
        "complete human stack",
    )
    found = {}
    for item in json.loads(docker("inspect", *ids).stdout):
        labels = item["Config"]["Labels"]
        name = labels["com.docker.compose.service"]
        require(
            name in ROLES
            and name not in found
            and labels["com.docker.compose.project"] == PROJECT
            and labels["com.docker.compose.project.working_dir"] == str(ROOT)
            and labels["com.docker.compose.project.config_files"] == str(ROOT / "compose.yaml")
            and item["Image"] == approved[name]
            and item["Name"] == "/" + PROJECT + "-" + name + "-1"
            and item["Config"]["User"] == plan["services"][name]["user"]
            and not item["HostConfig"]["Privileged"],
            "known workspace",
        )
        mounts = {(m["Name"], m["Destination"]) for m in item["Mounts"] if m["Type"] == "volume"}
        expected = {
            (PROJECT + "_" + m["source"], m["target"]) for m in plan["services"][name]["volumes"]
        }
        require(
            mounts == expected and all(m["Type"] in {"volume", "tmpfs"} for m in item["Mounts"]),
            "project storage",
        )
        if name == "web":
            require(
                set(item["NetworkSettings"]["Networks"]) == {PROJECT + "_ingress"}
                and item["HostConfig"]["PortBindings"]
                == {"3080/tcp": [{"HostIp": "127.0.0.1", "HostPort": PORT}]},
                "approved port",
            )
        else:
            require(
                item["HostConfig"]["NetworkMode"] == "none" and not item["HostConfig"]["PortBindings"],
                "no public backend",
            )
        state = item["State"]
        if name == "migrate":
            require(state["Status"] == "exited" and state["ExitCode"] == 0, "completed migration")
        else:
            require(state["Status"] in ("running", "exited"), "known service state")
            found[name] = state.get("Health", {}).get("Status") if state["Running"] else "stopped"
    require(found.keys() == ROLES.keys() - {"migrate"}, "one of each role")
    return found


def first_start(plan, approved):
    baseline = host()
    safe(baseline, baseline)
    require(
        not resources(PROJECT)
        and not docker("network", "ls", "-q", "--filter", "name=^" + PROJECT + "_ingress$").stdout,
        "isolated project",
    )
    volumes = docker("volume", "ls", "-q").stdout.decode().splitlines()
    require(not set(volumes).intersection(PROJECT + "_" + key for key in STORES), "unused volume")
    for name, role in (("control", "postgres"), ("api", "api"), ("web", "web")):
        ref = plan["services"][name]["image"]
        require(
            ref == "kestrel-local/" + role + ":0.3.0"
            and docker("image", "inspect", "--format", "{{.Id}}", ref).stdout.strip()
            == approved[name].encode(),
            "cached build",
        )
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", int(PORT)))
    compose("up", "-d", "--wait", "--no-build", "--pull", "never", "--no-recreate", timeout=175)


def resume(plan, approved):
    """Start the same stopped containers in dependency order. Never rerun migrations."""
    baseline = host()
    safe(baseline, baseline)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", int(PORT)))
    for services in (("control", "warehouse"), ("api", "worker"), ("web",)):
        docker("start", *(PROJECT + "-" + name + "-1" for name in services), timeout=45)
        deadline = time.monotonic() + 55
        while True:
            states = inventory(plan, approved)
            if all(states[name] == "healthy" for name in services):
                break
            require(
                time.monotonic() < deadline
                and all(states[name] in {"starting", "healthy"} for name in services),
                "service startup",
            )
            time.sleep(1)


async def ready():
    async with httpx.AsyncClient(base_url=ORIGIN, trust_env=False, timeout=5) as http:
        response = await http.get("/readyz")
        require(
            response.status_code == 200
            and response.json() == {"ready": True, "synthetic": True, "inference": "mock"},
            "API and stores ready",
        )
        require((await http.get("/v1/threads")).status_code == 401, "private history")


def idle(directory):
    for prefix in ("k36", "k36f", "human"):
        for path in directory.glob(f"kestrel-{prefix}-session-*"):
            require(
                path.is_dir() and not path.is_symlink() and (path / "retired").is_file(),
                "dedicated trial must retire first",
            )


def ensure(*, start):
    if start:
        idle(Path.home() / ".local/share")
    engine()
    config = ROOT / "compose.yaml"
    require(
        not config.is_symlink() and hashlib.sha256(config.read_bytes()).hexdigest() == COMPOSE_PIN,
        "reviewed core profile",
    )
    plan = json.loads(compose("config", "--format", "json").stdout)
    validate(plan)
    approved = images()
    running = inventory(plan, approved)
    if start and not running:
        first_start(plan, approved)
        running = inventory(plan, approved)
    elif start and set(running.values()) == {"stopped"}:
        print(
            "Starting the five existing private services. Your saved threads stay in place.", flush=True
        )
        resume(plan, approved)
        running = inventory(plan, approved)
    require(
        bool(running) and set(running.values()) == {"healthy"}, "not ready, automatic repair disabled"
    )
    posture(compose)
    asyncio.run(ready())


def open_analyst():
    """No credential in terminal, URL, environment, argv, files or logs."""
    result = subprocess.run(
        ["node", "scripts/human.mjs"],
        cwd=ROOT / "apps/web",
        input=session(Analyst, "analyst").encode("ascii"),
        env={k: v for k, v in os.environ.items() if k in {"HOME", "PATH", "TMPDIR", "LANG", "LC_ALL"}},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=930,
        check=False,
    )
    require(result.returncode == 0, "private analyst window")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group(required=True)
    options.add_argument(
        "--start",
        action="store_true",
        help="Create or start the dedicated core, or verify it if running",
    )
    options.add_argument(
        "--check", action="store_true", help="Inspect without opening a browser or issuing a session"
    )
    options.add_argument(
        "--open",
        action="store_true",
        help="Start the dedicated core and open a fresh private Chrome login",
    )
    args = parser.parse_args()
    try:
        ensure(start=not args.check)
        print(
            "Private synthetic conversations",
            ORIGIN,
            "· Deterministic only · No live GPU or dashboard writes",
            flush=True,
        )
        if args.open:
            print(
                "Private Chrome session, up to 15 minutes. Sign out when finished. The database stays available.",
                flush=True,
            )
            open_analyst()
    except (
        OSError,
        KeyError,
        ValueError,
        RuntimeError,
        httpx.HTTPError,
        subprocess.TimeoutExpired,
    ) as exc:
        reason = str(exc) if type(exc) is RuntimeError else type(exc).__name__
        raise SystemExit(
            "Human workspace held. "
            + reason
            + ". Keep existing stores and inspect the dedicated project."
        ) from None


if __name__ == "__main__":
    main()
