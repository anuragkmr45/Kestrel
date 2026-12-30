"""K12/R05 GPU media verification. Offline by default. No model or CUDA execution."""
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

from . import checks_image, stage_model
from .readiness import RUNTIME

IMAGE = RUNTIME["image"]
DIGEST = IMAGE.split("@")[1]
ARCHIVE = "vllm-" + RUNTIME["vllm"] + "-amd64-" + DIGEST[7:23] + ".tar"
GIB = 1024**3
MAX_META = 2**20
LABELS = {"owner": "Codex (GPU)", "platform": "linux/amd64"}


def require(condition, code):
    if not condition:
        raise ValueError(code)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate_field")
        result[key] = value
    return result


def parse(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique)


def regular(path):
    require(path.resolve() == path.absolute() and path.is_file() and path.stat().st_nlink == 1,
            "unsafe_or_missing_file")


def read_archive(path, pinned, *, checks_tag=None):
    """Check every layer against an externally pinned platform manifest without extraction."""
    regular(path)
    require(path.stat().st_size <= 16 * GIB, "archive_too_large")
    require(re.fullmatch(r"sha256:[0-9a-f]{64}", pinned), "bad_image_pin")
    sizes, offsets, metadata = {}, {}, {}
    with tarfile.open(path, mode="r|", bufsize=1024**2) as archive:
        for member in archive:
            key = member.name
            if member.isdir() and key in ("blobs", "blobs/sha256"):
                continue
            require(member.isfile() and not member.issparse() and 0 <= member.size <= 8 * GIB
                    and key not in sizes and len(sizes) < 128, "unsafe_archive_entry")
            is_blob = bool(re.fullmatch("blobs/sha256/[0-9a-f]{64}", key))
            if not is_blob:
                require(key in ("oci-layout", "index.json", "manifest.json") and member.size <= MAX_META,
                        "unexpected_archive_path")
            digest = hashlib.sha256()
            with archive.extractfile(member) as stream:
                if member.size <= MAX_META and (not is_blob or key == "blobs/sha256/" + pinned[7:]):
                    metadata[key] = stream.read()
                    digest.update(metadata[key])
                else:
                    for block in iter(lambda: stream.read(1024**2), b""):
                        digest.update(block)
            sizes[key] = member.size
            offsets[key] = member.offset_data
            if is_blob:
                require(digest.hexdigest() == key.split("/")[-1], "blob_mismatch")

    def descriptor(row):
        digest = row["digest"]
        require(re.fullmatch("sha256:[0-9a-f]{64}", digest), "bad_descriptor")
        name = "blobs/sha256/" + digest[7:]
        require(type(row["size"]) is int and sizes.get(name) == row["size"], "wrong_blob_size")
        return name

    layout = parse(metadata["oci-layout"])
    require(layout == {"imageLayoutVersion": "1.0.0"}, "layout_version")
    index = parse(metadata["index.json"])
    require(index["schemaVersion"] == 2 and len(index["manifests"]) == 1, "expected_one_image")
    image = index["manifests"][0]
    require(image["digest"] == pinned, "wrong_platform_manifest")
    # Digest exports must remain untagged. The separately pinned local CPU checks
    # archive is the only named export, validated as data and never loaded here.
    annotations = image.get("annotations", {})
    require(isinstance(annotations, dict), "bad_annotations")
    allowed = {"containerd.io/distribution.source.docker.io", "config.digest"}
    if checks_tag is not None:
        require(checks_tag == checks_image.IMAGE
                and annotations.get("io.containerd.image.name") == "docker.io/library/" + checks_tag
                and annotations.get("org.opencontainers.image.ref.name") == checks_tag.split(":")[1],
                "wrong_checks_tag")
        allowed.update(("io.containerd.image.name", "org.opencontainers.image.ref.name"))
    require(annotations.keys() <= allowed, "unexpected_tag")
    manifest_name = descriptor(image)
    manifest = parse(metadata[manifest_name])
    require(manifest["schemaVersion"] == 2 and 0 < len(manifest["layers"]) <= 96, "image_schema")
    config = descriptor(manifest["config"])
    require(annotations.get("config.digest", manifest["config"]["digest"]) == manifest["config"]["digest"],
            "config_annotation_mismatch")
    layers = [descriptor(item) for item in manifest["layers"]]
    # The stream above is an uncompressed tar. Read just the pinned configuration
    # again at its archive offset instead of retaining arbitrary layers in RAM.
    require(sizes[config] <= MAX_META, "oversize_image_config")
    with path.open("rb") as raw:
        raw.seek(offsets[config])
        content = raw.read(sizes[config])
    require(hashlib.sha256(content).hexdigest() == config.split("/")[-1], "config_mismatch")
    platform = parse(content)
    require(platform["os"] == "linux" and platform["architecture"] == "amd64", "image_platform")
    expected = {manifest_name, config, *layers, "index.json", "manifest.json", "oci-layout"}
    require(sizes.keys() == expected, "unreferenced_blob")
    docker = parse(metadata["manifest.json"])
    tags = [checks_tag] if checks_tag is not None else []
    require(len(docker) == 1 and docker[0]["Config"] == config and (docker[0].get("RepoTags") or []) == tags
            and docker[0]["Layers"] == layers, "docker_mapping")
    return manifest


def inspect_local():
    """The immutable platform ID also works when a clean import lacks registry aliases."""
    checks_image.require_local()
    data = json.loads(checks_image.docker("image", "inspect", DIGEST, capture=True))[0]
    require(data["Os"] + "/" + data["Architecture"] == RUNTIME["platform"], "image_platform")
    require(data["Descriptor"]["digest"] == data["Id"] == DIGEST, "image_digest")
    config = data["Config"]
    labels = config["Labels"]
    require(labels["org.opencontainers.image.revision"] == RUNTIME["source_revision"]
            and labels["org.opencontainers.image.source"] == "https://github.com/vllm-project/vllm"
            and labels["org.opencontainers.image.version"] == "vllm/vllm-openai:v" + RUNTIME["vllm"],
            "image_provenance")
    env = dict(value.split("=", 1) for value in config["Env"] if "=" in value)
    require(config["Entrypoint"] == ["vllm", "serve"] and env["CUDA_VERSION"] == RUNTIME["cuda"]
            and "8.9" in env["TORCH_CUDA_ARCH_LIST"].split(), "runtime_profile")


def mirror(store):
    """The sole connected operation. Pull just the reviewed digest and preserve an untagged archive."""
    checks_image.require_local()
    require(shutil.disk_usage(store).free >= 120 * GIB, "staging_space")
    archive = store / "images" / ARCHIVE
    part = archive.with_suffix(".tar.part")
    require(not archive.exists() and not part.exists() and part.resolve() == part, "preserve_existing")
    checks_image.docker("pull", "--platform=linux/amd64", IMAGE, timeout=14_400)
    inspect_local()
    checks_image.docker("image", "save", "--output", str(part), IMAGE, timeout=1800)
    read_archive(part, DIGEST)
    part.rename(archive)


def inventory(store, component):
    """Return only relative paths, origin, version, license, owner and verified content identities."""
    if component == "vllm":
        path = store / "images" / ARCHIVE
        manifest = read_archive(path, DIGEST)
        require(manifest["config"]["digest"] == RUNTIME["image_config"]
                and sum(item["size"] for item in manifest["layers"]) == RUNTIME["layer_bytes"],
                "image_config_or_layer_total")
        return [LABELS | {"path": "images/" + path.name, "version": RUNTIME["vllm"], "origin": IMAGE,
                          "license": "Apache-2.0 (vLLM), NVIDIA and dependency notices retained in image",
                          "bytes": path.stat().st_size, "sha256": checks_image.hash_file(path)}]
    if component == "9b":
        from . import challenger_media
        return challenger_media.stage(store)
    require(component == "4b", "unsupported_component")
    hashes = stage_model.stage(store)
    pin = stage_model.PIN
    files = stage_model.expected_files()
    return [LABELS | {"path": f"models/{pin['revision']}/{name}", "version": pin["revision"],
                      "origin": f"{stage_model.BASE}/resolve/{pin['revision']}/{name}",
                      "license": pin["license"], "bytes": files[name]["bytes"], "sha256": digest}
            for name, digest in sorted(hashes.items())]


def seal(store, component, rows):
    """Make a candidate manifest outside Git. Its SHA-256 must travel separately to the reviewer."""
    payload = (json.dumps({"format": 1, "component": component, "files": rows}, sort_keys=True,
                          indent=2, allow_nan=False) + "\n").encode()
    digest = hashlib.sha256(payload).hexdigest()
    target = store / ("kestrel-" + component + "-" + digest[:16] + ".json")
    if target.exists():
        regular(target)
        require(checks_image.hash_file(target) == digest, "conflicting_manifest")
    else:
        with target.open("xb") as f:
            f.write(payload)
    return digest


def verify(store, component, trusted_digest):
    require(re.fullmatch("[a-f0-9]{64}", trusted_digest), "untrusted_manifest")
    target = store / ("kestrel-" + component + "-" + trusted_digest[:16] + ".json")
    regular(target)
    require(target.stat().st_size <= MAX_META, "manifest_too_large")
    payload = target.read_bytes()
    require(hashlib.sha256(payload).hexdigest() == trusted_digest, "manifest_mismatch")
    manifest = parse(payload)
    if component == "vllm":
        path = store / "images" / ARCHIVE
        regular(path)
        record, = manifest["files"]
        require(record["path"] == "images/" + ARCHIVE and path.stat().st_size == record["bytes"]
                and checks_image.hash_file(path) == record["sha256"], "archive_mismatch")
    require(manifest == {"format": 1, "component": component, "files": inventory(store, component)},
            "media_mismatch")
    return manifest["files"]


def restore(store, trusted_digest):
    """Import only verified, untagged OCI data on this machine. Never pull or start it."""
    from time import monotonic
    from . import image_load, layer_check

    checks_image.require_local()
    require(shutil.disk_usage(store).free >= 80 * GIB, "restore_space")
    record, = verify(store, "vllm", trusted_digest)
    with image_load.prepared(store / "images" / ARCHIVE, DIGEST, record, monotonic() + layer_check.TIMEOUT) as archive:
        ids = checks_image.docker("image", "ls", "--all", "--no-trunc", "--format", "{{.ID}}",
                                  capture=True, timeout=15).splitlines()
        require(all(layer_check.DIGEST.fullmatch(item) for item in ids), "image_list")
        if DIGEST not in ids:
            archive.load()
        inspect_local()
        archive.compare()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("mirror", "inventory", "verify", "inspect", "restore"))
    parser.add_argument("component", choices=("vllm", "4b"))
    parser.add_argument("--store", type=Path)
    parser.add_argument("--trusted-sha256")
    opts = parser.parse_args()
    store = opts.store or Path(os.environ["LOCALAPPDATA"]) / "Kestrel/development"
    store = store.resolve(strict=True)
    require(not store.is_relative_to(checks_image.ROOT), "external_store_required")
    if opts.action in ("mirror", "inspect"):
        require(opts.component == "vllm", "only_vllm")
        mirror(store) if opts.action == "mirror" else inspect_local()
    elif opts.action == "inventory":
        rows = inventory(store, opts.component)
        print("manifest sha256", seal(store, opts.component, rows))
    else:
        require(opts.trusted_sha256, "provide_independently_reviewed_digest")
        if opts.action == "restore":
            require(opts.component == "vllm", "only_vllm")
            restore(store, opts.trusted_sha256)
        else:
            verify(store, opts.component, opts.trusted_sha256)
    print("PASS", opts.component, opts.action)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, IndexError, tarfile.TarError,
            RecursionError, subprocess.SubprocessError) as exc:
        reason = str(exc) if type(exc) is ValueError and re.fullmatch("[a-z0-9_]+", str(exc)) else type(exc).__name__
        sys.exit("GPU kit stopped: " + reason)
