"""Pinned independent interactive projects. Never replace a running application."""

import argparse
import hashlib
import json
import os
import re
import socket
import subprocess
from pathlib import Path

import httpx

from scripts.bootstrap.human import COMPOSE_PIN, ROLES, STORES, images
from scripts.portable.images import engine
from scripts.validation.compose_core import require, session
from scripts.validation.load_resources import host, safe
from scripts.validation.project import ROOT, docker, resources

HUMAN = "kestrel-live"
SNAPSHOTS = Path.home() / ".local" / "share" / "kestrel-interactive"
EXTENSION_PIN = "139421030897933007819e40ce529a95599b1264f5181e1077e711914d7926ba"
SOURCES = {"app": "apps/interactive", "web": "apps/web/interactive"}
MOUNTS = {"app": "/opt/kestrel/apps/interactive", "web": "/app/out"}


def git(*args):
    return subprocess.check_output(
        ["/usr/bin/git", *args], cwd=ROOT, stderr=subprocess.DEVNULL, timeout=15
    )


def source_files(revision):
    require(re.fullmatch("[0-9a-f]{40}", revision), "build revision")
    for label, folder in SOURCES.items():
        prefix = folder + "/"
        tree = git("ls-tree", "-r", revision, "--", folder).decode().splitlines()
        require(1 <= len(tree) <= 100, "source count")
        for line in tree:
            mode, name = line.split("\t", 1)
            require(
                name.startswith(prefix)
                and mode.startswith("100644 blob ")
                and re.fullmatch(r"[a-zA-Z0-9_./-]+\.(?:py|sql|html|css|js)", name)
                and ".." not in name,
                "reviewed sources",
            )
            yield Path(label) / name.removeprefix(prefix), git("cat-file", "blob", mode.split()[2])


def private_folder(folder):
    require(
        folder.resolve(strict=True) == folder
        and folder.is_dir()
        and folder.stat().st_uid == os.getuid()
        and not folder.stat().st_mode & 0o077,
        "owner-only folder",
    )


class Project:
    def __init__(self, name=HUMAN):
        require(name == HUMAN or re.fullmatch(r"kestrel-live-proof-[a-f0-9]{12}", name), "live project")
        self.name = name
        self.folder = SNAPSHOTS / name
        self.selector = SNAPSHOTS / ("personal-release" if name == HUMAN else name + "-release")
        selected = self.selector
        if selected.exists() or selected.is_symlink():
            private_folder(SNAPSHOTS)
            require(
                selected.is_file()
                and not selected.is_symlink()
                and selected.stat().st_uid == os.getuid()
                and selected.stat().st_nlink == 1
                and not selected.stat().st_mode & 0o077,
                "operator release selection",
            )
            ref = selected.read_text()
            require(re.fullmatch("[a-f0-9]{40}", ref), "local release")
            self.folder = SNAPSHOTS / (("release" if name == HUMAN else name) + "-" + ref)
        self.port = 3080 if name == HUMAN else 3195
        self.origin = "http://127.0.0.1:" + str(self.port)

    def write_release(self, rev):
        """Write a new reviewed snapshot without modifying a previous deployment."""
        private_folder(SNAPSHOTS)
        require(
            self.folder in (SNAPSHOTS / self.name, SNAPSHOTS / (self.name + "-" + rev))
            and git("branch", "--show-current").strip() == b"dev/mac"
            and git("rev-parse", "HEAD").strip() == rev.encode(),
            "bound candidate",
        )
        self.folder.mkdir(mode=0o700)
        private_folder(self.folder)
        for path, data in source_files(rev):
            file = self.folder / path
            file.parent.mkdir(parents=True, exist_ok=True)
            with file.open("xb") as f:
                f.write(data)
            file.chmod(0o444)
        # Only the exact mounted children are accessible to the non-root containers.
        for directory in self.folder.rglob("*"):
            if directory.is_dir():
                directory.chmod(0o555)
        with (self.folder / "revision").open("x") as f:
            f.write(rev)

    def stage(self, *, create):
        if create:
            SNAPSHOTS.mkdir(mode=0o700, exist_ok=True)
        private_folder(SNAPSHOTS)
        if not self.folder.exists() and create:
            require(not resources(self.name), "foreign project")
            require(git("branch", "--show-current").strip() == b"dev/mac", "assigned branch")
            rev = git("rev-parse", "HEAD").decode().strip()
            self.write_release(rev)
        private_folder(self.folder)
        stamp = self.folder / "revision"
        require(stamp.is_file() and not stamp.is_symlink(), "complete deployment")
        rev = stamp.read_text()
        require(
            re.fullmatch("[0-9a-f]{40}", rev) and git("merge-base", "--is-ancestor", rev, "HEAD") == b"",
            "local immutable release",
        )
        expected = {stamp}
        for path, data in source_files(rev):
            file = self.folder / path
            require(
                file.resolve(strict=True) == file
                and file.is_file()
                and file.stat().st_uid == os.getuid()
                and file.stat().st_nlink == 1
                and not file.stat().st_mode & 0o222
                and file.read_bytes() == data,
                "immutable source",
            )
            expected.add(file)
        require(
            {f for f in self.folder.rglob("*") if f.is_file() or f.is_symlink()} == expected,
            "exact content",
        )
        return rev

    def compose(self, *args, **options):
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("COMPOSE_", "KESTREL_", "INFERENCE_"))
        }
        env.update(
            KESTREL_INTERACTIVE=self.name,
            KESTREL_INTERACTIVE_APP=str(self.folder / "app"),
            KESTREL_INTERACTIVE_WEB=str(self.folder / "web"),
            KESTREL_WEB_PORT=str(self.port),
            INFERENCE_MODE="interactive",
        )
        return docker(
            "compose",
            "-p",
            self.name,
            "--env-file",
            os.devnull,
            "-f",
            "compose.yaml",
            "-f",
            "compose.interactive.yaml",
            "--profile",
            "core",
            *args,
            env=env,
            **options,
        )

    def configuration(self):
        for filename, digest in [
            ("compose.yaml", COMPOSE_PIN),
            ("compose.interactive.yaml", EXTENSION_PIN),
        ]:
            f = ROOT / filename
            require(
                f.resolve() == f and hashlib.sha256(f.read_bytes()).hexdigest() == digest,
                "Compose integrity",
            )
        plan = json.loads(self.compose("config", "--format", "json").stdout)
        require(plan["name"] == self.name and plan["services"].keys() == ROLES.keys(), "dedicated core")
        require(plan["volumes"] == {k: {"name": self.name + "_" + k} for k in STORES}, "isolated stores")
        net = plan["networks"]["ingress"]
        require(
            list(plan["networks"]) == ["ingress"]
            and net["name"] == self.name + "_ingress"
            and net["driver"] == "bridge"
            and not net.get("external"),
            "isolated network",
        )
        for key, val in (
            ("host_binding_ipv4", "127.0.0.1"),
            ("enable_ip_masquerade", "false"),
            ("enable_icc", "false"),
        ):
            require(net["driver_opts"]["com.docker.network.bridge." + key] == val, "restricted gateway")
        for name, v in plan["services"].items():
            require(
                v["read_only"] is True
                and v["cap_drop"] == ["ALL"]
                and v["pull_policy"] == "never"
                and not any(v.get(k) for k in ("privileged", "devices", "secrets", "configs", "cap_add"))
                and v["image"] == "kestrel-local/" + ROLES[name] + ":0.3.0",
                "pinned service",
            )
            if name == "web":
                require(
                    v["ports"]
                    == [
                        {
                            "mode": "ingress",
                            "target": 3080,
                            "host_ip": "127.0.0.1",
                            "published": str(self.port),
                            "protocol": "tcp",
                        }
                    ],
                    "loopback only",
                )
            else:
                require(v["network_mode"] == "none" and not v.get("ports"), "offline backend")
            if ROLES[name] == "api":
                require(
                    v["environment"]
                    == {
                        "KESTREL_INTERACTIVE": self.name,
                        "INFERENCE_MODE": "interactive",
                        "KESTREL_ENVIRONMENT": "development",
                        "KESTREL_RUNTIME": "compose_synthetic",
                        "KESTREL_DATA_CLASS": "synthetic_only",
                    },
                    "no simulator or external service",
                )
            for item in v["volumes"]:
                if item["type"] == "bind":
                    label = "web" if name == "web" else "app"
                    require(
                        item["source"] == str(self.folder / label)
                        and item["target"] == MOUNTS[label]
                        and item["read_only"]
                        and not item["bind"]["create_host_path"],
                        "read-only bind",
                    )
                else:
                    require(item["type"] == "volume" and item["source"] in STORES, "dedicated volume")
        return plan

    def inspect(self, plan, approved):
        ids = docker(
            "ps", "-aq", "--no-trunc", "--filter", "label=com.docker.compose.project=" + self.name
        ).stdout.split()
        if not ids:
            return {}
        require(len(ids) == len(ROLES), "partial environment")
        found = {}
        for obj in json.loads(docker("inspect", *ids).stdout):
            cfg = obj["Config"]
            labels = cfg["Labels"]
            name = labels["com.docker.compose.service"]
            desc = plan["services"][name]
            limits = obj["HostConfig"]
            require(
                name in ROLES
                and name not in found
                and labels["com.docker.compose.project"] == self.name
                and obj["Image"] == approved[name]
                and obj["Name"] == "/" + self.name + "-" + name + "-1"
                and labels["com.docker.compose.project.working_dir"] == str(ROOT)
                and cfg["User"] == desc["user"]
                and cfg["User"] not in ("", "0", "root")
                and not limits["Privileged"]
                and limits["ReadonlyRootfs"]
                and limits["CapDrop"] == ["ALL"]
                and 0 < limits["PidsLimit"] <= 160
                and limits["Memory"] > 0
                and limits["LogConfig"]["Type"] == "local",
                "service changed",
            )
            mounts = set()
            for m in obj["Mounts"]:
                if m["Type"] == "tmpfs":
                    continue
                require(m["Type"] in ("bind", "volume"), "private mounts")
                if m["Type"] == "bind":
                    require(not m["RW"], "application is immutable")
                    mounts.add((m["Source"], m["Destination"]))
                else:
                    mounts.add((m["Name"], m["Destination"]))
            require(
                mounts
                == {
                    (m["source"] if m["type"] == "bind" else self.name + "_" + m["source"], m["target"])
                    for m in desc["volumes"]
                },
                "mount mismatch",
            )
            if name == "web":
                require(
                    set(obj["NetworkSettings"]["Networks"]) == {self.name + "_ingress"}
                    and limits["PortBindings"]
                    == {"3080/tcp": [{"HostIp": "127.0.0.1", "HostPort": str(self.port)}]},
                    "wrong listener",
                )
            else:
                require(
                    limits["NetworkMode"] == "none" and not limits["PortBindings"], "unexpected network"
                )
            state = obj["State"]
            if name == "migrate":
                require(state["Status"] == "exited" and state["ExitCode"] == 0, "migration")
                found[name] = "installed"
            else:
                require(
                    state["Running"]
                    and state["Health"]["Status"] == "healthy"
                    and not state["OOMKilled"],
                    "not healthy, no automatic replacement",
                )
                found[name] = obj["Id"]
        require(found.keys() == ROLES.keys(), "service inventory")
        return found

    def ensure(self, *, create=False):
        engine()
        rev = self.stage(create=create)
        plan = self.configuration()
        approved = images()
        known = self.inspect(plan, approved)
        if not known and create:
            baseline = host()
            safe(baseline, baseline)
            require(not resources(self.name), "existing project")
            volumes = set(docker("volume", "ls", "-q").stdout.decode().splitlines())
            require(
                not volumes.intersection(self.name + "_" + key for key in STORES), "existing volumes"
            )
            require(
                not docker("network", "ls", "-q", "--filter", "name=^" + self.name + "_ingress$").stdout,
                "existing network",
            )
            for k in ("api", "web", "control"):
                require(
                    docker(
                        "image", "inspect", "--format", "{{.Id}}", plan["services"][k]["image"]
                    ).stdout.strip()
                    == approved[k].encode(),
                    "cached ARM64 images",
                )
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", self.port))
            self.compose(
                "up", "-d", "--no-recreate", "--wait", "--no-build", "--pull", "never", timeout=170
            )
            known = self.inspect(plan, approved)
            safe(host(), baseline)
        require(known, "project inactive")
        with httpx.Client(base_url=self.origin, trust_env=False, timeout=5) as http:
            response = http.get("/readyz")
            require(
                response.status_code == 200
                and response.json() == {"ready": True, "synthetic": True, "inference": "interactive"},
                "database check",
            )
            require(http.get("/v1/threads").status_code == 401, "private history")
            require(http.post("/v1/interactive/status", json={}).status_code == 401, "private workspace")
        return rev, known

    def open(self):
        """Keep sign-in renewals on the existing operator socket and one private pipe."""
        require(self.name == HUMAN, "personal session only")
        import select
        import time
        from uuid import uuid4

        signed = session(self, "analyst")
        with (
            subprocess.Popen(
                ["node", "scripts/interactive.mjs", "--supervised"],
                cwd=ROOT / "apps/web",
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env={
                    k: v
                    for k, v in os.environ.items()
                    if k in {"PATH", "HOME", "TMPDIR", "LC_ALL", "LANG"}
                },
            ) as child,
            httpx.Client(base_url=self.origin, trust_env=False, timeout=6) as client,
        ):

            def inspect(key):
                reply = client.post(
                    "/v1/interactive/status",
                    json={},
                    headers={"Authorization": "Bearer " + key, "Idempotency-Key": str(uuid4())},
                )
                require(reply.status_code == 200, "current analyst authorization")
                return reply.json()

            fixed = None
            deadline = time.monotonic() + 21640
            previous = 0
            try:
                while True:
                    child.stdin.write(signed.encode("ascii") + b"\n")
                    child.stdin.flush()
                    require(
                        select.select([child.stdout], [], [], max(0, deadline - time.monotonic()))[0],
                        "browser cutoff",
                    )
                    command = child.stdout.readline(12)
                    if not command:
                        break
                    require(
                        command == b"renew\n" and time.monotonic() - previous >= 60,
                        "local renewal request",
                    )
                    previous = time.monotonic()
                    active = inspect(signed)
                    now = time.time()
                    interval = (
                        active.get("service_start"),
                        active.get("service_until"),
                        active.get("revision"),
                    )
                    require(
                        active["mode"] == "live"
                        and active["ready"]
                        and active.get("service_state") == "connected"
                        and interval[1] - interval[0] == 21600
                        and interval[0] <= now < active["expires"] < interval[1]
                        and active["expires"] - now <= 125
                        and fixed in (None, interval),
                        "live lease bound",
                    )
                    fixed = interval
                    fresh = session(self, "analyst")
                    latest = inspect(fresh)
                    require(
                        latest.get("service_state") == "connected"
                        and latest["ready"]
                        and fixed
                        == (latest["service_start"], latest["service_until"], latest["revision"])
                        and active["expires"] < latest["expires"] <= fixed[1],
                        "fresh verified sign-in",
                    )
                    signed = fresh
                child.stdin.close()
                require(child.wait(timeout=10) == 0, "private analyst window")
            finally:
                signed = ""
                if child.poll() is None:
                    child.terminate()
                    child.wait(timeout=10)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for name in ("open", "status", "start"):
        group.add_argument("--" + name, action="store_true")
    args = parser.parse_args()
    app = Project()
    rev, _ = app.ensure(create=args.start)
    print("Local interactive application", app.origin + "/", "build", rev[:8], flush=True)
    print("Live inference requires a separate active, verified operator.", flush=True)
    if args.open:
        app.open()


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001 - private launch state stays local.
        raise SystemExit("Interactive launch held. Existing projects preserved.") from None
