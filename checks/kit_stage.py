"""K12 Mac connected staging. Explicit command, pinned project dependencies only."""

import argparse
import base64
import hashlib
import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import tomllib
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from email.parser import BytesParser, Parser
from pathlib import Path
from urllib.parse import urlsplit

from packaging.requirements import Requirement
from packaging.tags import parse_tag, sys_tags
from packaging.utils import canonicalize_name, parse_wheel_filename
from packaging.version import Version

ROOT = Path(__file__).resolve().parents[1]
PG = "postgresql-17.12.tar.bz2"
PG_HASH = "9cf136a703d8ee2f83465c43be4e9e8e7930c82b0bfba13be7e2537be769ac55"


def digest(path, algorithm="sha256"):
    with path.open("rb") as file:
        return hashlib.file_digest(file, algorithm).hexdigest()


def item(folder, path, name, version, origin, license_name):
    if not license_name or not version:
        raise ValueError("license or version missing for " + name)
    return {
        "path": path.relative_to(folder).as_posix(),
        "sha256": digest(path),
        "size": path.stat().st_size,
        "name": name,
        "version": version,
        "origin": origin,
        "license": license_name,
        "owner": "Mac OPS",
    }


def active_packages(packages, exported):
    """Require a complete lock projection before evaluating target platform markers."""
    available = {}
    for pkg in packages:
        name = canonicalize_name(pkg["name"])
        if name == "kestrel-analytics" and pkg.get("source") == {"virtual": "."}:
            continue
        key = name, pkg["version"]
        if key in available:
            raise ValueError("ambiguous package " + name)
        available[key] = pkg
    selected = []
    for line in exported.splitlines():
        req = Requirement(line)
        if req.url or len(req.specifier) != 1:
            raise ValueError("exact pins required")
        version = next(iter(req.specifier))
        if version.operator != "==" or "*" in version.version:
            raise ValueError("exact pins required")
        key = canonicalize_name(req.name), version.version
        pkg = available.pop(key, None)
        if pkg is None:
            raise ValueError("export differs from lock")
        if req.marker is None or req.marker.evaluate():
            selected.append(pkg)
    if available or not selected:
        raise ValueError("incomplete dependency export")
    return selected


def select_wheel(pkg, metadata, supported):
    # Use standard WHEEL tags, including compressed universal filenames. A cache
    # directory may contain hashed keys or multiple builds of the same package.
    installed = set()
    for value in Parser().parsestr(metadata or "").get_all("Tag", []):
        installed.update(parse_tag(value))
    candidates = []
    for w in pkg["wheels"]:
        parts = urlsplit(w["url"])
        filename = Path(parts.path).name
        if (
            parts.scheme != "https"
            or parts.netloc != "files.pythonhosted.org"
            or parts.query
            or parts.fragment
            or not filename.endswith(".whl")
        ):
            raise ValueError("unexpected origin")
        name, version, _, tags = parse_wheel_filename(filename)
        if name != pkg["name"] or version != Version(pkg["version"]):
            raise ValueError("wheel identity mismatch")
        if tags & installed & supported:
            candidates.append((w, filename))
    if len(candidates) != 1:
        raise ValueError("select exactly one installed wheel for " + pkg["name"])
    return candidates[0]


def wheels(folder, fetch):
    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    exported = subprocess.check_output(
        [
            "uv",
            "export",
            "--locked",
            "--offline",
            "--no-header",
            "--no-annotate",
            "--no-hashes",
            "--no-emit-project",
        ],
        cwd=ROOT,
        text=True,
    )
    packages = active_packages(lock["package"], exported)
    supported = set(sys_tags())

    def stage(pkg):
        name = pkg["name"]
        if not re.fullmatch(r"[a-z0-9-]+", name):
            raise ValueError("bad package")
        dist = importlib.metadata.distribution(name)
        if dist.version != pkg["version"]:
            raise ValueError("wrong installed version for " + name)
        w, filename = select_wheel(pkg, dist.read_text("WHEEL"), supported)
        target = folder / "wheels" / filename
        if not target.is_file() and fetch:
            if not 0 < w["size"] <= 32 * 1024 * 1024:
                raise ValueError("size outside staging limit")
            with urllib.request.urlopen(w["url"], timeout=30) as src:
                data = src.read(w["size"] + 1)
                if len(data) != w["size"] or "sha256:" + hashlib.sha256(data).hexdigest() != w["hash"]:
                    raise ValueError("wheel mismatch")
                with target.open("xb") as out:
                    out.write(data)
        if "sha256:" + digest(target) != w["hash"]:
            raise ValueError("wrong wheel for " + name)
        with zipfile.ZipFile(target) as wheel:
            headers = BytesParser().parsebytes(
                wheel.read(next(p for p in wheel.namelist() if p.endswith(".dist-info/METADATA")))
            )
            if canonicalize_name(headers["Name"]) != name or Version(headers["Version"]) != Version(
                dist.version
            ):
                raise ValueError("wrong wheel metadata for " + name)
            license_name = (
                headers.get("License-Expression")
                or headers.get("License")
                or next(
                    (
                        s.split(" :: ")[-1]
                        for s in headers.get_all("Classifier", [])
                        if s.startswith("License ::")
                    ),
                    None,
                )
            )
        return item(folder, target, name, dist.version, w["url"], license_name)

    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(stage, packages))


def stage(folder, fetch=False):
    for sub in ("wheels", "web", "postgres"):
        (folder / sub).mkdir(parents=True, exist_ok=True)
    if (folder / "manifest.json").exists():
        raise FileExistsError("Use a new directory for each refresh")
    records = wheels(folder, fetch)
    lock = json.loads((ROOT / "apps/web/package-lock.json").read_text())
    for key, pkg in lock["packages"].items():
        if not key:
            continue
        if (
            not re.fullmatch(r"(?:node_modules/(?:@[a-z0-9_.-]+/)?[a-zA-Z0-9_.-]+/?)+", key)
            or ".." in key
        ):
            raise ValueError("bad web package")
        installed = ROOT / "apps/web" / key / "package.json"
        if not installed.is_file():
            if pkg.get("optional"):
                continue
            raise FileNotFoundError(key)
        meta = json.loads(installed.read_text())
        if pkg["version"] != meta["version"] or not pkg["resolved"].startswith(
            "https://registry.npmjs.org/"
        ):
            raise ValueError("unexpected web source")
        algorithm, b64 = pkg["integrity"].split("-", 1)
        if algorithm != "sha512":
            raise ValueError("expected SHA512")
        h = base64.b64decode(b64, validate=True).hex()
        source = Path.home() / ".npm/_cacache/content-v2/sha512" / h[:2] / h[2:4] / h[4:]
        target = folder / "web" / (h + ".tgz")
        if not target.exists():
            shutil.copyfile(source, target)
        if digest(target, "sha512") != h:
            raise ValueError("web archive mismatch")
        records.append(
            item(folder, target, meta["name"], pkg["version"], pkg["resolved"], pkg["license"])
        )
    pg = folder / "postgres" / PG
    if not pg.exists():
        shutil.copyfile(ROOT / ".private/pg-build" / PG, pg)
    if digest(pg) != PG_HASH:
        raise ValueError("PostgreSQL source mismatch")
    records.append(
        item(
            folder,
            pg,
            "PostgreSQL",
            "17.12",
            "https://ftp.postgresql.org/pub/source/v17.12/" + PG,
            "PostgreSQL",
        )
    )
    manifest = {
        "schema": 1,
        "host": "macos-arm64",
        "scope": "synthetic_only",
        "artifacts": records,
        "locks": {
            k: digest(ROOT / k)
            for k in ("uv.lock", "pyproject.toml", "apps/web/package-lock.json", "apps/web/package.json")
        },
    }
    with (folder / "manifest.json").open("x") as out:
        json.dump(manifest, out, indent=2)
    print(len(records), "records. Pin this manifest separately:", digest(folder / "manifest.json"))


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch-locked-wheels", action="store_true")
    parser.add_argument("kit")
    args = parser.parse_args()
    if not re.fullmatch("[a-z][a-z0-9-]{1,60}", args.kit):
        parser.error("kit name")
    stage(ROOT / ".private" / args.kit, args.fetch_locked_wheels)
