"""Reconstruct the pinned IS-068 review outside Git. Never deploy or execute peer code."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile
import tempfile

COMMIT = "7cbc412defb5c983d3ac653443eaad67ab29a10c"
BASE = "421c8aa25efafda5a1769bf768dd4dcc3c022a2b"
COMPOUND = "befb8f152daf77102392caf8d2c2064885b2488bd9634f849e00a0cd70638347"
STACK = (
    ("is068-alias-v4", "alias-v4.diff", "3ddb271b162f980a076ac2f934ffda5bcbe13f235a219093d092075700aac7ab"),
    ("is068-alias-v4-bridge-v2", "bridge-adapter-v2.diff", "eba294272432182dcb77a68a18ccda50b6995740a350d1063ea6c7cbeef86b7b"),
    ("is068-aggregate-morphology-v1", "aggregate-morphology.diff", "436cc3fe8d59636a19a76fb13a6c497d6892e47bfe50d3d5f0f0c6607d68362f"),
    ("is068-metric-alias-v5", "v5-metric-alias.diff", "4421457cff094ac61062ebf03c3e64f25b6d98837e86e1e9b0eccddeb23efe49"),
    ("is068-metric-alias-v5-bridge-caller", "bridge-caller.diff", "50b5e7b0de8f90ab8b52ddeb527bd1a8779e4af32a2206fb2b66ec015a3fc939"),
)


def require(condition, label):
    if not condition:
        raise ValueError(label)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def relative(path):
    part = PurePosixPath(path)
    require(not part.is_absolute() and ".." not in part.parts and "\\" not in path, "source_path")
    return part


def source_rows(folder):
    morphology = folder.name == "is068-aggregate-morphology-v1"
    lines = (folder / ("MANIFEST.txt" if morphology else "EXPECTED-SOURCE-SHA256.txt")).read_text().splitlines()
    result = []
    for line in lines:
        if not line.strip() or line.startswith("#"):
            continue
        match = re.fullmatch(r"([^ :]+): (absent|[a-f0-9]{64}) -> ([a-f0-9]{64})", line)
        if match:
            result.append((match[1], match[2], match[3]))
        elif not morphology:
            words = line.split()
            require(len(words) in (2, 3), "source_manifest_shape")
            result.append((words[1], None, words[0]) if len(words) == 2
                          else (words[2], words[0], words[1]))
    require(result, "empty_source_manifest")
    for path, pre, post in result:
        relative(path)
        require(re.fullmatch(r"[a-f0-9]{64}", post), "postimage_shape")
        require(pre in (None, "absent") or re.fullmatch(r"[a-f0-9]{64}", pre), "preimage_shape")
    return result


def main():
    repo = Path(__file__).resolve().parents[4]

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=repo, timeout=60)

    require(git("branch", "--show-current").decode().strip() == "dev/gpu", "owned_branch")
    require(git("rev-parse", COMMIT).decode().strip() == COMMIT, "peer_commit")
    subprocess.run(["git", "merge-base", "--is-ancestor", COMMIT, "refs/remotes/peer/dev/mac"],
                   cwd=repo, check=True, timeout=15)
    area = Path(tempfile.mkdtemp(prefix="kestrel-is068-v5-")).resolve()
    require(not area.is_relative_to(repo), "isolated_root")
    tree, packages = area / "source", area / "packages"
    tree.mkdir()
    packages.mkdir()
    pointer = Path(os.environ["LOCALAPPDATA"]) / "Kestrel/development/evidence/is068-v5-review-pointer.json"
    require(not pointer.is_symlink(), "redirected_pointer")
    previous = json.loads(pointer.read_text()) if pointer.exists() else None
    prior = list(previous.get("attempts", [])) if previous else []
    if previous:
        prior.append({k: v for k, v in previous.items() if k != "attempts"})
    location = dict(area=str(area), tree=str(tree), manifest=str(area / "manifest.json"),
                    phase="reconstructing", attempts=prior)
    pointer.write_text(json.dumps(location, indent=2) + "\n")
    with (area / "source.tar").open("xb") as out:
        subprocess.run(["git", "archive", "--format=tar", BASE], cwd=repo,
                       stdout=out, check=True, timeout=60)
    with tarfile.open(area / "source.tar") as archive:
        for entry in archive.getmembers():
            relative(entry.name)
            require(not entry.issym() and not entry.islnk(), "archive_link")
        archive.extractall(tree, filter="data")
    comparisons = {}
    for name in ("catalogue_scope.py", "dynamic_plan.py", "plan_constraints.py", "plan_labels.py",
                 "plan_periods.py", "proposal.py", "runtime_worker.py", "schema_probe.py"):
        path = "deploy/windows/" + name
        comparisons[path] = dict(current_sha256=sha(repo / path), mac_base_sha256=sha(tree / path),
                                 same=(repo / path).read_bytes().replace(b"\r\n", b"\n") == (tree / path).read_bytes())
    manifest = dict(mac_commit=COMMIT, base_commit=BASE, windows_commit=git("rev-parse", "HEAD").decode().strip(),
                    compatibility=comparisons, layers=[])

    def apply(patch):
        command = ["git", "-c", "core.autocrlf=false", "-c", "core.eol=lf", "apply", "--unidiff-zero"]
        subprocess.run([*command, "--check", str(patch)], cwd=tree, check=True, timeout=30)
        subprocess.run([*command, str(patch)], cwd=tree, check=True, timeout=30)

    compound = repo / "parallel/gpu/candidates/compound-edits-01.patch"
    require(sha(compound) == COMPOUND, "compound_hash")
    apply(compound)
    manifest["layers"].append(dict(layer="Windows compound", patch_sha256=COMPOUND))
    for name, filename, expected in STACK:
        prefix, folder = "parallel/mac/candidates/" + name, packages / name
        folder.mkdir()
        for path in git("ls-tree", "-r", "--name-only", COMMIT, "--", prefix).decode().splitlines():
            part = relative(path).relative_to(prefix)
            require(len(part.parts) == 1, "package_layout")
            (folder / part.name).write_bytes(git("show", COMMIT + ":" + path))
        count = 0
        for line in (folder / "SHA256SUMS.txt").read_text().splitlines():
            if line.strip():
                digest, item = line.split()
                require(relative(item).name == item and sha(folder / item) == digest, "package_checksum")
                count += 1
        patch = folder / filename
        require(sha(patch) == expected, "patch_hash")
        rows = source_rows(folder)
        for path, before, after in rows:
            target = tree / path
            require(not target.exists() if before == "absent" else before is None or sha(target) == before,
                    "preimage:" + path)
        apply(patch)
        for path, before, after in rows:
            require(sha(tree / path) == after, "postimage:" + path)
        summary = dict(layer=name, patch_sha256=expected, package_checks=count, source_checks=len(rows))
        manifest["layers"].append(summary)
        print(json.dumps(summary), flush=True)
    rows = [p.relative_to(tree).as_posix() + "\0" + sha(p) + "\n"
            for p in sorted(tree.rglob("*")) if p.is_file()]
    manifest.update(tree_sha256=hashlib.sha256("".join(rows).encode()).hexdigest(), files=len(rows))
    (area / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    location["phase"] = "reconstructed"
    pointer.write_text(json.dumps(location, indent=2) + "\n")
    print(json.dumps(dict(reconstruction="passed", files=len(rows), tree_sha256=manifest["tree_sha256"],
                         compatible_base_files=sum(x["same"] for x in comparisons.values()), compared=len(comparisons),
                         development_checkout_changed=False)))


if __name__ == "__main__":
    main()
