"""Internal Windows AMD64 carrier. Reuse sealed media, never pull, overwrite, publish or start services."""
import argparse
from contextlib import ExitStack, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from time import monotonic

from . import (checks_image as kit, coordination, fixture, gpu_kit as gpu, gpu_transfer,
               image_inventory, image_load, layer_check, offline_checks as cpu, offline_manifest, qualification_case, resident,
               verify_package as check)
from .gpu_kit import require

CPU_PIN = "a41a1a638d6fcce9ffc836f25df0d48db32bc5784c917d275626242e99e3f7c4"
GPU_PINS = {"vllm": resident.IMAGE_PIN, "4b": resident.MODEL_PIN}
INPUTS = kit.INPUTS + ("deploy/windows/*.ps1", "tests/windows/probe_tiles.mjs",
                       "docs/windows/*.md", "parallel/gpu/RESUME.md")
IMAGES = [(cpu.BASE, cpu.IMAGES[0][0]), (cpu.CHECKS, cpu.IMAGES[1][0]), (gpu.DIGEST, gpu.ARCHIVE)]
RESERVE = 40 * gpu.GIB
CHUNK = 1024**2


def member(name, size, digest):
    return {"path": name, "bytes": size, "sha256": digest}


def verified_media(folder):
    """Compare the original independent pins before taking any paths or sizes from the kit."""
    folder = cpu.store_root(folder)
    files = cpu.verify(folder, CPU_PIN)
    offline_manifest.cpu_images(folder)
    expected = [member(row["path"], row["bytes"], row["sha256"]) for row in files]
    for name, pin in {"cpu": CPU_PIN, **GPU_PINS}.items():
        receipt = "kestrel-" + name + "-" + pin[:16] + ".json"
        file = folder / receipt
        if name != "cpu":
            with redirect_stdout(io.StringIO()):
                gpu.verify(folder, name, pin)
            raw = file.read_bytes()
            require(hashlib.sha256(raw).hexdigest() == pin, "media_receipt")
            rows = gpu.parse(raw)["files"]
            require({Path(row["path"]) for row in rows} == set(gpu_transfer.paths(name, pin)[1:]), "media_names")
            expected.extend(member(row["path"], row["bytes"], row["sha256"]) for row in rows)
        expected.append(member(receipt, file.stat().st_size, pin))
    for label in image_inventory.LOCK:
        summary = image_inventory.verify(folder, label)
        rel = image_inventory.filename(label)
        expected.append(member(rel.as_posix(), (folder / rel).stat().st_size, summary["sha256"]))
    expected.sort(key=lambda r: r["path"])
    require(len(check.check_rows(expected)) == 55, "kit_shape")
    return expected


def source_rows(revision):
    """Select regular tracked files only, and compare their bytes to the reviewed Git tree."""
    raw = coordination.git("ls-tree", "-r", "-z", "--full-tree", revision)
    blobs = {}
    for item in raw.rstrip(b"\x00").split(b"\x00"):
        details, path = item.split(b"\t", 1)
        mode, kind, oid = details.decode("ascii").split()
        if kind == "blob" and mode in ("100644", "100755"):
            blobs[path.decode("utf8")] = oid
    files = {}
    for pattern in INPUTS:
        candidates = list(kit.ROOT.glob(pattern))
        require(candidates, "source_missing")
        for f in candidates:
            key = f.relative_to(kit.ROOT).as_posix()
            check.check_path(key)
            require(key in blobs and f.resolve() == f.absolute() and check.ordinary(f).st_size <= 2 * CHUNK,
                    "untracked_input")
            data = f.read_bytes()
            git_blob = b"blob " + str(len(data)).encode("ascii") + b"\x00" + data
            require(hashlib.sha1(git_blob, usedforsecurity=False).hexdigest() == blobs[key], "uncommitted_input")
            files[key] = member(key, len(data), hashlib.sha256(data).hexdigest())
    require(not coordination.git("diff", "--no-ext-diff", "--name-only", revision, "--",
                                 "deploy/windows", "tests/windows", "docs/windows", "parallel/gpu/RESUME.md")
            and coordination.gpu_commit() == revision, "source_changed")
    rows = [files[k] for k in sorted(files)]
    check.check_rows(rows)
    return rows


def directory(parent, child):
    check.root(parent)
    check.check_path(child)
    require("/" not in child, "directory_name")
    folder = parent / child
    folder.mkdir(exist_ok=True)
    return check.root(folder)


def match(file, row):
    require(check.ordinary(file).st_size == row["bytes"] and check.digest(file) == row["sha256"], "file_conflict")


def copy_one(source, target, row):
    """Reopen only our incomplete sidecar after confirming every retained byte against the original."""
    require(check.ordinary(source).st_size == row["bytes"], "source_size")
    part = target.with_name(target.name + ".partial")
    if os.path.lexists(target):
        match(target, row)
        require(not os.path.lexists(part), "ambiguous_copy")
        return 0
    used = 0
    if os.path.lexists(part):
        used = check.ordinary(part).st_size
        require(used <= row["bytes"], "partial_size")
    with source.open("rb") as src:
        if used:
            with part.open("rb") as previous:
                while data := previous.read(CHUNK):
                    require(data == src.read(len(data)), "partial_mismatch")
        with part.open("ab" if os.path.lexists(part) else "xb") as out:
            require(out.tell() == used, "partial_changed")
            shutil.copyfileobj(src, out, length=CHUNK)
            out.flush()
            os.fsync(out.fileno())
    match(part, row)
    if os.name == "nt":
        part.rename(target)  # Windows refuses an existing destination.
    else:
        os.link(part, target)
        part.unlink()
    return row["bytes"] - used


def transfer(source, destination, rows):
    check.check_rows(rows)
    check.root(source)
    check.root(destination)
    require(source != destination, "same_directory")
    require(not destination.is_relative_to(kit.ROOT), "external_target_required")
    todo, remaining = [], 0
    for row in rows:
        rel = Path(row["path"])
        parent = destination
        for child in rel.parts[:-1]:
            parent = directory(parent, child)
        check.root((source / rel).parent)
        file = parent / rel.name
        if os.path.lexists(file):
            match(file, row)
            require(not os.path.lexists(parent / (rel.name + ".partial")), "ambiguous_copy")
        else:
            part = parent / (rel.name + ".partial")
            used = check.ordinary(part).st_size if os.path.lexists(part) else 0
            require(used <= row["bytes"], "partial_size")
            remaining += row["bytes"] - used
            todo.append((source / rel, file, row))
    require(shutil.disk_usage(destination).free >= remaining + RESERVE, "disk_reserve")
    return sum(copy_one(src, dst, row) for src, dst, row in todo)


def pack_control(destination):
    """Add exactly two pinned synthetic data files to the carrier, never to the checkout."""
    case = qualification_case
    data = case.peer_data()
    rows = []
    with tempfile.TemporaryDirectory(prefix="kestrel-k21-") as tmp:
        stage = Path(tmp).resolve()
        require(not stage.is_relative_to(kit.ROOT), "private_scratch")
        folder = directory(stage, case.KIT_DIR)
        for key, pin in sorted(case.HASHES.items()):
            raw = fixture.encode(data[key]) + b"\n"
            name = key + ".json"
            case.validate(raw, key)
            (folder / name).write_bytes(raw)
            rows.append(member(case.KIT_DIR + "/" + name, len(raw), pin))
        copied = transfer(stage, destination, rows)
    return rows, copied


def pack(store, carrier):
    require(carrier.is_absolute() and ".." not in carrier.parts and not carrier.is_relative_to(kit.ROOT)
            and not store.is_relative_to(carrier), "external_carrier_required")
    rev = coordination.gpu_commit()
    source = source_rows(rev)
    media = verified_media(store)
    check.root(carrier.parent)
    carrier = directory(carrier.parent, carrier.name)
    destination = directory(carrier, "media")
    release = directory(directory(carrier, "releases"), rev)
    check.catalogue(carrier, rev, sender=True)
    source_dir = directory(release, "source")
    controls, copied = pack_control(source_dir)
    copied += transfer(store, destination, media)
    copied += transfer(kit.ROOT, source_dir, source)
    source = sorted(source + controls, key=lambda item: item["path"])
    check.check_rows(source)
    check.layout(destination, {r["path"] for r in media})
    check.layout(source_dir, {r["path"] for r in source})
    require(coordination.gpu_commit() == rev, "source_changed")
    data = check.encode(dict(format=check.FORMAT, platform=check.PLATFORM, revision=rev, source=source, media=media))
    receipt = release / "release.json"
    if not os.path.lexists(receipt):
        with receipt.open("xb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
    pin = hashlib.sha256(data).hexdigest()
    match(receipt, member("release.json", len(data), pin))
    return dict(revision=rev, platform=check.PLATFORM, receipt=pin, copied_bytes=copied,
                source_files=len(source), media_files=len(media), verifier_sha256=check.digest(Path(check.__file__)))


def export_release(carrier, revision, pin, destination):
    """Project a reviewed local cache onto a separate, single-revision disk tree."""
    require(destination.is_absolute() and ".." not in destination.parts and destination.name
            and not any(destination.is_relative_to(tree) or tree.is_relative_to(destination)
                        for tree in (carrier, kit.ROOT)), "separate_output")
    check.root(destination.parent)
    doc = check.read(carrier, revision, pin)
    prefix = f"releases/{revision}/"
    rows = [member(prefix + "release.json", len(check.encode(doc)), pin)]
    for key, path in (("source", prefix + "source/"), ("media", "media/")):
        check.check_rows(doc[key])
        rows.extend(dict(row, path=path + row["path"]) for row in doc[key])
    rows.sort(key=lambda row: row["path"])
    names = check.check_rows(rows)
    if os.path.lexists(destination):
        check.layout(destination, names, resuming=True)
    check.verify(carrier, revision, pin, sender=True)
    target = directory(destination.parent, destination.name)
    copied = transfer(carrier, target, rows)
    report = check.verify(target, revision, pin)
    report["copied_bytes"] = copied
    return report


def local_images():
    kit.require_local()
    status = json.loads(kit.docker("info", "--format", "{{json .DriverStatus}}", capture=True, timeout=15))
    require(["driver-type", "io.containerd.snapshotter.v1"] in status, "local_image_store")
    values = kit.docker("image", "ls", "--all", "--no-trunc", "--format",
                        "{{.Repository}}:{{.Tag}} {{.ID}}", capture=True, timeout=15)
    found = set()
    checks_tag = False
    for row in values.splitlines():
        tag, identity = row.rsplit(" ", 1)
        require(re.fullmatch(r"sha256:[a-f0-9]{64}", identity), "image_list")
        if tag in (kit.IMAGE, "docker.io/library/" + kit.IMAGE):
            require(identity == cpu.CHECKS, "local_tag_conflict")
            checks_tag = True
        found.add(identity)
    if not checks_tag:
        # Archive owns this one tag. Loading it again restores an absent tag without changing layers.
        found.discard(cpu.CHECKS)
    return found


def import_missing(root, available, rows):
    """Caller validated the independent media pins, full OCI layers and target first."""
    missing = [(pin, name) for pin, name in IMAGES if pin not in available]
    reserve = (80 if gpu.DIGEST not in available else 41) * gpu.GIB
    require(not missing or shutil.disk_usage(root).free >= reserve, "docker_storage")
    loaded = 0
    deadline = monotonic() + layer_check.TIMEOUT
    check.check_rows(rows)
    records = {row["path"]: row for row in rows}
    with ExitStack() as stack:
        pending = []
        # Check all three chains, including existing images, before the first load.
        for pin, name in IMAGES:
            row = records["images/" + name]
            archive = stack.enter_context(image_load.prepared(root / "images" / name, pin, row, deadline))
            if pin in available:
                archive.compare()
            else:
                pending.append(archive)
        for archive in pending:
            if archive.pin not in local_images():
                archive.load()
                require(archive.pin in local_images(), "missing_import")
                loaded += 1
            archive.compare()
    cpu.require_engine()
    gpu.inspect_local()
    return loaded


def receive(carrier, revision, pin, destination=None):
    report = check.verify(carrier, revision, pin)
    rows = verified_media(carrier / "media")
    require(rows == check.read(carrier, revision, pin)["media"], "unapproved_media")
    if destination is not None:
        seen = local_images()
        require(not destination.is_relative_to(carrier) and not destination.is_relative_to(kit.ROOT), "target")
        parent = directory(destination.parent.parent, destination.parent.name)
        target = directory(parent, destination.name)
        report["installed_bytes"] = transfer(carrier / "media", target, rows)
        require(verified_media(target) == rows, "destination")
        for name in ("evidence", "handoffs", "drivers"):
            directory(target, name)
        report["images_loaded"] = import_missing(target, seen, rows)
    return report


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_subparsers(dest="action", required=True)
    sub = modes.add_parser("pack")
    sub.add_argument("--carrier", type=Path, required=True, help="Absolute path for the private transfer kit")
    sub = modes.add_parser("export", help="Copy only one pinned release from the local pack cache")
    check.arguments(sub)
    sub.add_argument("--destination", type=Path, required=True, help="Separate private single-release directory")
    for action in ("verify", "import"):
        check.arguments(modes.add_parser(action))
    args = cli.parse_args()
    if args.action == "pack":
        result = pack(resident.store(), args.carrier)
    elif args.action == "export":
        result = export_release(args.carrier, args.revision, args.trusted_sha256, args.destination)
    else:
        dest = None
        if args.action == "import":
            dest = Path(os.environ["LOCALAPPDATA"]) / "Kestrel" / "development"
        result = receive(args.carrier, args.revision, args.trusted_sha256, dest)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError, IndexError, OverflowError, RecursionError,
            tarfile.TarError, subprocess.SubprocessError):
        sys.exit("Transfer held. Check private media, source revision, disk reserve and local image tags.")
