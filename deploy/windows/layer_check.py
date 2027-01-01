"""K35. Recompute ordered Linux AMD64 layer DiffIDs offline without extracting or importing an image."""
import argparse
import gzip
from hashlib import sha256
import json
import re
import subprocess
import tarfile
from time import monotonic
import zlib

from . import checks_image, gpu_kit as gpu, offline_checks as cpu, verify_package
from .gpu_kit import require

COMPRESSED = {"application/vnd.oci.image.layer.v1.tar+gzip",
              "application/vnd.docker.image.rootfs.diff.tar.gzip"}
DIGEST = re.compile("sha256:[0-9a-f]{64}")
MAX_EXPANDED = 48 * gpu.GIB
CHUNK = 1024 ** 2
TIMEOUT = 900


def remaining(deadline):
    require(monotonic() < deadline, "layer_timeout")


def member(archive, spec):
    digest = spec["digest"]
    require(DIGEST.fullmatch(digest) and type(spec["size"]) is int, "bad_member")
    item = archive.getmember("blobs/sha256/" + digest[7:])
    require(item.isfile() and not item.issparse() and 0 < item.size == spec["size"], "layer_member")
    return archive.extractfile(item)


def expand(stream, allowance, deadline):
    """Hash the decompressed tar stream. Never interpret its filenames, links or permissions."""
    require(type(allowance) is int and allowance > 0, "expansion_bound")
    digest = sha256()
    total = 0
    with gzip.GzipFile(fileobj=stream, mode="rb") as data:
        while True:
            remaining(deadline)
            block = data.read(min(CHUNK, allowance - total + 1))
            if not block:
                break
            total += len(block)
            require(total <= allowance, "expansion_bound")
            digest.update(block)
    require(total > 0, "empty_layer")
    return "sha256:" + digest.hexdigest(), total


def identity(path):
    gpu.regular(path)
    info = path.stat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def measure_image(path, pin, deadline, *, installed=None):
    """Verify compressed blobs first. Require one independently measured DiffID per layer reference."""
    remaining(deadline)
    before = identity(path)
    tag = checks_image.IMAGE if pin == cpu.CHECKS else None
    manifest = gpu.read_archive(path, pin, checks_tag=tag)
    remaining(deadline)
    layers = manifest["layers"]
    config = manifest["config"]
    require(config["size"] <= gpu.MAX_META, "config_size")
    with tarfile.open(path, mode="r:") as archive:
        with member(archive, config) as source:
            raw = source.read(gpu.MAX_META + 1)
        require("sha256:" + sha256(raw).hexdigest() == config["digest"], "changed_config")
        root = gpu.parse(raw)["rootfs"]
        ordered = root["diff_ids"]
        require(root["type"] == "layers" and type(ordered) is list and len(ordered) == len(layers)
                and all(type(v) is str and DIGEST.fullmatch(v) for v in ordered), "layer_profile")
        if installed is not None:
            require(type(installed) is list and installed == ordered, "installed_layer_order")
        measured = {}
        size = 0
        for layer, expected in zip(layers, ordered, strict=True):
            remaining(deadline)
            require(layer["mediaType"] in COMPRESSED, "compression")
            name = layer["digest"]
            if name not in measured:
                with member(archive, layer) as stream:
                    value, n = expand(stream, MAX_EXPANDED - size, deadline)
                measured[name] = value
                size += n
            require(measured[name] == expected, "diff_id")
    require(identity(path) == before, "archive_changed")
    remaining(deadline)
    stats = dict(references=len(layers), distinct=len(measured), expanded_bytes=size, archive_bytes=before[2])
    return stats, ordered


def inspect_image(path, pin, deadline, *, installed=None):
    stats, _ = measure_image(path, pin, deadline, installed=installed)
    return stats


def installed_order(pin):
    raw = checks_image.docker("image", "inspect", "--format", "{{json .RootFS.Layers}}", pin,
                              capture=True, timeout=15)
    local = json.loads(raw)
    require(type(local) is list and local, "installed_layers_missing")
    return local


def verify(carrier, revision, trusted, *, installed=False, sender=False):
    from . import portable

    require(type(installed) is bool and type(sender) is bool, "mode")
    start = monotonic()
    carrier = cpu.store_root(carrier)
    # Use the independent receipt before opening any image. No code from the carrier is executed.
    verify_package.verify(carrier, revision, trusted, sender=sender)
    remaining(start + TIMEOUT)
    if installed:
        checks_image.require_local()
    result = {}
    for name, (pin, archive) in zip(("python", "checks", "vllm"), portable.IMAGES, strict=True):
        local = installed_order(pin) if installed else None
        result[name] = inspect_image(carrier / "media" / "images" / archive, pin, start + TIMEOUT, installed=local)
    return dict(platform=cpu.PLATFORM, revision=revision, images=result, installed_compared=installed,
                elapsed_ms=round(1000 * (monotonic() - start)))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    verify_package.arguments(cli)
    cli.add_argument("--installed", action="store_true", help="Also compare the local Docker filesystem chains")
    cli.add_argument("--sender", action="store_true", help="Allow multiple retained releases in a local sender cache")
    args = cli.parse_args()
    try:
        print(json.dumps(verify(args.carrier, args.revision, args.trusted_sha256,
                                installed=args.installed, sender=args.sender), sort_keys=True))
    except (OSError, ValueError, KeyError, TypeError, IndexError, EOFError, zlib.error,
            tarfile.TarError, subprocess.SubprocessError):
        raise SystemExit("Layer review held. Check the independent release pin, image chains and resource bounds.") from None
