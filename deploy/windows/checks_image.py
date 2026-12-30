"""Stage, build and exercise a portable, CPU-only Python 3.12 verification image.

Uses only the host standard library. Only 'stage' permits registry or PyPI downloads.
No Docker socket, Git metadata, credentials or unreviewed peer files inside the image.
"""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LOCK = HERE / "checks.lock"
RECIPE = HERE / "Dockerfile.checks"
BASE = next(line.split()[1] for line in RECIPE.read_text().splitlines() if line.startswith("FROM "))
IMAGE = "kestrel-checks:" + sha256(RECIPE.read_bytes() + LOCK.read_bytes()).hexdigest()[:16]
LIMITS = ["--rm", "--pull=never", "--read-only", "--cap-drop=ALL",
          "--security-opt=no-new-privileges", "--user=65534:65534",
          "--tmpfs=/tmp:rw,noexec,nosuid,size=192m", "--memory=768m", "--cpus=2", "--pids-limit=64"]
# This list deliberately excludes .git, .private, evidence, generic data and host secrets.
INPUTS = ("checks/*.py", "checks/requirements.txt", "db/001_core.sql", "contracts/*.json",
          "contracts/openapi.yaml", "diagrams/Dependencies.mmd", "planning/Backlog.csv",
          "planning/Kestrel-Task-Tracker-Integrated.xlsx", "planning/Agent-briefs.md",
          "planning/Case-report.csv", "examples/agent.json", "examples/sales.sql", "examples/api/cohort*",
          "examples/capacity.json", "parallel/mac/status.json", "parallel/gpu/status.json",
          "deploy/windows/*.py", "deploy/windows/bi-images.json", "deploy/windows/driver-packages.json",
          "deploy/windows/human-meter.json",
          "deploy/windows/endpoint.example.json", "deploy/windows/model-endpoint.example.json",
          "deploy/windows/qwen4b.files.json", "deploy/windows/qwen9b.files.json", "deploy/windows/runtime.json",
          "deploy/windows/compose.gpu.yaml", "deploy/windows/.dockerignore", "deploy/windows/checks.lock",
          "deploy/windows/Dockerfile.checks", "tests/windows/*.py")


def docker(*args, capture=False, timeout=180):
    result = subprocess.run(["docker", *args], check=True, timeout=timeout,
                            stdout=subprocess.PIPE if capture else None, text=True)
    return result.stdout.strip() if capture else None


def require_local():
    if any(os.environ.get(k) for k in ("DOCKER_HOST", "BUILDKIT_HOST", "BUILDX_BUILDER")):
        raise ValueError("Remote Docker or builder override present")
    endpoint = docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}",
                      capture=True, timeout=10)
    if endpoint not in ("npipe:////./pipe/dockerDesktopLinuxEngine", "npipe:////./pipe/docker_engine",
                        "unix:///var/run/docker.sock"):
        raise ValueError("Use a local Docker Desktop Linux context")
    if docker("version", "--format", "{{.Server.Os}}/{{.Server.Arch}}",
              capture=True, timeout=15) != "linux/amd64":
        raise ValueError("The Windows check kit targets the Linux amd64 engine")


def hash_file(path):
    with path.open("rb") as f:
        digest = sha256()
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
        return digest.hexdigest()


def wheel_pins():
    lines = LOCK.read_text(encoding="ascii").splitlines()
    pins = {}
    requirements = set()
    for index, line in enumerate(lines):
        if line.startswith("#"):
            continue
        name, digest = line.split(" --hash=sha256:")
        filename = lines[index - 1].split()[-1]
        if (not re.fullmatch(r"[A-Za-z0-9_.+\-]+\.whl", filename) or filename in pins
                or not re.fullmatch("[0-9a-f]{64}", digest)
                or not re.fullmatch(r"[\w.-]+(?:\[format-nongpl\])?==[\w.+-]+", name)):
            raise ValueError("Invalid wheel lock")
        pins[filename] = digest
        requirements.add(name)
    top = (ROOT / "checks/requirements.txt").read_text().splitlines()
    if not set(top) <= requirements:
        raise ValueError("Refresh lock against the reviewed project requirements")
    return pins


def verify_wheels(wheels):
    expected = wheel_pins()
    if set(p.name for p in wheels.iterdir()) != expected.keys():
        raise ValueError("Missing or unexpected files in the dedicated wheel directory")
    for name, digest in expected.items():
        file = wheels / name
        if file.is_symlink() or not file.is_file() or hash_file(file) != digest:
            raise ValueError(f"Unverified wheel for {name.split('-')[0]}")
    print(f"PASS {len(expected)} locked wheels", flush=True)


def mount(source, target, writable=False):
    if "," in str(source):
        raise ValueError("Docker bind paths cannot contain commas")
    return f"--mount=type=bind,source={source},target={target}" + ("" if writable else ",readonly")


def stage(wheels):
    wheel_pins()
    docker("pull", "--platform=linux/amd64", BASE, timeout=600)
    wheels.mkdir(exist_ok=True)
    if any(wheels.iterdir()):
        verify_wheels(wheels)
        return
    docker("run", *LIMITS, mount(LOCK, "/requirements.txt"), mount(wheels, "/output", True),
           BASE, "python", "-B", "-m", "pip", "--isolated", "--disable-pip-version-check",
           "--no-cache-dir", "download", "--index-url=https://pypi.org/simple",
           "--require-hashes", "--only-binary=:all:", "--dest=/output", "-r", "/requirements.txt",
           timeout=600)
    verify_wheels(wheels)


def build(wheels):
    # Preflight before BuildKit. It can otherwise try to resolve a missing FROM remotely.
    docker("image", "inspect", BASE, "--format", "{{.Os}}/{{.Architecture}}")
    verify_wheels(wheels)
    with TemporaryDirectory(prefix="kestrel-build-") as td:
        ctx = Path(td)
        shutil.copyfile(RECIPE, ctx / "Dockerfile")
        shutil.copyfile(HERE / ".dockerignore", ctx / ".dockerignore")
        shutil.copyfile(LOCK, ctx / LOCK.name)
        (ctx / "wheels").mkdir()
        for name in wheel_pins():
            shutil.copyfile(wheels / name, ctx / "wheels" / name)
        verify_wheels(ctx / "wheels")
        builder = docker("context", "show", capture=True)
        docker("build", "--builder=" + builder, "--pull=false", "--network=none", "--no-cache",
               "--platform=linux/amd64", "--provenance=false", "--tag", IMAGE, td, timeout=600)


def copy_inputs(target, patterns=INPUTS):
    for pattern in patterns:
        for file in ROOT.glob(pattern):
            if file.is_symlink() or not file.is_file() or file.resolve() != file.absolute():
                raise ValueError("Unexpected link or directory in check inputs")
            dest = target / file.relative_to(ROOT)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, dest)


def test():
    with TemporaryDirectory(prefix="kestrel-tests-") as td:
        work = Path(td)
        copy_inputs(work)
        for args in (("-c", "import sys, rpds, pydantic_core, yaml, lazy_object_proxy; "
                             "assert sys.version_info[:2] == (3,12); print(sys.version)"),
                     ("checks/verify.py",), ("checks/capacity.py", "--self-test"),
                     ("checks/queue.py", "gpu"),
                     ("-m", "unittest", "discover", "-s", "tests/windows")):
            docker("run", *LIMITS, "--network=none", mount(work, "/work"), IMAGE,
                   "python", "-B", *args)


def export(kit):
    # No workspace copied into either image. Transfer checks.lock and the wheels separately
    # to rebuild from source. Use the two archives for base and ready-to-run checks.
    verify_wheels(kit / "checks" / "wheels")
    for ref, name in ((BASE, "python-312-" + BASE.split(":")[-1][:16]),
                      (IMAGE, IMAGE.replace(":", "-"))):
        archive = kit / "images" / (name + ".tar")
        with archive.open("xb") as f:
            subprocess.run(["docker", "image", "save", ref], stdout=f, check=True, timeout=300)
        print(f"{hash_file(archive)}  {archive.name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("stage", "build", "test", "export", "verify"))
    parser.add_argument("--store", type=Path, help="Dedicated directory outside Git")
    opts = parser.parse_args()
    kit = opts.store or Path(os.environ["LOCALAPPDATA"]) / "Kestrel" / "development"
    kit = kit.resolve(strict=True)
    wheels = kit / "checks" / "wheels"
    if kit.is_relative_to(ROOT) or any(p.resolve() != p for p in (kit / "images", wheels)):
        raise ValueError("Use an external local store without redirected directories")
    if opts.action == "verify":
        verify_wheels(wheels)
        return
    require_local()
    print("Check image", IMAGE, flush=True)
    if opts.action == "stage":
        stage(wheels)
    elif opts.action == "build":
        build(wheels)
    elif opts.action == "export":
        export(kit)
    else:
        test()


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as error:
        sys.exit(str(error) if isinstance(error, ValueError) else f"Check kit stopped ({type(error).__name__})")
