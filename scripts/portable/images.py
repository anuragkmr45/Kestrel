"""K35. Stage or receive the reviewed ARM64 Docker development release without tags.

The receiver requires a separately authenticated digest. No network request,
image tag update, Dockerfile execution or application start is part of receipt.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
from contextlib import ExitStack, contextmanager
from pathlib import Path

from scripts.portable.sealed import exact_entries, private_writer, reader, seal
from scripts.portable.teststage import SOURCES, verify_tests
from scripts.validation.layers import Layers
from scripts.validation.oci import digest, inspect_open, unique
from scripts.validation.project import ROOT, docker
from scripts.validation.software import inventory, system_inventory

LOCK = "deploy/docker/releases/mac-0.3.0-arm64.json"
LOCK_PIN = "2681d1f50d3db91b14ad37e219869cf7493e920d00bc9289a9e96e0eb162e678"
USERS = {
    "api": "11001:11001",
    "tests": "11001:11001",
    "web": "node",
    "postgres": "postgres",
    "superset": "superset",
    "previous": "11001:11001",
    "draft": "superset",
}
SERVICES = {
    "api": "api",
    "worker": "api",
    "mock": "api",
    "migrate": "api",
    "web": "web",
    "warehouse": "postgres",
    "control": "postgres",
    "bi-db": "postgres",
    "bi-init": "api",
    "bi-grants": "api",
    "bi-check": "api",
    "superset": "superset",
}
VARIANTS = {
    "core": SERVICES,
    "test": SERVICES | {"tests": "tests"},
    "boards": SERVICES | {"bi-adapter": "api", "superset": "draft"},
}
INDEX = "receipt.json"
NOTICES = "components.json"
PLATFORM = "linux/arm64"
GIB = 1024**3
MAX_IMAGE = 768 * 1024**2
MAX_TOTAL = 3 * GIB
MAX_DOC = 2 * 1024**2
RESERVE = 20 * GIB
PROFILES = {f"compose.{key}.yaml" for key in VARIANTS}
HISTORY_OVERLAY = (
    "apps/web/lib/api/generated/client.ts",
    "apps/web/lib/api/generated/schemas.json",
    "checks/install.py",
    "contracts/openapi.yaml",
    "db/015_turn_order.sql",
    "src/kestrel/control/history.py",
    "src/kestrel/control/pages.py",
    "src/kestrel/http/generated/client.py",
)
ROLLBACK_OVERLAY = (
    "checks/install.py",
    "db/015_turn_order.sql",
    "src/kestrel/control/history.py",
    "src/kestrel/adapters/inference/private.py",
)


def check(ok, stage):
    if not ok:
        raise ValueError("Release check failed at " + stage)


def encoded(doc):
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode() + b"\n"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def release(root=ROOT):
    """Use the reviewed release identity even if an archive supplies different pins."""
    path = root / LOCK
    check(
        path.resolve(strict=True) == path and path.is_file() and path.stat().st_size < 32768,
        "release path",
    )
    raw = path.read_bytes()
    check(sha(raw) == LOCK_PIN, "release digest")
    doc = json.loads(raw, object_pairs_hook=unique)
    check(
        doc["platform"] == PLATFORM
        and doc["scope"] == "synthetic_only"
        and doc["version"] == 1
        and doc["web_overlay"]
        == [
            "apps/web/app/page.tsx",
            "apps/web/lib/api/transport.ts",
            "apps/web/lib/turn-window.ts",
            "apps/web/next.config.ts",
            "deploy/docker/web/server.mjs",
        ]
        and doc["api_overlay"]
        == ["deploy/docker/api/Dockerfile", "src/kestrel/adapters/inference/private.py"]
        and doc["history_overlay"] == list(HISTORY_OVERLAY)
        and doc["rollback_overlay"] == list(ROLLBACK_OVERLAY)
        and (
            SOURCES
            | set(doc["web_overlay"])
            | set(doc["api_overlay"])
            | set(HISTORY_OVERLAY)
            | set(ROLLBACK_OVERLAY)
        )
        <= doc["inputs"].keys()
        and set(doc["images"]) == set(USERS),
        "release",
    )
    for name, pin in doc["inputs"].items():
        p = root / name
        check(
            p.resolve(strict=True) == p
            and p.is_relative_to(root)
            and p.is_file()
            and p.stat().st_size <= 8 * 1024**2
            and digest(p) == pin,
            "deployment input",
        )
    return doc


def private(folder):
    info = folder.lstat()
    check(
        folder.resolve(strict=True) == folder
        and stat.S_ISDIR(info.st_mode)
        and stat.S_IMODE(info.st_mode) == 0o700
        and info.st_uid == os.getuid(),
        "private directory",
    )
    if folder.is_relative_to(ROOT):
        check(folder.is_relative_to(ROOT / ".private"), "no tracked media")


def engine():
    check(not os.environ.get("DOCKER_HOST"), "Docker host override")
    endpoint = docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}").stdout
    check(endpoint.startswith(b"unix:///") and len(endpoint.splitlines()) == 1, "local socket")
    native = docker("version", "--format", "{{.Server.Os}}/{{.Server.Arch}}").stdout.decode().strip()
    check(native == PLATFORM, "native architecture")


def present(ref, user):
    check(re.fullmatch("sha256:[a-f0-9]{64}", ref), "immutable Docker reference")
    result = docker(
        "image",
        "inspect",
        "--format",
        "{{.Id}} {{.Os}}/{{.Architecture}} {{.Config.User}}",
        ref,
        check=False,
    )
    if result.returncode:
        # An unavailable daemon is not evidence of a missing object.
        check(
            result.returncode == 1
            and result.stderr.strip() == ("Error response from daemon: No such image: " + ref).encode(),
            "image inspection",
        )
        return False
    check(result.stdout.decode().split() == [ref, PLATFORM, user], "image identity")
    return True


def profile(release, variant):
    """Generate an overlay only from previously authenticated platform manifests."""
    roles = {name: release["images"][key]["manifest"] for name, key in VARIANTS[variant].items()}
    return locked_services(roles)


def locked_services(roles):
    """Disable builds and pulls for every supplied service and select its immutable ID."""
    lines = ["services:"]
    for service, ref in roles.items():
        check(re.fullmatch("[a-z][a-z0-9-]*", service), "service")
        check(re.fullmatch("sha256:[a-f0-9]{64}", ref), "manifest")
        lines.extend(
            (
                f"  {service}:",
                "    build: !reset null",
                f'    image: "{ref}"',
                "    pull_policy: never",
            )
        )
    return ("\n".join(lines) + "\n").encode()


def save(path, data):
    check(0 < len(data) <= MAX_DOC, "document size")
    with private_writer(path) as output:
        output.write(data)
        seal(output)
    return {"bytes": len(data), "sha256": sha(data)}


def inspect(file, name, record, pin, *, inputs, layers=None):
    def verify(tar, doc, manifest, paths):
        if name == "tests":
            verify_tests(tar, manifest, paths, inputs)
        return layers.capture(name)(tar, doc, manifest, paths) if layers else {}

    expected = os.fstat(file.fileno()).st_size
    check(0 < expected <= MAX_IMAGE, "archive size")
    image = inspect_open(file, pin, "arm64", extra=verify)
    check(
        image["user"] == USERS[name]
        and image["manifest"] == record["manifest"]
        and record.get("archive", pin) == pin,
        "archive role or platform manifest",
    )
    return dict(bytes=expected, sha256=pin, **image)


def components(records):
    components = {}
    for name, record in records.items():
        ref = record["manifest"] if name == "draft" else record["index"]
        components[name] = (system_inventory if name in ("web", "postgres") else inventory)(ref)
    lock = json.loads((ROOT / "apps/web/package-lock.json").read_bytes())
    components["web"]["build_dependencies"] = [
        {
            "package": key,
            "license": pkg.get("license", "review distribution"),
            "version": pkg["version"],
            "integrity": pkg["integrity"],
        }
        for key, pkg in sorted(lock["packages"].items())
        if key
    ]
    return components


def stage(folder, draft):
    doc = release()
    engine()
    check(
        folder.parent.resolve(strict=True) == folder.parent and folder.name not in ("", ".", ".."),
        "destination",
    )
    check(
        not folder.is_relative_to(ROOT) or folder.is_relative_to(ROOT / ".private"), "no tracked media"
    )
    check(shutil.disk_usage(folder.parent).free >= RESERVE + MAX_TOTAL, "export headroom")
    check(
        draft.resolve(strict=True) == draft
        and draft.is_file()
        and 0 < draft.stat().st_size <= MAX_IMAGE
        and digest(draft) == doc["images"]["draft"]["archive"],
        "reviewed BI archive",
    )
    for name, item in doc["images"].items():
        ref = item["manifest"] if name == "draft" else item["index"]
        check(present(ref, USERS[name]), "reviewed local image")
        actual = docker("image", "inspect", "--platform", PLATFORM, "--format", "{{.Id}}", ref)
        check(actual.stdout.decode().strip() == item["manifest"], "platform descriptor")
    folder.mkdir(mode=0o700)
    private(folder)
    images = {}
    for name, item in doc["images"].items():
        path = folder / (name + ".tar")
        check(shutil.disk_usage(folder).free >= RESERVE + MAX_IMAGE, "image headroom")
        with private_writer(path) as output:
            if name == "draft":
                with draft.open("rb") as source:
                    shutil.copyfileobj(source, output, length=65536)
            else:
                # Saving a named reference would allow tag replacement at the receiver.
                proc = subprocess.run(
                    ["docker", "image", "save", "--platform", PLATFORM, item["index"]],
                    stdin=subprocess.DEVNULL,
                    stdout=output,
                    stderr=subprocess.DEVNULL,
                    check=False,
                    timeout=180,
                )
                check(proc.returncode == 0, "untagged export")
            seal(output)
        with reader(path, MAX_IMAGE) as file:
            pin = hashlib.file_digest(file, "sha256").hexdigest()
            images[name] = inspect(file, name, item, pin, inputs=doc["inputs"])
        check(sum(entry["bytes"] for entry in images.values()) <= MAX_TOTAL, "total media")
        print("Verified", name, images[name]["bytes"], "bytes", flush=True)
    notice = save(folder / NOTICES, encoded(components(doc["images"])))
    for variant in VARIANTS:
        save(folder / f"compose.{variant}.yaml", profile(doc, variant))
    # No receipt is created until all exports and their actual inventories passed.
    summary = {
        "release_sha256": LOCK_PIN,
        "version": 1,
        "platform": PLATFORM,
        "components": notice,
        "images": images,
    }
    result = save(folder / INDEX, encoded(summary))
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return result["sha256"]


def read_doc(path):
    with reader(path, MAX_DOC) as f:
        return f.read(MAX_DOC + 1)


@contextmanager
def verified(folder, pin, *, layers=None):
    check(re.fullmatch("[0-9a-f]{64}", pin), "independent pin")
    doc = release()
    private(folder)
    check(
        exact_entries(folder, {INDEX, NOTICES, *PROFILES, *(n + ".tar" for n in USERS)}),
        "exact media inventory",
    )
    raw = read_doc(folder / INDEX)
    check(sha(raw) == pin, "receipt digest")
    info = json.loads(raw, object_pairs_hook=unique)
    check(
        type(info) is dict
        and set(info) == {"release_sha256", "version", "platform", "components", "images"}
        and info["release_sha256"] == LOCK_PIN
        and type(info["version"]) is int
        and info["version"] == 1
        and info["platform"] == PLATFORM
        and set(info["images"]) == set(USERS),
        "receipt identity",
    )
    notices = read_doc(folder / NOTICES)
    check(info["components"] == {"sha256": sha(notices), "bytes": len(notices)}, "inventory digest")
    installed = json.loads(notices, object_pairs_hook=unique)
    check(set(installed) == set(USERS), "component coverage")
    for name, item in doc["images"].items():
        record = installed[name]
        check(
            record["image"] == (item["manifest"] if name == "draft" else item["index"])
            and record["system"],
            "system inventory",
        )
        if name not in ("web", "postgres"):
            check(record.get("python"), "Python inventory")
        if name == "web":
            check(record.get("build_dependencies"), "web inventory")
    for key in VARIANTS:
        check(
            read_doc(folder / f"compose.{key}.yaml") == profile(doc, key), "untrusted Compose override"
        )
    size = 0
    with ExitStack() as stack:
        files = {}
        for name, item in doc["images"].items():
            file = stack.enter_context(reader(folder / (name + ".tar"), MAX_IMAGE))
            size += os.fstat(file.fileno()).st_size
            check(size <= MAX_TOTAL, "total media")
            record = info["images"][name]
            actual = inspect(file, name, item, record["sha256"], inputs=doc["inputs"], layers=layers)
            check(record == actual, "image receipt")
            files[name] = file
        yield info, files


def receive(folder, pin, *, install=False):
    layers = Layers()
    with verified(folder, pin, layers=layers) as (info, files):
        size = sum(x["bytes"] for x in info["images"].values())
        print("PASS private", PLATFORM, "archives", len(files), "bytes", size, flush=True)
        print(
            "PASS expanded",
            sum(map(len, layers.order.values())),
            "positions",
            len(layers.seen),
            "unique blobs",
            layers.total,
            "bytes including repeats",
            flush=True,
        )
        if not install:
            return
        engine()
        loaded = 0
        missing = []
        for name, file in files.items():
            ref = info["images"][name]["manifest"]
            if present(ref, USERS[name]):
                installed_order(layers, name, ref)
            else:
                missing.append((name, ref, file))
        for name, ref, file in missing:
            check(shutil.disk_usage(folder).free >= RESERVE, "receiver headroom")
            check(file.tell() == 0, "archive position")
            proc = subprocess.run(
                ["docker", "image", "load", "--platform", PLATFORM, "--quiet"],
                stdin=file,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=180,
            )
            check(proc.returncode == 0 and present(ref, USERS[name]), "immutable image load")
            installed_order(layers, name, ref)
            loaded += 1
        print("PASS loaded", loaded, "untagged, reused", len(files) - loaded, flush=True)


def installed_order(layers, name, ref):
    raw = docker("image", "inspect", "--format", "{{json .RootFS.Layers}}", ref).stdout
    layers.installed(name, json.loads(raw))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for name in ("stage", "verify", "load"):
        sub = modes.add_parser(name)
        sub.add_argument("folder", type=Path)
        if name == "stage":
            sub.add_argument("--draft", type=Path, required=True)
        else:
            sub.add_argument("--trusted-sha256", required=True)
    args = parser.parse_args()
    os.umask(0o077)
    if args.mode == "stage":
        print("Receipt SHA-256", stage(args.folder.absolute(), args.draft.absolute()))
    else:
        receive(args.folder.absolute(), args.trusted_sha256, install=args.mode == "load")


if __name__ == "__main__":
    main()
