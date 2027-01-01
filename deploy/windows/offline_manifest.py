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


def bi_spec():
    """Read the source-controlled lock only. No host or dependency paths come from media."""
    require(BI_LOCK.exists(), "bi_pins_pending_k27")
    gpu.regular(BI_LOCK)
    require(BI_LOCK.stat().st_size <= 64 * 1024, "oversize_bi_lock")
    spec = gpu.parse(BI_LOCK.read_bytes())
    require(isinstance(spec, dict) and type(spec.get("format")) is int
            and spec["format"] in (1, 2), "invalid_bi_lock")
    superset = spec["format"] == 2
    fields = {"format", "platform", "images"}
    if superset:
        fields.add("connector")
    require(spec.keys() == fields and spec["platform"] == cpu.PLATFORM
            and isinstance(spec["images"], list) and 1 <= len(spec["images"]) <= 16, "invalid_bi_lock")
    if superset:
        require(len(spec["images"]) == 1, "unexpected_bi_images")
        wheel = spec["connector"]
        require(isinstance(wheel, dict)
                and wheel.keys() == {"origin", "version", "license", "filename", "bytes", "sha256"}
                and type(wheel["bytes"]) is int and 0 < wheel["bytes"] <= 32 * 1024**2
                and all(isinstance(v, str) for k, v in wheel.items() if k != "bytes"), "invalid_connector")
        version = wheel["version"]
        require(re.fullmatch(r"2\.\d+\.\d+", version)
                and wheel["origin"] == f"https://pypi.org/project/psycopg2-binary/{version}/"
                and wheel["filename"] == (f"psycopg2_binary-{version}-cp312-cp312-"
                                         "manylinux_2_17_x86_64.manylinux2014_x86_64.whl")
                and wheel["license"] == "LGPL with exceptions"
                and re.fullmatch("[0-9a-f]{64}", wheel["sha256"]), "invalid_connector")
    seen = set()
    for item in spec["images"]:
        keys = {"origin", "version", "license"}
        counts = set()
        if superset:
            keys.update(("index", "config", "python", "release_revision"))
            counts = {"layer_references", "unique_layers", "compressed_bytes"}
        require(isinstance(item, dict) and item.keys() == keys | counts
                and all(isinstance(item[k], str) for k in keys)
                and all(type(item[k]) is int and item[k] > 0 for k in counts), "invalid_bi_pin")
        require(re.fullmatch(r"[a-z0-9.-]+(?:/[a-z0-9._-]+)+@sha256:[0-9a-f]{64}", item["origin"])
                and re.fullmatch(r"v?[0-9][0-9A-Za-z._+-]{0,63}", item["version"])
                and re.fullmatch(r"[A-Za-z0-9() .+-]{1,128}", item["license"])
                and item["license"].strip(), "invalid_bi_metadata")
        pin = item["origin"].split("@")[1]
        require(pin not in seen, "duplicate_bi_pin")
        seen.add(pin)
        if superset:
            require(item["origin"] == "docker.io/apache/superset@" + pin
                    and re.fullmatch(r"\d+\.\d+\.\d+-py312", item["version"])
                    and re.fullmatch(r"3\.12\.\d+", item["python"])
                    and re.fullmatch("[0-9a-f]{40}", item["release_revision"])
                    and all(re.fullmatch("sha256:[0-9a-f]{64}", item[k]) for k in ("config", "index"))
                    and len({pin, item["index"], item["config"]}) == 3
                    and item["license"] == "Apache-2.0"
                    and item["unique_layers"] <= item["layer_references"] <= 96
                    and item["compressed_bytes"] <= 16 * gpu.GIB, "invalid_superset_profile")
        else:
            require("superset" not in item["origin"], "connector_required")
    return spec


def bi_inventory(root):
    """Validate untagged exports and the separately staged connector without installing."""
    spec = bi_spec()
    rows = []
    for item in spec["images"]:
        pin = item["origin"].split("@")[1]
        relative = "images/bi-" + pin[7:] + ".tar"
        archive = root / relative
        require(archive.is_file(), "missing_bi_archive")
        image = gpu.read_archive(archive, pin)
        if spec["format"] == 2:
            layers = {blob["digest"]: blob["size"] for blob in image["layers"]}
            require(image["config"]["digest"] == item["config"]
                    and len(image["layers"]) == item["layer_references"]
                    and len(layers) == item["unique_layers"]
                    and sum(layers.values()) == item["compressed_bytes"], "bi_descriptor_mismatch")
        rows.append(gpu.LABELS | item | {"path": relative, "image": pin,
                                        "sha256": kit.hash_file(archive), "bytes": archive.stat().st_size})
    if spec["format"] == 2:
        wheel = spec["connector"]
        relative = "bi/wheels/" + wheel["filename"]
        cpu.checked_file(root / relative, wheel["sha256"], "bi_connector", wheel["bytes"])
        rows.append(gpu.LABELS | wheel | {"path": relative})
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
        rows = bi_inventory(root)
        require(gpu.parse(payload) == {"format": 1, "component": "bi", "files": rows}, "media_mismatch")
        return rows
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


def receive_bi(root, digest):
    """Verify a distinct receiver copy in the pinned offline CPU image. Never load the BI image."""
    from . import gpu_transfer

    root = cpu.store_root(root)
    require(bi_spec()["format"] == 2, "connector_required")
    rows = verify(root, "bi", digest)
    members = [Path(row["path"]) for row in rows]
    members.append(Path("kestrel-bi-" + digest[:16] + ".json"))
    kit.require_local()
    with TemporaryDirectory(prefix="kestrel-bi-copy-", dir=root) as scratch:
        media, work = Path(scratch) / "media", Path(scratch) / "work"
        gpu_transfer.copy_media(root, media, members)
        require(all(not (media / name).samefile(root / name) for name in members), "copy_alias")
        wheel, = [media / name for name in members if name.suffix == ".whl"]
        gpu.regular(wheel)
        with wheel.open("r+b") as copy:
            first = copy.read(1)
            require(len(first) == 1, "empty_connector")
            try:
                copy.seek(0)
                copy.write(bytes([first[0] ^ 1]))
                copy.flush()
                verify(media, "bi", digest)
            except ValueError as err:
                require(str(err) == "modified_bi_connector", "unexpected_rejection")
            else:
                raise ValueError("altered_connector_accepted")
            finally:
                copy.seek(0)
                copy.write(first)
        kit.copy_inputs(work, gpu_transfer.MODULES + (
            "deploy/windows/bi-images.json", "deploy/windows/offline_checks.py",
            "deploy/windows/offline_manifest.py",
        ))
        kit.docker("run", *kit.LIMITS, "--network=none", "--workdir=/work",
                   kit.mount(media, "/media"), kit.mount(work, "/work"), kit.BASE,
                   "python", "-B", "-m", "deploy.windows.offline_manifest", "verify", "bi",
                   "--trusted-sha256", digest, "--store", "/media", timeout=300)
        require(verify(root, "bi", digest) == rows, "source_changed")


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
        require(args.component in ("cpu", "bi"), "use_gpu_transfer")
        (receive_bi if args.component == "bi" else receive)(root, digest)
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
