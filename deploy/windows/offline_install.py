"""Private K12 entry point inside the isolated, pinned Linux Python base only."""
import hashlib
from importlib import metadata, util
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys


def require(ok, code):
    if not ok:
        raise ValueError(code)


def checked(path, digest):
    require(path.is_file() and path.resolve() == path.absolute(), "unsafe_file")
    with path.open("rb") as f:
        require(hashlib.file_digest(f, "sha256").hexdigest() == digest, "receipt_mismatch")


def verify_receipt(media, digest):
    require(re.fullmatch("[a-f0-9]{64}", digest), "bad_digest")
    manifest = media / ("kestrel-cpu-" + digest[:16] + ".json")
    checked(manifest, digest)
    contents = json.loads(manifest.read_bytes())
    require(contents["format"] == 1 and contents["component"] == "cpu", "wrong_component")
    paths = {manifest}
    for row in contents["files"]:
        name = row["path"]
        require(re.fullmatch(r"(checks/wheels/[a-zA-Z0-9.+_-]+\.whl|images/[a-z0-9-]+\.tar)", name),
                "unexpected_path")
        file = media / name
        require(file not in paths and file.stat().st_size == row["bytes"], "bad_member")
        checked(file, row["sha256"])
        paths.add(file)
    require({f for f in media.rglob("*") if not f.is_dir()} == paths, "unexpected_file")


def rebuild(digest, lock_digest):
    target, lock = Path("/install"), Path("/work/deploy/windows/checks.lock")
    require(sys.platform == "linux" and sys.version_info[:3] == (3, 12, 16)
            and os.getuid() == 65534 and sys.flags.isolated and not sys.flags.optimize, "wrong_runtime")
    require({name for _, name in socket.if_nameindex()} == {"lo"}, "unexpected_network")
    require(target.is_mount() and not any(target.iterdir()) and util.find_spec("rpds") is None
            and util.find_spec("jsonschema") is None, "warm_environment")
    verify_receipt(Path("/media"), digest)
    checked(lock, lock_digest)
    print("PASS transferred media, loopback only, clean install target", flush=True)
    subprocess.run([sys.executable, "-I", "-B", "-m", "pip", "--isolated", "--disable-pip-version-check",
                    "install", "--quiet", "--no-index", "--no-cache-dir", "--only-binary=:all:",
                    "--require-hashes", "--no-compile", "--find-links=/media/checks/wheels",
                    "--target=/install", "-r", str(lock)], check=True, timeout=90)
    def normalize(name):
        return re.sub("[-_.]+", "-", name.lower())

    expected = {(normalize(name.split("[")[0]), version)
                for line in lock.read_text("ascii").splitlines() if not line.startswith("#")
                for name, version in [line.split()[0].split("==")]}
    installed = [(normalize(p.name), p.version) for p in metadata.distributions(path=[str(target)])]
    require(set(installed) == expected and len(installed) == len(expected) == 32, "dependency_drift")
    env = {"PATH": os.defpath, "PYTHONPATH": str(target), "PYTHONUTF8": "1",
           "PIP_NO_INDEX": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_NO_CACHE_DIR": "1"}
    for args in (("-m", "pip", "check"),
                 ("-c", "import rpds, jsonschema, yaml, pydantic_core, openapi_spec_validator"),
                 ("checks/verify.py",), ("checks/capacity.py", "--self-test")):
        subprocess.run([sys.executable, "-s", "-B", *args], check=True, env=env, timeout=45)
    print("PASS clean CPython 3.12.16 install of all 32 pinned distributions")


if __name__ == "__main__":
    try:
        rebuild(*sys.argv[1:])
    except (KeyError, OSError, TypeError, ValueError, subprocess.SubprocessError) as exc:
        code = str(exc) if type(exc) is ValueError and re.fullmatch("[a-z_]+", str(exc)) else type(exc).__name__
        sys.exit("Isolated install stopped " + code)
