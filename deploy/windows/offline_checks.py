"""K12 CPU transfer and clean dependency rebuild. No pulls, builds or engine imports."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory

from . import checks_image as kit

PLATFORM = "linux/amd64"
INPUTS = ("checks/verify.py", "checks/capacity.py", "checks/plan60.py", "db/001_core.sql",
          "contracts/*.json", "contracts/openapi.yaml", "diagrams/Dependencies.mmd",
          "planning/Backlog.csv", "planning/Kestrel-Task-Tracker-Integrated.xlsx",
          "planning/Agent-briefs.md", "examples/agent.json", "examples/api/cohort*",
          "examples/capacity.json", "deploy/windows/checks.lock", "deploy/windows/offline_install.py")
LOCK_SHA = "85a47d15f2615c13de5139f7a8365ecaef53bcf1b85d91fceee5a1daf0df9e9b"
BASE = "sha256:139b4d7d7a59d354cc889099e972f4b3e1652b71ee03209024e74c76660d8ac7"
CHECKS = "sha256:b1429278767902c987071e25c4b44b9cb3ba8fe0e61ef40170928614cbece6d6"
IMAGES = (
    ("python-312-139b4d7d7a59d354.tar", BASE, 45293056,
     "bb1241188cc008ee90eb5365fd3dfb938eb44710844eca8794c7c42b6ebbb13b",
     "3.12.16-slim-bookworm", "docker.io/library/python@" + BASE,
     "PSF-2.0 and Debian package notices in image"),
    ("kestrel-checks-9a87684126608d22.tar", CHECKS, 52494336,
     "a101f0991a60652f58412520b8905e5c6ca37b0ddcb5c90f312262706617391c",
     "9a87684126608d22", "deploy/windows/Dockerfile.checks",
     "Base image and checks.lock notices retained"),
)


def require(ok, code):
    if not ok:
        raise ValueError(code)


def checked_file(path, digest, label, size=None):
    require(path.is_file(), "missing_" + label)
    require(path.resolve() == path.absolute() and path.stat().st_nlink == 1, "unsafe_" + label)
    n = path.stat().st_size
    require((n == size if size is not None else 0 < n <= 32 * 1024**2)
            and kit.hash_file(path) == digest, "modified_" + label)
    return n


def store_root(root):
    path = root.absolute()
    if os.name == "nt":
        require(bool(re.fullmatch("[A-Za-z]:", path.drive)), "local_drive_required")
        from ctypes import windll
        require(windll.kernel32.GetDriveTypeW(path.anchor) in (2, 3, 6), "local_drive_required")
    require(path.resolve(strict=True) == path and path.is_dir() and not path.is_relative_to(kit.ROOT),
            "use_external_store")
    return path


def wheel_metadata():
    checked_file(kit.LOCK, LOCK_SHA, "lock")
    pins = kit.wheel_pins()
    lines = kit.LOCK.read_text(encoding="ascii").splitlines()
    result = {}
    for i, line in enumerate(lines):
        if line.startswith("#"):
            continue
        marker, license_id, name = lines[i - 1].split()
        dependency, version = line.split()[0].split("==")
        package = dependency.split("[")[0].lower().replace("-", "_")
        require(marker == "#" and name in pins and name.startswith(package + "-" + version + "-")
                and name not in result and re.fullmatch("[A-Za-z0-9.-]+", license_id), "bad_lock_entry")
        result[name] = (pins[name], package, version, license_id)
    require(result.keys() == pins.keys() and len(pins) == 32, "incomplete_lock")
    return result


def inventory(root):
    """Use only pinned names. Unrelated GPU media in the parent store stays outside the transfer."""
    root = store_root(root)
    require(kit.BASE == IMAGES[0][5] and kit.IMAGE == "kestrel-checks:" + IMAGES[1][4], "recipe_drift")
    wheels = wheel_metadata()
    rows = []
    labels = {"owner": "Codex (GPU)", "platform": PLATFORM}
    for name, (digest, package, version, license_id) in sorted(wheels.items()):
        path = "checks/wheels/" + name
        size = checked_file(root / path, digest, "wheel_" + package)
        rows.append(labels | {"path": path, "sha256": digest, "bytes": size, "version": version,
                              "license": license_id, "origin": "https://pypi.org/simple/" + package.replace("_", "-") + "/"})
    require({p.name for p in (root / "checks/wheels").iterdir()} == wheels.keys(), "unexpected_wheel")
    for name, pin, size, digest, version, origin, license_id in IMAGES:
        path = "images/" + name
        checked_file(root / path, digest, "archive", size)
        # Only parse already hash-verified archives. Never extract members or load a tag.
        with tarfile.open(root / path, mode="r:") as archive:
            entry = archive.getmember("index.json")
            require(entry.isfile() and 0 < entry.size <= 65536, "bad_index")
            descriptor, = json.load(archive.extractfile(entry))["manifests"]
            require(descriptor["digest"] == pin, "wrong_image")
        rows.append(labels | {"path": path, "sha256": digest, "bytes": size, "version": version,
                              "license": license_id, "origin": origin, "image": pin})
    return rows


def encode(rows):
    manifest = {"format": 1, "component": "cpu", "files": rows}
    return (json.dumps(manifest, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii")


def save(root, payload):
    digest = hashlib.sha256(payload).hexdigest()
    path = root / ("kestrel-cpu-" + digest[:16] + ".json")
    if path.exists():
        checked_file(path, digest, "manifest", len(payload))
    else:
        with path.open("xb") as output:
            output.write(payload)
    return digest


def transfer(source, destination, rows):
    """Copy pinned members exclusively into a new disposable tree and exercise two failure cases."""
    destination.mkdir()
    omitted, = [r for r in rows if r["path"].startswith("checks/wheels/rpds_py-")]
    for row in rows:
        target = destination / row["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        if row != omitted:
            with (source / row["path"]).open("rb") as src, target.open("xb") as dst:
                shutil.copyfileobj(src, dst, length=1024**2)
    probe = destination / omitted["path"]
    for fault in ("missing", "modified"):
        if fault == "modified":
            with probe.open("xb") as f:
                f.write(b"invalid wheel")
        try:
            inventory(destination)
        except ValueError as exc:
            if str(exc) != fault + "_wheel_rpds_py":
                raise
            print("PASS rejected", str(exc), "before install", flush=True)
        else:
            raise ValueError("negative_case_accepted")
    # Only the disposable invalid file is replaced. Never open the source for writing.
    probe.unlink()
    with (source / omitted["path"]).open("rb") as src, probe.open("xb") as dst:
        shutil.copyfileobj(src, dst)
    require(inventory(destination) == rows, "transfer_mismatch")
    return save(destination, encode(rows))


def require_engine():
    kit.require_local()
    for pin in (BASE, CHECKS):
        info, = json.loads(kit.docker("image", "inspect", pin, capture=True, timeout=15))
        require(info["Os"] + "/" + info["Architecture"] == PLATFORM
                and info["Descriptor"]["digest"] == pin and info["Id"] == pin, "local_image_drift")


def run_checks(media, work, digest):
    require_engine()
    kit.copy_inputs(work, INPUTS)
    checked_file(work / "deploy/windows/checks.lock", LOCK_SHA, "lock")
    guard = [*kit.LIMITS, "--network=none", "--workdir=/work", kit.mount(work, "/work")]
    kit.docker("run", *guard, kit.mount(media, "/media"),
               "--tmpfs=/install:rw,nosuid,nodev,exec,size=192m,mode=1777",
               BASE, "python", "-I", "-B", "deploy/windows/offline_install.py", digest, LOCK_SHA)
    kit.docker("run", *guard, CHECKS, "python", "-B", "checks/verify.py")


def rehearse(root, rows):
    with TemporaryDirectory(prefix="kestrel-cpu-") as tmp:
        workspace = store_root(Path(tmp))
        media = workspace / "media"
        digest = transfer(root, media, rows)
        run_checks(media, workspace / "work", digest)
    return digest


def verify(root, digest):
    require(re.fullmatch("[a-f0-9]{64}", digest), "trusted_digest_required")
    path = root / ("kestrel-cpu-" + digest[:16] + ".json")
    checked_file(path, digest, "manifest")
    rows = inventory(root)
    require(path.read_bytes() == encode(rows), "manifest_mismatch")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("inventory", "rehearse", "verify"))
    parser.add_argument("--store", type=Path)
    parser.add_argument("--trusted-sha256", help="Independently reviewed CPU manifest digest for verify")
    args = parser.parse_args()
    root = store_root(args.store or Path(os.environ["LOCALAPPDATA"]) / "Kestrel/development")
    if args.action == "verify":
        digest = args.trusted_sha256 or ""
        rows = verify(root, digest)
    else:
        require(not args.trusted_sha256, "unexpected_digest")
        rows = inventory(root)
        digest = save(root, encode(rows)) if args.action == "inventory" else rehearse(root, rows)
    print("PASS cpu", args.action, len(rows), "files", sum(r["bytes"] for r in rows), "bytes", digest)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, IndexError, TypeError, ValueError, tarfile.TarError, subprocess.SubprocessError) as e:
        label = str(e) if type(e) is ValueError and re.fullmatch("[a-z0-9_]+", str(e)) else type(e).__name__
        sys.exit("CPU kit stopped " + label)
