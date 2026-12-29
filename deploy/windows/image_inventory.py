"""R05 image bill of materials for internal review. Use installed Linux AMD64 images without network access."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess

from . import checks_image as kit, gpu_kit, offline_checks as cpu, runtime_probe
from .gpu_kit import require

SCRIPT = kit.HERE / "inventory_guest.py"
LOCK = {
    "base": (cpu.BASE, "6fcab1d181dff8b9ffd3b8c80dc79adf52c94cc80520ad537411fe9cb35e001f"),
    "checks": (cpu.CHECKS, "6199b791db917901fe027cad7cb9d9e709868f150d689902a4faafa08a6ed37c"),
    "runtime": (gpu_kit.DIGEST, "09f1c623ca0194e72058343dd8769c4d81c95dfabe8db01c9d66d71b6e16b106"),
}


def filename(label):
    return Path("inventory") / (label + "-" + LOCK[label][1][:16] + ".json")


def command(label):
    return ["docker", "run", *kit.LIMITS, "--platform=linux/amd64", "--network=none", "--memory-swap=768m",
            "--log-driver=none", "--env=HOME=/tmp", "--env=PIP_NO_INDEX=1", "--env=PIP_DISABLE_PIP_VERSION_CHECK=1",
            kit.mount(SCRIPT, "/inventory.py"), "--entrypoint=python3", LOCK[label][0], "-I", "-B", "/inventory.py"]


def summarize(label, payload):
    require(label in LOCK and 0 < len(payload) < 2**20 and sha256(payload).hexdigest() == LOCK[label][1],
            "inventory_drift")
    content = gpu_kit.parse(payload)
    expected = (1, sorted(runtime_probe.PIP_FINDINGS)) if label == "runtime" else (0, ["No broken requirements found."])
    require((content["pip_exit"], content["pip_output"]) == expected, "unexpected_dependency_result")
    packages, system = content["packages"], content["system"]
    return dict(image=LOCK[label][0], sha256=LOCK[label][1], python=content["python"], os=content["os"],
                os_version=content["release"], system=len(system), system_notices=sum(bool(p["copyright"]) for p in system),
                distributions=len(packages), unique_names=len({re.sub("[-_.]+", "-", p["name"].lower()) for p in packages}),
                python_notices=sum(len(p["notices"]) for p in packages), pip_exit=content["pip_exit"],
                license_review=sum(p["license"] == "review" for p in packages))


def verify(root, label):
    path = cpu.store_root(root) / filename(label)
    gpu_kit.regular(path)
    require(0 < path.stat().st_size < 2**20, "inventory_size")
    return summarize(label, path.read_bytes())


def collect(root):
    cpu.require_engine()
    gpu_kit.inspect_local()
    gpu_kit.regular(SCRIPT)
    folder = cpu.store_root(root) / "inventory"
    folder.mkdir(exist_ok=True)
    cpu.store_root(folder)
    result = {}
    for label in LOCK:
        guest = subprocess.run(command(label), check=True, capture_output=True, timeout=75)
        payload = guest.stdout.removesuffix(b"\n")
        summarize(label, payload)
        dest = root / filename(label)
        if not dest.exists():
            with dest.open("xb") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
        result[label] = verify(root, label)
    return result


if __name__ == "__main__":
    try:
        print(json.dumps(collect(Path(os.environ["LOCALAPPDATA"]) / "Kestrel/development"), sort_keys=True))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        raise SystemExit("Image inventory held. Check local image identities and retained notice pins.") from None
