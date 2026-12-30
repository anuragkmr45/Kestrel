"""K26 offline candidate media. No model execution or changes to the qualified 4B kit."""
import argparse
from http.client import HTTPException
import os
from pathlib import Path
import re
import shutil
import sys
import urllib.request

from . import gpu_kit, pilot_gates, stage_model as primary
from .challenger_profile import BASE, EXPECTED, PIN, REVISION, SHARED, expected_files, validate_snapshot
from .gpu_kit import require


def directory(store, download):
    require(store.is_dir() and store.resolve() == store.absolute() and not store.is_relative_to(primary.HERE.parents[1]),
            "external_store_required")
    target = store / "models" / REVISION
    require(target.resolve() == target and target.parent.is_dir(), "unsafe_target")
    if download:
        target.mkdir(exist_ok=True)
    require(target.is_dir() and target.resolve() == target, "missing_snapshot")
    for file in target.iterdir():
        require(file.name in EXPECTED or (download and file.name.endswith(".part") and file.name[:-5] in EXPECTED
                                          and not file.with_suffix("").exists()), "unexpected_member")
        gpu_kit.regular(file)
    return target


def copy_identical(source, output, spec):
    """Resume a verified shared file without a download, overwrite or shared inode."""
    primary.verify_file(source, spec)
    part = output.with_suffix(output.suffix + ".part")
    with source.open("rb") as src:
        if os.path.lexists(part):
            gpu_kit.regular(part)
            require(part.stat().st_size <= spec["bytes"], "partial_size")
            with part.open("rb") as current:
                for chunk in iter(lambda: current.read(primary.CHUNK), b""):
                    require(src.read(len(chunk)) == chunk, "partial_content")
        with part.open("ab" if part.exists() else "xb") as dest:
            shutil.copyfileobj(src, dest, primary.CHUNK)
    digest = primary.verify_file(part, spec)
    require(not os.path.lexists(output), "target_appeared")
    part.rename(output)
    return digest


def stage(store, *, download=False, progress=False):
    files = expected_files()
    if download:
        pilot_gates.check("K26")
    target = directory(store, download)
    base = store / "models" / primary.PIN["revision"]
    if download:
        require(base.is_dir() and base.resolve() == base, "missing_baseline")
        remaining = sum(spec["bytes"] for key, spec in files.items() if not (target / key).exists())
        require(shutil.disk_usage(store).free >= 40 * 2**30 + remaining, "disk_reserve")
        opener = urllib.request.build_opener(primary.HubRedirect())
    rows = []
    for name, spec in sorted(files.items(), key=lambda item: item[1]["bytes"]):
        output = target / name
        origin = f"{BASE}/resolve/{REVISION}/{name}"
        if not download or output.exists():
            digest = primary.verify_file(output, spec)
        elif name in SHARED:
            digest = copy_identical(base / name, output, spec)
        else:
            digest = primary.transfer(output, spec, opener, origin)
        rows.append(gpu_kit.LABELS | {"path": f"models/{REVISION}/{name}", "origin": origin,
                                      "version": REVISION, "license": PIN["license"], "bytes": spec["bytes"],
                                      "sha256": digest})
        if progress:
            print("verified", name, spec["bytes"], flush=True)
    require({f.name for f in target.iterdir()} == EXPECTED, "partial_snapshot")
    validate_snapshot(target)
    return sorted(rows, key=lambda row: row["path"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--download", action="store_true", help="Approved K26 staging host only")
    action.add_argument("--seal", action="store_true", help="Emit a separate candidate manifest outside Git")
    action.add_argument("--verify", metavar="SHA256", help="Recheck offline against the trusted manifest digest")
    args = parser.parse_args()
    root = Path(os.environ["LOCALAPPDATA"]) / "Kestrel" / "development"
    if args.verify is not None:
        rows = gpu_kit.verify(root, "9b", args.verify)
    else:
        rows = stage(root, download=args.download, progress=True)
    if args.seal:
        print("Candidate manifest", gpu_kit.seal(root, "9b", rows))
    print("Verified snapshot bytes", sum(row["bytes"] for row in rows))


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, AttributeError, ValueError, TypeError, HTTPException) as exc:
        reason = str(exc) if type(exc) is ValueError and re.fullmatch("[a-z_0-9]+", str(exc)) else type(exc).__name__
        sys.exit("Challenger media held " + reason)
