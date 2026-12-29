"""Only freshly allocated, labelled QA resources are removed by these tests."""

import json
import os
import re
import socket
import subprocess
from contextlib import contextmanager
from pathlib import Path
from secrets import token_hex

ROOT = Path(__file__).resolve().parents[2]


def loopback():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return str(sock.getsockname()[1])


def docker(*args, stdin=None, timeout=120, check=True, env=None):
    result = subprocess.run(
        ["docker", *args],
        cwd=ROOT,
        check=False,
        input=stdin,
        env=env or None,
        timeout=timeout,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if check and result.returncode:
        # Never echo opaque process output, tokens or launch parameters in test logs.
        raise RuntimeError(f"Docker operation failed ({result.returncode})")
    return result


def resources(project):
    return [
        s
        for s in docker("volume", "ls", "-q", "--filter", f"label=com.docker.compose.project={project}")
        .stdout.decode()
        .splitlines()
        if s
    ]


class Trial:
    def __init__(self, overlays=(), **env):
        self.name = "kestrel-qa-" + token_hex(8)
        self.files = ["compose.yaml", *overlays]
        self.env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("COMPOSE_", "KESTREL_", "INFERENCE_"))
        }
        self.env.update(env)
        self.volumes = set()

    def compose(self, *args, **kwargs):
        flags = ["-p", self.name, "--env-file", os.devnull]
        for name in self.files:
            flags.extend(("-f", name))
        return docker("compose", *flags, "--profile", "*", *args, env=self.env, **kwargs)

    def check_empty(self):
        if resources(self.name):
            raise RuntimeError("Existing QA project")
        config = json.loads(self.compose("config", "--format", "json").stdout)
        for key, item in config["volumes"].items():
            name = item["name"]
            if (
                item.get("external")
                or name != self.name + "_" + key
                or not docker("volume", "inspect", name, check=False).returncode
            ):
                raise RuntimeError("A named volume would be reused")
            self.volumes.add(name)

    def remove(self):
        if not re.fullmatch("kestrel-qa-[0-9a-f]{16}", self.name):
            raise RuntimeError("Not a generated QA project")
        self.compose("down", "--timeout", "20")
        for name in resources(self.name):
            (record,) = json.loads(docker("volume", "inspect", name).stdout)
            labels = record.get("Labels") or {}
            if (
                name not in self.volumes
                or labels.get("com.docker.compose.project") != self.name
                or self.name + "_" + labels.get("com.docker.compose.volume", "") != name
            ):
                raise RuntimeError("Unexpected QA volume. Preserved for review")
            docker("volume", "rm", name)


@contextmanager
def disposable(*overlays, **env):
    trial = Trial(overlays, **env)
    trial.check_empty()
    try:
        yield trial
    finally:
        trial.remove()
