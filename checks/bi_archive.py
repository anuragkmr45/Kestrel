"""R05 Mac receiver for the pinned K27 Linux ARM64 base. No network, extraction or import."""

import argparse
import hashlib
import json
import re
import tarfile
from pathlib import Path

from scripts.validation.images import LOCK, validated

ATTESTATION = "sha256:8f6bde0f04ff3cd33037d43b8c37e4c59277ed7b3a5fc2b33f6b72b4c0b752b7"
REVISION = "c83fb2bb1dcfac41ac51bcebd82471f4a7180d18"
PREFIX = "blobs/sha256/"
METADATA = {"oci-layout", "index.json", "manifest.json"}


def require(ok):
    if not ok:
        raise ValueError("BI archive mismatch")


def mapping(docker, config, layers):
    require(docker == [{"Config": config, "Layers": layers, "RepoTags": None}])


def inspect_archive(tar, pin):
    files = {}
    seen = set()
    for member in tar:
        name = member.name
        require(name not in seen and len(seen) < 128)
        seen.add(name)
        if member.isdir():
            require(name in {"blobs", "blobs/sha256"})
            continue
        require(member.isreg() and not member.sparse)
        if name not in METADATA:
            require(re.fullmatch(PREFIX + "[0-9a-f]{64}", name))
            with tar.extractfile(member) as stream:
                require(PREFIX + hashlib.file_digest(stream, "sha256").hexdigest() == name)
        files[name] = member

    used = set(METADATA)

    def read(name):
        require(name in files and files[name].size <= 1024 * 1024)
        with tar.extractfile(files[name]) as stream:
            return json.load(stream)

    def link(desc):
        digest = desc["digest"]
        require(re.fullmatch("sha256:[0-9a-f]{64}", digest))
        name = PREFIX + digest[7:]
        require(name in files and type(desc["size"]) is int and files[name].size == desc["size"])
        used.add(name)
        return name

    require(read("oci-layout") == {"imageLayoutVersion": "1.0.0"})
    index = read("index.json")
    require(index["schemaVersion"] == 2 and len(index["manifests"]) == 2)
    image, proof = index["manifests"]
    require(image["digest"] == pin and image["platform"] == {"os": "linux", "architecture": "arm64"})
    require(proof["digest"] == ATTESTATION)
    require(proof["annotations"] == {"io.containerd.manifest.subject": pin})
    manifest = read(link(image))
    att = read(link(proof))
    require(att["subject"]["digest"] == pin and link(att["subject"]) == link(image))
    require(read(link(att["config"])) == {})
    for item in att["layers"]:
        link(item)
    config = link(manifest["config"])
    doc = read(config)
    require(doc["os"] == "linux" and doc["architecture"] == "arm64")
    labels = doc["config"]["Labels"]
    require(labels["version"] == "6.1.0" and labels["sha"] == REVISION)
    layers = [link(item) for item in manifest["layers"]]
    mapping(read("manifest.json"), config, layers)
    require(used == set(files))
    return {
        "image": pin,
        "config": manifest["config"]["digest"],
        "revision": REVISION,
        "references": len(layers),
        "unique": len(set(layers)),
        "compressed_bytes": sum(files[n].size for n in set(layers)),
    }


def verify(path, trusted):
    require(re.fullmatch("[a-f0-9]{64}", trusted) and not path.is_symlink() and path.is_file())
    record = validated(json.loads(LOCK.read_text()))["bi"]
    require(record["source"] == "apache/superset:6.1.0-py312")
    with path.open("rb") as source:
        require(hashlib.file_digest(source, "sha256").hexdigest() == trusted)
        source.seek(0)
        with tarfile.open(fileobj=source, mode="r:") as tar:
            return inspect_archive(tar, record["platforms"]["arm64"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--trusted-sha256", required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.archive, args.trusted_sha256), sort_keys=True))
