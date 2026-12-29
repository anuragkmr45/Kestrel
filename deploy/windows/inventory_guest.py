"""Extract package identities and notice hashes from an offline Linux image, without importing its application."""
from hashlib import file_digest
from importlib import metadata
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys


def notice(path):
    if path.is_file() and path.stat().st_size <= 16 * 2**20:
        with path.open("rb") as source:
            return file_digest(source, "sha256").hexdigest()
    return None


def license_id(info):
    # Keep long texts, paths, project contact details and URLs inside the original immutable distribution.
    def compact(value):
        return value and re.fullmatch(r"[A-Za-z0-9][a-zA-Z0-9 .,+()/\-]{0,95}", value) and value != "UNKNOWN"

    for field in ("License-Expression", "License"):
        value = (info.get(field) or "").strip()
        if compact(value):
            return value
    options = [row.split(" :: ")[-1] for row in info.get_all("Classifier", ()) if row.startswith("License :: ")]
    return next((value for value in options if compact(value) and value != "OSI Approved"), "review")


def distribution(dist):
    rows = []
    for rel in dist.files or ():
        if ".." in rel.parts or Path(rel).is_absolute() or not rel.name.lower().startswith(
                ("license", "copying", "notice", "copyright", "licence")):
            continue
        item = Path(dist.locate_file(rel))
        if item.resolve().is_relative_to(Path(dist.locate_file("")).resolve()):
            digest = notice(item)
            if digest:
                rows.append(digest)
    return dict(name=dist.name, version=dist.version, license=license_id(dist.metadata), notices=sorted(rows))


def system_packages():
    result = subprocess.run(["dpkg-query", "-W", r"-f=${db:Status-Status}\t${Package}\t${Version}\t${Architecture}\n"],
                            capture_output=True, check=True, timeout=20)
    for line in result.stdout.decode().splitlines():
        status, name, version, arch = line.split("\t")
        if status == "installed":
            path = Path("/usr/share/doc") / name / "copyright"
            yield dict(name=name, version=version, arch=arch, copyright=notice(path))


def extract():
    if (sys.platform != "linux" or platform.machine() != "x86_64" or os.geteuid() != 65534
            or {p.name for p in Path("/sys/class/net").iterdir()} != {"lo"}
            or not os.statvfs("/").f_flag & os.ST_RDONLY
            or any(Path(p).exists() for p in ("/dev/dxg", "/dev/nvidia0", "/var/run/docker.sock", "/models/selected"))):
        raise ValueError("guest_environment")
    release = platform.freedesktop_os_release()
    check = subprocess.run([sys.executable, "-I", "-B", "-m", "pip", "check"],
                           timeout=30, capture_output=True)
    return dict(os=release["ID"], release=release["VERSION_ID"], python=platform.python_version(),
                system=sorted(system_packages(), key=lambda p: (p["name"], p["arch"])),
                packages=sorted(map(distribution, metadata.distributions()), key=lambda p: json.dumps(p, sort_keys=True)),
                pip_exit=check.returncode, pip_output=sorted(check.stdout.decode().splitlines()))


if __name__ == "__main__":
    print(json.dumps(extract(), sort_keys=True, separators=(",", ":")))
