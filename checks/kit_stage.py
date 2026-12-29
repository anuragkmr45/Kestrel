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
from pathlib import Path
from urllib.parse import urlsplit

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


def wheels(folder, fetch):
    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    cache = Path(subprocess.check_output(["uv", "cache", "dir"], text=True).strip()) / "wheels-v5/pypi"

    def stage(pkg):
        name = pkg["name"]
        if not re.fullmatch(r"[a-z0-9-]+", name):
            raise ValueError("bad package")
        dist = importlib.metadata.distribution(name)
        if dist.version != pkg["version"]:
            raise ValueError("wrong installed version for " + name)
        candidates = []
        for w in pkg["wheels"]:
            parts = urlsplit(w["url"])
            filename = Path(parts.path).name
            if (
                parts.scheme != "https"
                or parts.netloc != "files.pythonhosted.org"
                or parts.query
                or not filename.endswith(".whl")
            ):
                raise ValueError("unexpected origin")
            tag = filename.split("-", 1)[1][:-4]
            if (cache / name / tag).is_symlink() and (
                "-any" in tag or "arm64" in tag or "universal2" in tag
            ):
                candidates.append((w, filename))
        if len(candidates) != 1:
            raise ValueError("select exactly one cached wheel for " + name)
        w, filename = candidates[0]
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
            from email.parser import BytesParser

            headers = BytesParser().parsebytes(
                wheel.read(next(p for p in wheel.namelist() if p.endswith(".dist-info/METADATA")))
            )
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
        return list(pool.map(stage, [p for p in lock["package"] if p["name"] != "kestrel-analytics"]))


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
