"""K35. Exercise an authenticated release on disposable services with no builds or pulls."""

import argparse
import asyncio
import json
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
            else:
                asyncio.run(compose_restore.drill(trial, interrupted=True, received=True))
            expected = {
                "api",
                "worker",
                "web",
                "bi-adapter",
                "superset",
                "bi-db",
                "control",
                "warehouse",
            }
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
