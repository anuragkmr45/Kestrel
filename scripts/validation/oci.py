"""Verify one untagged, single-platform Docker save without extracting or loading it."""

import hashlib
import json
import re
import tarfile
from pathlib import Path

PREFIX = "blobs/sha256/"
META = {"index.json", "manifest.json", "oci-layout"}


def require(ok):
    if not ok:
        raise ValueError("OCI receipt mismatch")


def digest(source):
    with source.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def unique(pairs):
    d = {}
    for k, v in pairs:
        require(k not in d)
        d[k] = v
    return d


def inspect_image(archive: Path, trusted: str, arch: str, *, extra=None):
    require(archive.is_file() and not archive.is_symlink() and 0 < archive.stat().st_size <= 3 * 1024**3)
    with archive.open("rb") as source:
        return inspect_open(source, trusted, arch, extra=extra)


def inspect_open(source, trusted, arch, *, extra=None):
    """Keep a verified archive open for an untagged load without reopening its path."""
    require(arch in {"amd64", "arm64"} and re.fullmatch("[a-f0-9]{64}", trusted))
    require(0 < source.seek(0, 2) <= 3 * 1024**3)
    source.seek(0)
    require(hashlib.file_digest(source, "sha256").hexdigest() == trusted)
    source.seek(0)
    with tarfile.open(fileobj=source, mode="r:") as tar:
        info = inventory(tar, arch, extra=extra)
    source.seek(0)
    return info


def inventory(tar, arch, *, extra=None):
    items = {}
    seen = set()
    for member in tar:
        name = member.name
        require(name not in seen and len(seen) < 160)
        seen.add(name)
        if member.isdir():
            require(name in {"blobs", "blobs/sha256"})
            continue
        require(member.isreg() and not member.sparse)
        if name not in META:
            require(re.fullmatch(PREFIX + "[0-9a-f]{64}", name))
            with tar.extractfile(member) as data:
                require(PREFIX + hashlib.file_digest(data, "sha256").hexdigest() == name)
        items[name] = member
    used = set(META)

    def read(path):
        require(path in items and items[path].size <= 1024**2)
        with tar.extractfile(items[path]) as f:
            return json.load(f, object_pairs_hook=unique)

    def link(desc):
        require(re.fullmatch("sha256:[0-9a-f]{64}", desc["digest"]) and not desc.get("urls"))
        name = PREFIX + desc["digest"][7:]
        require(name in items and type(desc["size"]) is int and items[name].size == desc["size"])
        used.add(name)
        return name

    require(read("oci-layout") == {"imageLayoutVersion": "1.0.0"})
    index = read("index.json")
    require(index["schemaVersion"] == 2 and len(index["manifests"]) == 1)
    root = index["manifests"][0]
    require(root["platform"] == {"architecture": arch, "os": "linux"} and not root.get("annotations"))
    manifest = read(link(root))
    require(manifest["schemaVersion"] == 2 and 1 <= len(manifest["layers"]) <= 128)
    layers = [link(desc) for desc in manifest["layers"]]
    config = link(manifest["config"])
    require(used == set(items))
    require(read("manifest.json") == [{"Config": config, "RepoTags": None, "Layers": layers}])
    doc = read(config)
    require(
        doc["os"] == "linux"
        and doc["architecture"] == arch
        and len(doc["rootfs"]["diff_ids"]) == len(layers)
    )
    record = {
        "platform": "linux/" + arch,
        "manifest": root["digest"],
        "config": manifest["config"]["digest"],
        "layers": len(layers),
        "unique": len(set(layers)),
        "compressed_bytes": sum(items[n].size for n in set(layers)),
        "user": doc["config"].get("User", ""),
    }
    if extra:
        record.update(extra(tar, doc, manifest, layers))
    return record
