"""R05. Verify the retained CPU kit before use or refresh a single offline component."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory

from . import checks_image as kit, gpu_kit as gpu, offline_checks as cpu
from .gpu_kit import require

BI_LOCK = kit.HERE / "bi-images.json"
COMPONENTS = ("cpu", "4b", "vllm", "bi")


def cpu_images(root):
    """Check the OCI and Docker mapping, manifest, config and every layer without loading."""
    manifests = []
    for name, pin, *_ in cpu.IMAGES:
        tag = kit.IMAGE if pin == cpu.CHECKS else None
        manifests.append(gpu.read_archive(root / "images" / name, pin, checks_tag=tag))
    base, checks = manifests
    require(checks["layers"][:len(base["layers"])] == base["layers"], "checks_base_drift")
    return [len(manifest["layers"]) for manifest in manifests]


def bi_inventory(root):
    """K27 supplies this reviewed lock with the matching untagged platform exports."""
    require(BI_LOCK.exists(), "bi_pins_pending_k27")
    gpu.regular(BI_LOCK)
    require(BI_LOCK.stat().st_size <= 64 * 1024, "oversize_bi_lock")
    spec = gpu.parse(BI_LOCK.read_bytes())
    require(isinstance(spec, dict) and spec.keys() == {"format", "platform", "images"}
            and type(spec["format"]) is int and spec["format"] == 1 and spec["platform"] == cpu.PLATFORM
            and isinstance(spec["images"], list) and 1 <= len(spec["images"]) <= 16, "invalid_bi_lock")
    rows, seen = [], set()
    for item in spec["images"]:
        require(isinstance(item, dict) and item.keys() == {"origin", "version", "license"}
                and all(isinstance(v, str) for v in item.values()), "invalid_bi_pin")
        require(re.fullmatch(r"[a-z0-9.-]+(?:/[a-z0-9._-]+)+@sha256:[0-9a-f]{64}", item["origin"])
                and re.fullmatch(r"v?[0-9][0-9A-Za-z._+-]{0,63}", item["version"])
                and re.fullmatch(r"[A-Za-z0-9() .+-]{1,128}", item["license"])
                and item["license"].strip(), "invalid_bi_metadata")
        pin = item["origin"].split("@")[1]
        require(pin not in seen, "duplicate_bi_pin")
        seen.add(pin)
        relative = "images/bi-" + pin[7:] + ".tar"
        archive = root / relative
        gpu.read_archive(archive, pin)
        rows.append(gpu.LABELS | item | {"path": relative, "image": pin,
                                        "sha256": kit.hash_file(archive), "bytes": archive.stat().st_size})
    return sorted(rows, key=lambda r: r["path"])


def refresh(root, component):
    """A newly sealed manifest is a candidate. It cannot approve itself."""
    require(component in COMPONENTS, "unknown_component")
    if component == "cpu":
        rows = cpu.inventory(root)
        cpu_images(root)
        return cpu.save(root, cpu.encode(rows))
    rows = bi_inventory(root) if component == "bi" else gpu.inventory(root, component)
    return gpu.seal(root, component, rows)


def verify(root, component, digest):
    require(component in COMPONENTS, "unknown_component")
    require(re.fullmatch("[0-9a-f]{64}", digest), "trusted_digest_required")
    if component == "cpu":
        rows = cpu.verify(root, digest)
        counts = cpu_images(root)
        print("PASS CPU archive layer counts", *counts, flush=True)
        return rows
    if component == "bi":
        path = root / ("kestrel-bi-" + digest[:16] + ".json")
        cpu.checked_file(path, digest, "manifest")
        require(path.stat().st_size <= gpu.MAX_META, "manifest_too_large")
        payload = path.read_bytes()
        require(hashlib.sha256(payload).hexdigest() == digest, "manifest_mismatch")
        require(gpu.parse(payload) == {"format": 1, "component": "bi", "files": bi_inventory(root)},
                "media_mismatch")
        return
    gpu.verify(root, component, digest)


def reject(media, digest, expected):
    try:
        verify(media, "cpu", digest)
    except ValueError as error:
        if str(error) != expected:
            raise
        print("PASS rejected", expected, "before use", flush=True)
    else:
        raise ValueError("negative_case_accepted")


def exercise_copy(media, rows, digest):
    """Use only the disposable receiver copy for negative checks, then reverify it."""
    # Same filename prefix forces verification of all 64 digits.
    wrong = digest[:-1] + ("0" if digest[-1] != "0" else "1")
    reject(media, wrong, "modified_manifest")
    for prefix, error in (("checks/wheels/rpds_py-", "modified_wheel_rpds_py"),
                          ("images/python-", "modified_archive")):
        part, = [media / row["path"] for row in rows if row["path"].startswith(prefix)]
        gpu.regular(part)
        with part.open("r+b") as f:
            first = f.read(1)
            f.seek(0)
            f.write(bytes([first[0] ^ 1]))
        reject(media, digest, error)
        with part.open("r+b") as f:
            f.write(first)
    require(verify(media, "cpu", digest) == rows, "changed_in_transit")


def receive(root, digest):
    """Rehearse from the sender's unmodified manifest, with the pin supplied out of band."""
    rows = verify(root, "cpu", digest)
    with TemporaryDirectory(prefix="kestrel-receiver-") as tmp:
        workspace = cpu.store_root(Path(tmp))
        media = workspace / "received"
        names = [r["path"] for r in rows]
        probe, = [name for name in names if name.startswith("checks/wheels/rpds_py-")]
        names.remove(probe)
        names.append("kestrel-cpu-" + digest[:16] + ".json")

        def copy(name):
            path = media / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with (root / name).open("rb") as src, path.open("xb") as dst:
                shutil.copyfileobj(src, dst, length=1024**2)
            require(not path.samefile(root / name), "not_an_independent_copy")

        for name in names:
            copy(name)
        reject(media, digest, "missing_wheel_rpds_py")
        copy(probe)
        require(verify(media, "cpu", digest) == rows, "changed_in_transit")
        exercise_copy(media, rows, digest)
        cpu.run_checks(media, workspace / "work", digest)
        require(verify(root, "cpu", digest) == rows, "source_changed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("refresh", "verify", "receive"))
    parser.add_argument("component", choices=COMPONENTS)
    parser.add_argument("--trusted-sha256", help="Full digest retained independently of the media")
    parser.add_argument("--store", type=Path)
    args = parser.parse_args()
    root = cpu.store_root(args.store or Path(os.environ["LOCALAPPDATA"]) / "Kestrel/development")
    if args.action == "refresh":
        require(not args.trusted_sha256, "unexpected_digest")
        print("CANDIDATE", args.component, refresh(root, args.component))
        return
    digest = args.trusted_sha256 or ""
    if args.action == "receive":
        require(args.component == "cpu", "only_cpu_rehearsal")
        receive(root, digest)
    else:
        verify(root, args.component, digest)
    print("PASS", args.component, args.action, digest)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, IndexError, TypeError, ValueError, RecursionError,
            tarfile.TarError, subprocess.SubprocessError) as exc:
        label = str(exc) if type(exc) is ValueError and re.fullmatch("[a-z0-9_]+", str(exc)) else type(exc).__name__
        sys.exit("Offline manifest stopped " + label)
