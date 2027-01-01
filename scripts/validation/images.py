"""Read-only check of pinned OCI descriptors and the active Linux target."""

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

LOCK = Path(__file__).resolve().parents[2] / "deploy/docker/images.lock.json"
REPOSITORIES = {
    "postgres": "postgres",
    "python": "python",
    "uv": "ghcr.io/astral-sh/uv",
    "node": "node",
    "bi": "apache/superset",
}


def validated(records):
    if set(records) != set(REPOSITORIES):
        raise ValueError("incomplete image inventory")
    for name, record in records.items():
        source = record["source"]
        if not re.fullmatch(
            re.escape(REPOSITORIES[name]) + r":[a-zA-Z0-9_.-]+", source
        ) or source.endswith(":latest"):
            raise ValueError("noncanonical source")
        pins = record["platforms"]
        digests = {record["index"], *pins.values()}
        if (
            set(pins) != {"arm64", "amd64"}
            or len(digests) != 3
            or not all(re.fullmatch("sha256:[0-9a-f]{64}", d) for d in digests)
        ):
            raise ValueError("invalid platform pins")
    return records


def verify_index(record, blob):
    if "sha256:" + hashlib.sha256(blob).hexdigest() != record["index"]:
        raise ValueError("wrong OCI index")
    index = json.loads(blob)
    for arch, pin in record["platforms"].items():
        found = [
            m["digest"]
            for m in index["manifests"]
            if m["platform"]["os"] == "linux" and m["platform"]["architecture"] == arch
        ]
        if found != [pin]:
            raise ValueError("platform mismatch")


def docker(*args):
    return subprocess.check_output(["docker", *args], timeout=60)


def verify_local(record, arch):
    reference = record["source"] + "@" + record["index"]
    (image,) = json.loads(docker("image", "inspect", reference))
    if (
        image.get("Os") != "linux"
        or image.get("Architecture") != arch
        or not any(s.endswith("@" + record["index"]) for s in image["RepoDigests"])
    ):
        raise ValueError("different local image or platform")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--registry", action="store_true", help="Also verify upstream index bytes online"
    )
    parser.add_argument("--arch", choices=["arm64", "amd64"], required=True)
    args = parser.parse_args()
    records = validated(json.loads(LOCK.read_text()))
    for name, record in records.items():
        reference = record["source"] + "@" + record["index"]
        if args.registry:
            verify_index(record, docker("buildx", "imagetools", "inspect", reference, "--raw"))
        verify_local(record, args.arch)
        print("PASS", name, "linux/" + args.arch, record["platforms"][args.arch], flush=True)


if __name__ == "__main__":
    main()
