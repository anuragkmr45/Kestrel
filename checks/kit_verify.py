"""Verify a Mac pilot kit against an independently retained manifest digest."""

import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCKS = {"uv.lock", "pyproject.toml", "apps/web/package-lock.json", "apps/web/package.json"}


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def verify(folder, pin, root=ROOT):
    manifest = folder / "manifest.json"
    if folder.is_symlink() or manifest.is_symlink() or manifest.stat().st_size > 2_000_000:
        raise ValueError("invalid kit root")
    raw = manifest.read_bytes()
    if hashlib.sha256(raw).hexdigest() != pin:
        raise ValueError("untrusted manifest")
    m = json.loads(raw)
    if (m["host"], m["schema"], m["scope"]) != ("macos-arm64", 1, "synthetic_only"):
        raise ValueError("unexpected profile")
    if set(m["locks"]) != LOCKS or any(digest(root / k) != v for k, v in m["locks"].items()):
        raise ValueError("source lock drift")
    expected = set()
    for record in m["artifacts"]:
        key = record["path"]
        if not re.fullmatch(
            r"(?:wheels/[A-Za-z0-9+_.-]+\.whl|web/[0-9a-f]{128}\.tgz|postgres/postgresql-17\.12\.tar\.bz2)",
            key,
        ):
            raise ValueError("unexpected path")
        if key in expected or not all(
            record.get(k) for k in ("license", "name", "owner", "origin", "version")
        ):
            raise ValueError("missing metadata or duplicate artifact")
        expected.add(key)
        p = folder / key
        if p.parent.is_symlink() or p.is_symlink() or not p.is_file():
            raise ValueError("missing or linked artifact " + key)
        if p.stat().st_size != record["size"] or digest(p) != record["sha256"]:
            raise ValueError("modified artifact " + key)
    if {Path(k).parent.name for k in expected} != {"wheels", "web", "postgres"}:
        raise ValueError("incomplete kit")
    for path in folder.rglob("*"):
        key = path.relative_to(folder).as_posix()
        if path.is_symlink() or (
            key not in expected and key not in {"manifest.json", "wheels", "web", "postgres"}
        ):
            raise ValueError("unexpected entry")
    return m


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("pin")
    args = p.parse_args()
    print("Verified", len(verify(args.folder, args.pin)["artifacts"]), "Mac artifacts")
