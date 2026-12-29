"""Fixed synthetic Compose identities and private PostgreSQL sockets. No network DSNs."""

import os
from pathlib import Path

from .domain.sales import SyntheticSales

PORT = 54717
MOUNTS = {
    "k_api": (11001, "control"),
    "k_worker": (11002, "control"),
    "k_results": (11001, "warehouse"),
    "k_executor": (11002, "warehouse"),
    "k_bi_review": (11001, "bi"),
}


def require_runtime(uid: int):
    SyntheticSales.require_scope(
        dataset=os.environ.get("KESTREL_DATA_CLASS", ""),
        environment=os.environ.get("KESTREL_ENVIRONMENT", ""),
        metric=SyntheticSales.metric,
    )
    if (
        os.environ.get("KESTREL_RUNTIME") != "compose_synthetic"
        or os.getuid() != uid
        or os.geteuid() != uid
        or any(key.startswith("PG") for key in os.environ)
    ):
        raise RuntimeError("Invalid synthetic runtime binding")


def volume(service: str, uid: int) -> Path:
    require_runtime(uid)
    if service not in ("control", "warehouse", "bi"):
        raise ValueError("Unknown store")
    folder = Path("/run/kestrel") / service
    target = folder / f".s.PGSQL.{PORT}"
    if (
        folder.is_symlink()
        or folder.stat().st_uid != 999
        or folder.stat().st_mode & 0o022
        or target.is_symlink()
        or not target.is_socket()
        or target.stat().st_uid != 999
    ):
        raise RuntimeError("Private PostgreSQL volume required")
    return folder


def socket_path(role: str) -> Path:
    uid, service = MOUNTS[role]
    return volume(service, uid)
