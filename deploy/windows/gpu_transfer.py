"""Rehearse verified GPU media transfer using an offline, CPU-only Python receiver."""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

from . import checks_image as engine, gpu_kit as kit, offline_checks, stage_model
from .gpu_kit import require

MODULES = tuple("deploy/windows/" + name for name in (
    "gpu_kit.py", "checks_image.py", "stage_model.py", "readiness.py",
    "runtime.json", "Dockerfile.checks", "checks.lock", "qwen4b.files.json",
))


def paths(component, digest):
    require(component in ("vllm", "4b") and re.fullmatch("[a-f0-9]{64}", digest), "bad_transfer_pin")
    if component == "4b":
        files = [Path("models") / stage_model.PIN["revision"] / name for name in stage_model.expected_files()]
    else:
        files = [Path("images") / kit.ARCHIVE]
    return [Path("kestrel-" + component + "-" + digest[:16] + ".json"), *files]


def copy_media(root, dest, members):
    """Only copy files selected by the trusted checkout. Never follow instructions inside the manifest."""
    require(not dest.exists() and dest.resolve() == dest.absolute(), "fresh_destination")
    total = 0
    for name in members:
        require(not name.is_absolute() and ".." not in name.parts, "bad_member")
        kit.regular(root / name)
        total += (root / name).stat().st_size
    require(shutil.disk_usage(dest.parent).free >= total + 40 * kit.GIB, "transfer_space")
    dest.mkdir()
    for name in members:
        target = dest / name
        target.parent.mkdir(exist_ok=True, parents=True)
        with (root / name).open("rb") as source, target.open("xb") as output:
            shutil.copyfileobj(source, output, length=1024**2)
    return total


def reject_alteration(dest, component, digest, member):
    """Flip one byte of a fresh, disposable copy. Restore that byte even if verification fails."""
    file = dest / member
    kit.regular(file)
    with file.open("r+b") as copy:
        original = copy.read(1)
        require(len(original) == 1, "empty_file")
        try:
            copy.seek(0)
            copy.write(bytes([original[0] ^ 1]))
            copy.flush()
            try:
                kit.verify(dest, component, digest)
            except ValueError as error:
                expected = "archive_mismatch" if component == "vllm" else "digest_mismatch"
                require(str(error) == expected, "unexpected_rejection")
            else:
                raise ValueError("tampering_accepted")
        finally:
            copy.seek(0)
            copy.write(original)


def receive(root, component, digest):
    root = offline_checks.store_root(root)
    members = paths(component, digest)
    kit.verify(root, component, digest)
    engine.require_local()
    with tempfile.TemporaryDirectory(prefix="kestrel-gpu-copy-", dir=root) as scratch:
        transfer = Path(scratch) / "media"
        work = Path(scratch) / "work"
        count = copy_media(root, transfer, members)
        # The snapshot negative uses a small indexed file. No downloaded tensor is altered.
        probe = members[1] if component == "vllm" else next(p for p in members if p.name == "config.json")
        reject_alteration(transfer, component, digest, probe)
        engine.copy_inputs(work, MODULES)
        # Only trusted receiver code and a read-only data mount. No GPU, daemon, secrets or network.
        engine.docker("run", *engine.LIMITS, "--network=none", "--workdir=/work",
                      engine.mount(transfer, "/media"), engine.mount(work, "/work"), engine.BASE,
                      "python", "-B", "-m", "deploy.windows.gpu_kit", "verify", component,
                      "--trusted-sha256", digest, "--store", "/media", timeout=1800)
    return count


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("component", choices=("vllm", "4b"))
    cli.add_argument("--trusted-sha256", required=True)
    cli.add_argument("--store", type=Path)
    opt = cli.parse_args()
    try:
        source = opt.store or Path(os.environ["LOCALAPPDATA"]) / "Kestrel/development"
        size = receive(source, opt.component, opt.trusted_sha256)
        print("PASS altered copy rejected, restored copy verified offline", size, "bytes including manifest")
    except (ValueError, OSError, TypeError, KeyError, IndexError, subprocess.SubprocessError, tarfile.TarError) as exc:
        code = str(exc) if type(exc) is ValueError and re.fullmatch("[a-z0-9_]+", str(exc)) else type(exc).__name__
        sys.exit("GPU transfer stopped: " + code)
