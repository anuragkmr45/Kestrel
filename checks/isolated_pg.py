"""Run the reference suites on a new socket-only PostgreSQL 17 test cluster."""

import argparse
import os
import pwd
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GIB = 1024**3
RESERVE = 20 * GIB
MAX_DISPOSABLE = 10 * GIB


def check_disk(free: int) -> None:
    if free < RESERVE + MAX_DISPOSABLE:
        raise RuntimeError("Protect 20 GiB free plus the 10 GiB disposable envelope")


def isolated_env(socket: Path) -> dict[str, str]:
    # In particular exclude PGSERVICE, PGHOSTADDR, PGOPTIONS and credentials.
    return {k: v for k, v in os.environ.items() if not k.startswith("PG")} | {
        "PGHOST": str(socket),
        "PGPORT": "54717",
        "PGDATABASE": "postgres",
        "PGPASSFILE": str(socket / "unused.pgpass"),
        "PGCONNECT_TIMEOUT": "5",
        "LC_ALL": "C",
    }


def init_peer_roles(cluster: Path, *, bi: bool = False) -> None:
    # Private socket inside a newly initialized, mode-0700 cluster only.
    owner = pwd.getpwuid(os.getuid()).pw_name
    if not re.fullmatch("[A-Za-z_][A-Za-z0-9._-]*", owner):
        raise RuntimeError("Local peer name cannot be represented safely")
    hba = cluster / "pg_hba.conf"
    roles = ("k_api", "k_worker", "k_reader", "k_executor", "k_results")
    rules = (
        "local kestrel_control k_api,k_worker peer map=synthetic\n"
        "local kestrel_warehouse k_reader,k_executor,k_results peer map=synthetic\n"
    )
    if bi:
        roles += ("k_bi_meta", "k_bi_reader")
        rules += (
            "local kestrel_bi_meta k_bi_meta peer map=synthetic\n"
            "local kestrel_warehouse k_bi_reader peer map=synthetic\n"
        )
    hba.write_text(rules + hba.read_text())
    with (cluster / "pg_ident.conf").open("a") as ident:
        for role in roles:
            ident.write(f"\nsynthetic {owner} {role}\n")


@contextmanager
def private_cluster(bin_dir: Path, *, bi: bool = False, retain_under: Path | None = None):
    """Use a fresh socket-only cluster. Retain attempts for a one-shot operator run."""
    binaries = bin_dir.resolve(strict=True)
    pg_ctl = binaries / "pg_ctl"
    version = subprocess.check_output([pg_ctl, "--version"], text=True).strip()
    if not version.startswith("pg_ctl (PostgreSQL) 17."):
        raise RuntimeError("Supply --bin pointing at PostgreSQL 17")
    parent = Path("/private/tmp" if sys.platform == "darwin" else "/tmp")
    if retain_under is not None:
        parent = retain_under
        if (
            parent.resolve(strict=True) != parent
            or parent.is_relative_to(ROOT)
            or not parent.is_dir()
            or parent.stat().st_uid != os.getuid()
            or parent.stat().st_mode & 0o077
            or any(parent.glob("kestrel-pg-*"))
        ):
            raise PermissionError("Private unused receipt directory required")
    free = shutil.disk_usage(parent).free
    check_disk(free)
    print(f"{version}, {free / GIB:.1f} GiB free. Private Unix socket only.", flush=True)
    if retain_under is None:
        work = Path(tempfile.mkdtemp(prefix="kestrel-pg-", dir=parent))
    else:
        work = parent / "kestrel-pg-control"
        if len(os.fsencode(work / ".s.PGSQL.54717")) >= 104:
            raise ValueError("Socket path too long")
        work.mkdir(mode=0o700)
    cluster = work / "cluster"
    env = isolated_env(work)

    def invoke(*args: str | Path):
        subprocess.run(args, cwd=ROOT, env=env, check=True)

    try:
        invoke(
            binaries / "initdb",
            "-D",
            cluster,
            "--no-instructions",
            "--locale=C",
            "-E",
            "UTF8",
            "--auth-local=peer",
            "--auth-host=reject",
        )
        init_peer_roles(cluster, bi=bi)
        options = (
            f"-k {work} -p {env['PGPORT']} -c listen_addresses='' -c max_connections=18 "
            "-c shared_buffers=128MB -c work_mem=4MB -c maintenance_work_mem=64MB "
            "-c temp_file_limit=256MB -c max_wal_size=512MB -c jit=off"
        )
        invoke(pg_ctl, "-D", cluster, "-o", options, "-l", work / "postgres.log", "-w", "start")
        yield env, invoke
    finally:
        # Never remove a cluster if a failed stop left the postmaster running.
        if (cluster / "postmaster.pid").exists():
            invoke(pg_ctl, "-D", cluster, "-m", "fast", "-w", "stop")
        if retain_under is None:
            shutil.rmtree(work)


def disposable(bin_dir: Path, *, bi: bool = False):
    return private_cluster(bin_dir, bi=bi)


def run(
    bin_dir: Path,
    scale: bool,
    app_only: bool = False,
    pattern: str = "test*.py",
    *,
    loopback: bool = False,
) -> None:
    binaries = bin_dir.resolve()
    with disposable(binaries) as (env, invoke):
        if not app_only:
            for suite in ("postgres", "warehouse", "pg_cancel"):
                invoke(sys.executable, "-I", "-B", f"checks/{suite}.py")
            invoke(binaries / "createdb", "kestrel_discovery")
            invoke(sys.executable, "-I", "-B", "checks/discovery.py")
        invoke(sys.executable, "-B", "-m", "checks.install")
        suite_dir = "tests/paired" if loopback else "tests/db"
        invoke(sys.executable, "-B", "-m", "unittest", "discover", "-s", suite_dir, "-p", pattern, "-v")
        if scale:
            invoke(binaries / "createdb", "kestrel_scale")
            env["PGDATABASE"] = "kestrel_scale"
            invoke(sys.executable, "-I", "-B", "checks/scale.py")
    # These tests deliberately leave unresolvable work behind. The regular
    # suite must still exercise a genuinely idle interactive queue.
    if not loopback and any((ROOT / "tests/interruption").glob(pattern)):
        with disposable(binaries) as (_, invoke):
            invoke(sys.executable, "-B", "-m", "checks.install")
            invoke(
                sys.executable,
                "-B",
                "-m",
                "unittest",
                "discover",
                "-s",
                "tests/interruption",
                "-p",
                pattern,
                "-v",
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bin", type=Path, default=ROOT / ".private/pg17/bin")
    parser.add_argument("--scale", action="store_true")
    parser.add_argument("--app-only", action="store_true")
    parser.add_argument(
        "--loopback",
        action="store_true",
        help="Run the dedicated PG17 and local TLS suite on its own disposable cluster",
    )
    parser.add_argument("--pattern", default="test*.py")
    args = parser.parse_args()
    run(args.bin, args.scale, args.app_only or args.loopback, args.pattern, loopback=args.loopback)
