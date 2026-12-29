"""K35. Quiescent logical snapshots of project-owned disposable Compose databases.

A backup contains sensitive synthetic records. Never print contents, return raw
process errors, follow external paths or include exported material in a build.
"""

import hashlib
import json
import os
import re
import selectors
import shutil
import stat
import subprocess
import time
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass

from apps.migrate import DATABASE
from checks.install import MIGRATIONS
from scripts.validation.compose_drafts import sql
from scripts.validation.project import ROOT, docker

STORES = {k if k != "bi" else "bi-db": v for k, v in DATABASE.items()}
MAX_BYTES = 96 * 1024 * 1024
HEADROOM = 20 * 1024**3
CHUNK = 65536
INDEX = "manifest.json"


def require(ok, stage):
    if not ok:
        raise RuntimeError("Recovery check failed at " + stage)


def approved(trial):
    require(re.fullmatch(r"kestrel-qa-[a-f0-9]{16}", trial.name), "project")
    # Only the three cold, local PostgreSQL stores may be active.
    names = trial.compose("ps", "--status", "running", "--services").stdout.decode().splitlines()
    require(sorted(names) == sorted(STORES), "drain all clients")


@dataclass(frozen=True)
class Store:
    container: str
    started: str
    image: str
    database: str
    architecture: str


def cluster(trial, service):
    require(service in STORES, "database")
    ref = trial.compose("ps", "-q", service).stdout.strip().decode()
    require(re.fullmatch("[a-f0-9]{64}", ref), "one database")
    # Do not collect environment values from the database service.
    fmt = '{{.Image}} {{.State.StartedAt}} {{.Config.User}} {{.HostConfig.NetworkMode}} {{.State.Health.Status}} {{index .Config.Labels "com.docker.compose.project"}} {{index .Config.Labels "com.docker.compose.service"}}'
    image, started, *flags = docker("inspect", "--format", fmt, ref).stdout.decode().split()
    require(
        flags == ["999:999", "none", "healthy", trial.name, service]
        and re.fullmatch("sha256:[a-f0-9]{64}", image),
        "service identity",
    )
    arch = (
        docker("image", "inspect", "--format", "{{.Os}}/{{.Architecture}}", image)
        .stdout.decode()
        .strip()
    )
    require(arch in ("linux/arm64", "linux/amd64"), "architecture")
    return Store(ref, started, image, STORES[service], arch)


def check_database(run, service):
    expected = "bi" if service == "bi-db" else service
    row = sql(
        run,
        service,
        """SELECT current_setting('kestrel.instance'),
           current_setting('server_version_num')::int/10000,
           current_setting('data_checksums')='on' AND inet_server_addr() IS NULL
           AND current_setting('listen_addresses')=''
           AND NOT EXISTS(SELECT FROM pg_stat_activity WHERE datname=current_database()
             AND pid<>pg_backend_pid() AND backend_type='client backend')
           AND NOT EXISTS(SELECT FROM pg_prepared_xacts WHERE database=current_database())
           AND pg_database_size(current_database()) < 192*1024*1024""",
    )
    require(row == f"{expected}|17|t".encode(), "quiescent database")
    if service != "bi-db":
        observed = sql(
            run, service, "SELECT path,digest FROM installation.ledger ORDER BY version LIMIT 64"
        )
        want = b"\n".join(
            f"{p}|{hashlib.sha256((ROOT / p).read_bytes()).hexdigest()}".encode()
            for p in MIGRATIONS[STORES[service]]
        )
        require(observed == want, "migration ledger")


def root_check(path):
    absolute = path.resolve(strict=True)
    info = path.lstat()
    require(
        path == absolute
        and not absolute.is_relative_to(ROOT.resolve())
        and stat.S_ISDIR(info.st_mode)
        and info.st_uid == os.getuid()
        and stat.S_IMODE(info.st_mode) == 0o700,
        "private backup folder",
    )


def private_writer(path):
    return os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "wb")


def seal(f):
    f.flush()
    os.fchmod(f.fileno(), 0o400)
    os.fsync(f.fileno())


def dump(store, target):
    args = [
        "docker",
        "exec",
        store.container,
        "pg_dump",
        "--no-password",
        "-U",
        "postgres",
        "--format=custom",
        "--compress=1",
        "--lock-wait-timeout=5000",
        "--no-tablespaces",
        "--dbname=" + store.database,
    ]
    digest = hashlib.sha256()
    size = 0
    deadline = time.monotonic() + 90
    with (
        private_writer(target) as f,
        selectors.DefaultSelector() as selector,
        subprocess.Popen(
            args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
        ) as task,
    ):
        try:
            selector.register(task.stdout, selectors.EVENT_READ)
            while True:
                remaining = deadline - time.monotonic()
                require(remaining > 0 and selector.select(remaining), "dump timeout")
                chunk = os.read(task.stdout.fileno(), CHUNK)
                if not chunk:
                    break
                size += len(chunk)
                require(size <= MAX_BYTES, "dump limit")
                digest.update(chunk)
                f.write(chunk)
            require(task.wait(timeout=5) == 0 and size > 5, "database export")
            seal(f)
        finally:
            if task.poll() is None:
                task.kill()
    return dict(size=size, sha256=digest.hexdigest())


@dataclass(frozen=True)
class Pin:
    digest: str
    image: str
    architecture: str


def backup(trial, folder):
    """Return an independent local pin. Keep the caller's pin separate from the files."""
    root_check(folder)
    require(
        not any(folder.iterdir()) and shutil.disk_usage(folder).free >= HEADROOM + 3 * MAX_BYTES,
        "empty folder and headroom",
    )
    approved(trial)
    current = {service: cluster(trial, service) for service in STORES}
    image = current["control"].image
    arch = current["control"].architecture
    require(
        all(item.image == image and item.architecture == arch for item in current.values()),
        "database build",
    )
    for service in STORES:
        check_database(trial.compose, service)
    files = {}
    for service, item in current.items():
        files[service] = dump(item, folder / (service + ".dump"))
    # Reject replacement, restart or a resumed consumer across the cut.
    approved(trial)
    for service, item in current.items():
        require(cluster(trial, service) == item, "consistent source")
        check_database(trial.compose, service)
    index = json.dumps(
        dict(version=1, major=17, image=image, architecture=arch, files=files),
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    with private_writer(folder / INDEX) as f:
        f.write(index)
        seal(f)
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return Pin(hashlib.sha256(index).hexdigest(), image, arch)


def reader(path, limit):
    # Reject links, devices and pipes before opening. Recheck identity afterwards.
    info = path.lstat()
    require(
        stat.S_ISREG(info.st_mode)
        and info.st_nlink == 1
        and stat.S_IMODE(info.st_mode) == 0o400
        and info.st_uid == os.getuid()
        and 0 < info.st_size <= limit,
        "private archive",
    )
    with ExitStack() as stack:
        file = stack.enter_context(
            os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb")
        )
        now = os.fstat(file.fileno())
        require(now == info, "changed archive")
        stack.pop_all()
        return file


@contextmanager
def verified(folder, pin):
    """Authenticate the trusted in-process manifest and verify all inputs before restoring one."""
    root_check(folder)
    require(set(os.listdir(folder)) == {INDEX, *(name + ".dump" for name in STORES)}, "fixed inventory")
    with reader(folder / INDEX, 4096) as f:
        raw = f.read(4097)
    require(hashlib.sha256(raw).hexdigest() == pin.digest, "manifest pin")
    manifest = json.loads(raw)
    require(
        manifest.get("version") == 1
        and manifest.get("major") == 17
        and manifest.get("image") == pin.image
        and manifest.get("architecture") == pin.architecture
        and set(manifest.get("files", {})) == set(STORES),
        "manifest",
    )
    with ExitStack() as stack:
        files = {}
        for service in STORES:
            f = stack.enter_context(reader(folder / (service + ".dump"), MAX_BYTES))
            require(f.read(5) == b"PGDMP", "dump format")
            f.seek(0)
            digest = hashlib.file_digest(f, "sha256").hexdigest()
            require(
                manifest["files"][service] == dict(size=os.fstat(f.fileno()).st_size, sha256=digest),
                "archive pin",
            )
            f.seek(0)
            files[service] = f
        yield files
