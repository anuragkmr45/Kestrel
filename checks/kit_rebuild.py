"""Rebuild a reviewed Mac development checkout under an outbound IP sandbox."""

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from checks.kit_verify import ROOT, verify


def rebuild(folder, pin):
    # No attempt to contact a remote host. A refused connection would indicate no sandbox.
    with socket.socket() as probe:
        try:
            probe.connect(("127.0.0.1", 1))
        except PermissionError:
            pass
        else:
            raise RuntimeError("IP sandbox required")
    m = verify(folder, pin)
    if shutil.disk_usage(ROOT).free < 30 * 1024**3:
        raise RuntimeError("disk reserve")
    with tempfile.TemporaryDirectory(prefix="k12-", dir=ROOT / ".private") as td:
        base = Path(td)
        src = base / "src"
        src.mkdir()
        # Use only the local committed Mac tree. Never export staged or peer code.
        ref = subprocess.check_output(
            ["git", "rev-parse", "refs/heads/dev/mac"], cwd=ROOT, text=True
        ).strip()
        print("Rebuilding Mac", ref, flush=True)
        archive = base / "src.tar"
        subprocess.run(["git", "archive", "--output", archive, ref], cwd=ROOT, check=True)
        with tarfile.open(archive) as tar:
            tar.extractall(src, filter="data")
        verify(folder, pin, src)
        env = {
            "PATH": os.environ["PATH"],
            "HOME": str(base),
            "LC_ALL": "C",
            "UV_OFFLINE": "1",
            "UV_PYTHON_DOWNLOADS": "never",
            "UV_CACHE_DIR": str(base / "uv"),
            "npm_config_cache": str(base / "npm"),
            "npm_config_offline": "true",
            "npm_config_audit": "false",
            "npm_config_fund": "false",
            "NEXT_TELEMETRY_DISABLED": "1",
            "PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        }

        def run(*args, cwd=src):
            subprocess.run(args, cwd=cwd, env=env, check=True, timeout=900)

        pg = base / "pg"
        with tarfile.open(folder / "postgres/postgresql-17.12.tar.bz2") as tar:
            tar.extractall(base, filter="data")
        build = base / "postgresql-17.12"
        run("./configure", "--prefix=" + str(pg), "--without-readline", "--without-icu", cwd=build)
        run("make", "-j4", "-s", cwd=build)
        run("make", "-s", "install", cwd=build)
        python = src / ".venv/bin/python"
        run("uv", "venv", "--offline", "--python", str(Path(sys.executable).resolve()))
        run(
            "uv",
            "pip",
            "install",
            "--no-index",
            "--no-build",
            "--offline",
            "--no-deps",
            *sorted((folder / "wheels").glob("*.whl")),
        )
        run("uv", "pip", "check", "--offline")
        run(python, "-B", "checks/verify.py")
        run(python, "-B", "checks/capacity.py", "--self-test")
        run(python, "-B", "-m", "unittest", "discover", "-s", "tests/contract")
        run(python, "-B", "checks/isolated_pg.py", "--bin", pg / "bin")
        web = src / "apps/web"
        lock = web / "package-lock.json"
        data = json.loads(lock.read_text())
        mapping = {
            r["origin"]: (folder / r["path"]).as_uri()
            for r in m["artifacts"]
            if r["path"].startswith("web/")
        }
        for pkg in data["packages"].values():
            if pkg.get("resolved") in mapping:
                pkg["resolved"] = mapping[pkg["resolved"]]
        lock.write_text(json.dumps(data))
        run("npm", "ci", "--ignore-scripts", "--offline", "--no-audit", "--no-fund", cwd=web)
        run("npm", "test", "--", "tests/contract.spec.ts", "--workers=1", cwd=web)
        run("npm", "run", "build", cwd=web)
        print("PASS disconnected Mac starter kit", ref, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("pin")
    args = parser.parse_args()
    rebuild(args.folder.absolute(), args.pin)
