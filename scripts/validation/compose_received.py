"""K35. Exercise an authenticated release on disposable services with no builds or pulls."""

import argparse
import asyncio
import json
import re
import tempfile
from contextlib import contextmanager
from pathlib import Path

from scripts.portable.images import (
    VARIANTS,
    check,
    engine,
    installed_order,
    present,
    profile,
    release,
    verified,
)
from scripts.portable.inputs import verify_inputs
from scripts.validation import compose_bi, compose_boards, compose_core, compose_restore
from scripts.validation.layers import Layers
from scripts.validation.project import disposable, docker, loopback

TRIALS = {
    "test": ("test", ("compose.test.yaml",)),
    "core": ("core", ()),
    "bi": ("core", ()),
    "boards": ("boards", compose_boards.OVERLAYS),
    "restore": ("boards", compose_boards.OVERLAYS),
}
BOARDS = {"api", "worker", "web", "bi-adapter", "superset", "bi-db", "control", "warehouse"}


def validate(trial, roles):
    services = json.loads(trial.compose("config", "--format", "json").stdout)["services"]
    check(services.keys() == roles.keys(), "Compose service set")
    for name, record in services.items():
        check(
            "build" not in record
            and record["pull_policy"] == "never"
            and record["image"] == roles[name]
            and record["read_only"]
            and "ALL" in record["cap_drop"],
            "service image or posture",
        )
        if name != "web":
            check(record["network_mode"] == "none" and not record.get("ports"), "unexpected network")
        else:
            check(
                len(record["ports"]) == 1 and record["ports"][0]["host_ip"] == "127.0.0.1",
                "private web endpoint",
            )


def observed(run, roles, expected):
    refs = run("ps", "--all", "-q").stdout.decode().splitlines()
    check(0 < len(refs) <= len(roles), "container count")
    fmt = '{{index .Config.Labels "com.docker.compose.service"}} {{.Image}}'
    lines = docker("inspect", "--format", fmt, *refs).stdout.decode().splitlines()
    pairs = dict(line.split() for line in lines)
    check(
        len(pairs) == len(refs)
        and expected <= pairs.keys()
        and all(roles.get(name) == ref for name, ref in pairs.items()),
        "running image identities",
    )


def bridge(record, project, web):
    options = record["Options"]
    prefix = "com.docker.network.bridge."
    check(
        record["Driver"] == "bridge"
        and record["EnableIPv6"] is False
        and record["Labels"]["com.docker.compose.project"] == project
        and record["Labels"]["com.docker.compose.network"] == "ingress"
        and set(record["Containers"]) == {web}
        and options.get(prefix + "enable_ip_masquerade") == "false"
        and options.get(prefix + "enable_icc") == "false"
        and options.get(prefix + "host_binding_ipv4") == "127.0.0.1",
        "private gateway bridge",
    )


def sockets(rows):
    # Linux /proc/net lists IPv4 in native byte order on the ARM64 receiver.
    # Permit the gateway listener, its accepted sockets and local health/DNS.
    check(0 < len(rows) <= 512, "gateway socket count")
    listeners = 0
    for protocol, local, peer, state in rows:
        check(protocol in ("tcp", "udp"), "unexpected IPv6 socket")
        for endpoint in (local, peer):
            check(re.fullmatch("[A-F0-9]{8}:[A-F0-9]{4}", endpoint), "gateway endpoint")
        if protocol == "tcp" and local == "00000000:0C08" and state == "0A":
            check(peer == "00000000:0000", "gateway listener")
            listeners += 1
        elif local[:8].endswith("7F"):
            check(peer[:8].endswith("7F") or peer == "00000000:0000", "loopback peer")
        else:
            check(
                protocol == "tcp"
                and local.endswith(":0C08")
                and state in {"01", "03", "04", "05", "06", "07", "08", "09", "0B", "0C"},
                "unexpected nonlocal socket",
            )
    check(listeners == 1, "unique gateway listener")


def network_snapshot(trial):
    """Point-in-time evidence only. Never make a probe to an external destination."""
    run = trial.compose
    refs = run("ps", "--status", "running", "-q").stdout.decode().splitlines()
    check(len(set(refs)) == len(refs) == len(BOARDS), "running services")
    # Project only network metadata. Do not read environment, mounts or logs.
    fmt = (
        '[{{json .Id}},{{json (index .Config.Labels "com.docker.compose.service")}},'
        "{{json .State.Health.Status}},{{json .HostConfig.NetworkMode}},{{json .NetworkSettings.Ports}},"
        "{{json .NetworkSettings.Networks}}]"
    )
    web = None
    needed = BOARDS.copy()
    name = trial.name + "_ingress"
    lines = docker("inspect", "--format", fmt, *refs).stdout.splitlines()
    check(len(lines) == len(refs), "gateway inventory")
    for line in lines:
        ref, service, health, mode, ports, networks = json.loads(line)
        check(service in needed and health == "healthy", "missing or unhealthy service")
        needed.remove(service)
        if service != "web":
            check(mode == "none" and not ports and set(networks) <= {"none"}, "unexpected IP access")
            continue
        check(web is None and mode == name and set(networks) == {name}, "single attached gateway")
        binding = {"HostIp": "127.0.0.1", "HostPort": trial.env["KESTREL_WEB_PORT"]}
        check(ports == {"3080/tcp": [binding]}, "gateway binding")
        web = ref
    check(web is not None, "missing gateway")
    (record,) = json.loads(docker("network", "inspect", name).stdout)
    bridge(record, trial.name, web)
    sample = r"""
const fs = require("node:fs")
const out = []
for (const protocol of ["tcp","tcp6","udp","udp6"]) {
  const table = fs.readFileSync("/proc/net/"+protocol,"ascii").trim().split("\n")
  for (const line of table.slice(1)) {
    if (out.length >= 512) process.exit(1)
    out.push([protocol,...line.trim().split(/\s+/).slice(1,4)])
  }
}
process.stdout.write(JSON.stringify(out))
"""
    rows = json.loads(run("exec", "-T", "web", "node", "-e", sample, timeout=10).stdout)
    sockets(rows)
    print("PASS K35 network snapshot, one private gateway,", len(lines) - 1, "offline services")
    return web


@contextmanager
def deployment(folder, pin, kind):
    variant, overlays = TRIALS[kind]
    verify_inputs()
    layers = Layers()
    with verified(folder, pin, layers=layers) as (receipt, _):
        engine()
        for key, item in receipt["images"].items():
            check(present(item["manifest"], item["user"]), "missing loaded release image")
            installed_order(layers, key, item["manifest"])
        doc = release()
        roles = {name: doc["images"][key]["manifest"] for name, key in VARIANTS[variant].items()}
    with tempfile.TemporaryDirectory(prefix="kestrel-qa-") as scratch:
        # Never feed a supplied Compose file to the engine. Regenerate it
        # from the pinned local descriptor after exact comparison on receipt.
        current = Path(scratch).resolve() / "images.yaml"
        current.write_bytes(profile(doc, variant))
        with disposable(*overlays, str(current), KESTREL_WEB_PORT=loopback()) as trial:
            validate(trial, roles)
            yield trial, roles


def exercise(folder, pin, kind):
    with deployment(folder, pin, kind) as (trial, roles):
        run = trial.compose
        if kind == "core":
            run("up", "-d", "--wait", "--no-build", "--pull", "never", "worker", "web", "mock")
            expected = {"control", "warehouse", "api", "worker", "web"}
            observed(run, roles, expected | {"mock"})
            asyncio.run(compose_core.verify(trial))
        elif kind == "bi":
            compose_bi.verify(trial)
            expected = {"bi-db", "bi-grants", "bi-check", "superset"}
        elif kind in ("boards", "restore"):
            if kind == "boards":
                asyncio.run(compose_boards.verify(trial))
                network_snapshot(trial)
            else:
                asyncio.run(compose_restore.drill(trial, interrupted=True, received=True))
            expected = BOARDS
        else:
            run("up", "-d", "--no-build", "--pull", "never", "tests", timeout=180)
            service = run("ps", "--all", "-q", "tests").stdout.decode().strip()
            check(service and docker("wait", service, timeout=90).stdout.strip() == b"0", "test exit")
            check(b"PASS synthetic API" in docker("logs", service).stdout, "test outcome")
            expected = {"tests", "control", "warehouse", "api", "worker"}
        observed(run, roles, expected)
        print("PASS K35", kind, "verified platform manifests, no build, no pull", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--trusted-sha256", required=True)
    parser.add_argument("--trial", required=True, choices=TRIALS)
    args = parser.parse_args()
    exercise(args.folder.absolute(), args.trusted_sha256, args.trial)
