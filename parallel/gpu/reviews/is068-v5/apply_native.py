"""Apply only the reviewed native delta to an isolated reconstruction, never the checkout."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    review = Path(__file__).resolve().parent
    repo = review.parents[3]
    pointer = Path(os.environ["LOCALAPPDATA"]) / "Kestrel/development/evidence/is068-v5-review-pointer.json"
    state = json.loads(pointer.read_text())
    area = Path(state["area"]).resolve()
    source = Path(state["tree"]).resolve()
    assert source == area / "source" and not area.is_relative_to(repo)
    expected = json.loads((review / "EXPECTED-SOURCE.json").read_text())
    assert set(expected["files"]) == {"deploy/windows/dynamic_plan.py", "deploy/windows/resident.py",
                                     "deploy/windows/schema_probe.py"}
    patch = review / "windows-native.diff"
    assert sha(patch) == expected["patch_sha256"]
    destination = area / "windows-review"
    if "working_tree" in state:
        assert Path(state["working_tree"]).resolve() == destination
        assert all(sha(destination / p) == row["after_sha256"] for p, row in expected["files"].items())
        print("PASS existing isolated native candidate matches; no copy or patch repeated")
        return
    assert not destination.exists()
    assert all(sha(source / p) == row["before_sha256"] for p, row in expected["files"].items())
    shutil.copytree(source, destination)
    command = ["git", "-c", "core.autocrlf=false", "-c", "core.eol=lf", "apply", "--unidiff-zero"]
    subprocess.run([*command, "--check", str(patch)], cwd=destination, check=True, timeout=30)
    subprocess.run([*command, str(patch)], cwd=destination, check=True, timeout=30)
    assert all(sha(destination / p) == row["after_sha256"] for p, row in expected["files"].items())
    for path, digest in expected["policy_files"].items():
        assert sha(destination / path) == digest
    state.update(working_tree=str(destination), phase="native_review")
    pointer.write_text(json.dumps(state, indent=2) + "\n")
    print("PASS native delta applied and checked only in external reconstruction")


if __name__ == "__main__":
    main()
