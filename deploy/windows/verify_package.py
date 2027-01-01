"""Standalone Kestrel transfer verifier. Verify this file separately, then run it with python -I -S -B."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import sys

FORMAT = "kestrel-windows-development-1"
PLATFORM = "linux/amd64"
COMMIT = re.compile("[0-9a-f]{40}")
PIN = re.compile("[0-9a-f]{64}")
SEGMENT = re.compile(r"[A-Za-z0-9+._-]{1,160}")
SPECIAL = re.compile(r"(?:con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\..*)?", re.I)
LIMIT = 512


def require(condition):
    if not condition:
        raise ValueError("invalid_transfer")


def check_path(name):
    require(type(name) is str and 0 < len(name) <= 220)
    parts = name.split("/")
    require(len(parts) <= 8 and not PureWindowsPath(name).drive)
    for part in parts:
        require(SEGMENT.fullmatch(part) and not part.endswith(".") and not SPECIAL.fullmatch(part)
                and part.casefold() not in (".git", ".env", "__pycache__", ".private"))
        require(not part.startswith(".") or part in (".dockerignore", ".gitattributes"))


def ordinary(path, directory=False):
    info = path.lstat()
    require(not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    require(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    return info


def root(path):
    require(path.is_absolute() and ".." not in path.parts)
    if os.name == "nt":
        from ctypes import windll
        require(re.fullmatch("[a-zA-Z]:", path.drive) and windll.kernel32.GetDriveTypeW(path.anchor) in (2, 3, 6))
    for folder in reversed([path, *path.parents]):
        ordinary(folder, directory=True)
    require(path.resolve(strict=True) == path)
    return path


def digest(path):
    before = ordinary(path)
    with path.open("rb") as stream:
        require(os.path.samestat(before, os.fstat(stream.fileno())))
        value = hashlib.file_digest(stream, "sha256").hexdigest()
    after = ordinary(path)
    require(os.path.samestat(before, after) and (before.st_size, before.st_mtime_ns) ==
            (after.st_size, after.st_mtime_ns))
    return value


def encode(obj):
    return (json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=True, allow_nan=False) + "\n").encode("ascii")


def unique(items):
    result = {}
    for key, value in items:
        require(key not in result)
        result[key] = value
    return result


def check_rows(rows):
    require(type(rows) is list and 0 < len(rows) <= LIMIT)
    names, casefold = [], set()
    for item in rows:
        require(type(item) is dict and set(item) == {"path", "bytes", "sha256"})
        name = item["path"]
        check_path(name)
        require(type(item["bytes"]) is int and 0 <= item["bytes"] <= 16 * 2**30
                and type(item["sha256"]) is str and PIN.fullmatch(item["sha256"]))
        require(name.casefold() not in casefold)
        names.append(name)
        casefold.add(name.casefold())
    require(names == sorted(names))
    return set(names)


def layout(folder, names, *, resuming=False):
    """No extraction or following paths from an unverified manifest."""
    root(folder)
    expected = {""}
    for name in names:
        parts = name.split("/")
        expected.update("/".join(parts[:i]) for i in range(1, len(parts)))
    require(not (names & expected))
    if resuming:
        suffixes = {name + ".partial" for name in names}
        require(suffixes.isdisjoint(names) and suffixes.isdisjoint(expected))
    found, dirs = set(), set()
    pending = [""]
    while pending:
        prefix = pending.pop()
        dirs.add(prefix)
        for item in (folder / prefix).iterdir():
            relative = item.relative_to(folder).as_posix()
            if relative in expected:
                ordinary(item, directory=True)
                pending.append(relative)
            else:
                if resuming and relative not in names:
                    relative = relative.removesuffix(".partial")
                require(relative in names and relative not in found)
                ordinary(item)
                found.add(relative)
    require(resuming or (dirs == expected and found == names))


def check_tree(folder, rows):
    names = check_rows(rows)
    layout(folder, names)
    total = 0
    for item in rows:
        path = folder / item["path"]
        require(ordinary(path).st_size == item["bytes"] and digest(path) == item["sha256"])
        total += item["bytes"]
    return total


def read(carrier, revision, trusted):
    require(COMMIT.fullmatch(revision) and PIN.fullmatch(trusted))
    release = root(carrier / "releases" / revision)
    file = release / "release.json"
    require(0 < ordinary(file).st_size <= 256 * 1024)
    raw = file.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == trusted)
    doc = json.loads(raw.decode("ascii"), object_pairs_hook=unique)
    require(encode(doc) == raw and type(doc) is dict and
            set(doc) == {"format", "platform", "revision", "source", "media"})
    require(doc["format"] == FORMAT and doc["platform"] == PLATFORM and doc["revision"] == revision)
    require({f.name for f in release.iterdir()} == {"source", "release.json"})
    return doc


def catalogue(carrier, revision, *, sender=False):
    """Only a local sender can select one revision from a multi-release cache."""
    root(carrier)
    require({f.name for f in carrier.iterdir()} == {"media", "releases"})
    revisions = root(carrier / "releases")
    selected = False
    for item in revisions.iterdir():
        require(COMMIT.fullmatch(item.name) and (sender or item.name == revision))
        ordinary(item, directory=True)
        selected |= item.name == revision
    require(selected)


def verify(carrier, revision, trusted, *, sender=False):
    doc = read(carrier, revision, trusted)
    catalogue(carrier, revision, sender=sender)
    src = carrier / "releases" / revision / "source"
    source_bytes = check_tree(src, doc["source"])
    media_bytes = check_tree(carrier / "media", doc["media"])
    return dict(revision=revision, platform=PLATFORM, receipt=trusted,
                source_files=len(doc["source"]), source_bytes=source_bytes,
                media_files=len(doc["media"]), media_bytes=media_bytes)


def arguments(cli):
    cli.add_argument("--carrier", type=Path, required=True, help="Absolute path on local storage")
    cli.add_argument("--revision", required=True, help="Forty character GPU source revision")
    cli.add_argument("--trusted-sha256", required=True, help="Independently received release digest")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    arguments(parser)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.carrier, args.revision, args.trusted_sha256), sort_keys=True))
    except (ValueError, OSError, KeyError, TypeError, RecursionError, OverflowError):
        sys.exit("Package verification failed. Keep the carrier isolated and the existing kit unchanged.")
