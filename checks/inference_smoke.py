"""Operator-only MAC-R08-001 smoke test. No implicit host or bearer, never a model route."""

import argparse
import asyncio
import os
import stat
from collections.abc import Callable
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from uuid import uuid4

from src.kestrel.adapters.inference.fixture import FIXTURES
from src.kestrel.adapters.inference.private import Client, Credential, Endpoint, TurnBudget, Unavailable
from src.kestrel.http.contract import ROOT, decode


def read_local(folder: Path, name: str) -> dict:
    # Use a private service directory outside the checkout and keep rotation atomic.
    if (
        not folder.is_absolute()
        or folder.resolve(strict=True) != folder
        or folder.is_relative_to(ROOT)
        or name not in {"endpoint.json", "identity.json"}
    ):
        raise PermissionError("unsafe_settings")
    directory = folder.stat()
    if directory.st_uid != os.getuid() or directory.st_mode & 0o077:
        raise PermissionError("unsafe_directory")
    descriptor = os.open(folder / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as file:
        info = os.fstat(file.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
            or info.st_mode & 0o077
            or info.st_nlink != 1
        ):
            raise PermissionError("unsafe_settings")
        raw = file.read(4097)
        after = (folder / name).lstat()
        if not os.path.samestat(info, after) or after.st_ctime_ns != info.st_ctime_ns:
            raise PermissionError("changed_settings")
        doc = decode(raw, 4096)
        if type(doc) is not dict:
            raise ValueError("invalid_settings")
        return doc


def credential(folder: Path) -> Credential:
    data = read_local(folder, "identity.json")
    if set(data) != {"token", "expires_at"} or type(data["expires_at"]) is not str:
        raise ValueError("invalid_identity")
    expires = datetime.fromisoformat(data["expires_at"])
    # MAC-R08-001 only. An earlier TLS expiry cannot legitimize an overlong bearer.
    if expires.utcoffset() is None or not 1 <= (expires - datetime.now(UTC)).total_seconds() <= 900:
        raise PermissionError("pairing_expiry")
    return Credential(data["token"], expires)


def configured(folder: Path, *, guard: Callable[[], None] | None = None):
    config = read_local(folder, "endpoint.json")
    if set(config) != {"enabled", "address", "port", "protocol"} or (
        config["enabled"] is not True or config["protocol"] != "MAC-R08-001"
    ):
        raise PermissionError("route_disabled")
    endpoint = Endpoint(
        config["address"],
        config["port"],
        folder / "root.crt",
        folder / "worker.crt",
        folder / "worker.key",
    )

    def service():
        # Revocation or a changed destination retires this client even with a valid bearer.
        current = read_local(folder, "endpoint.json")
        if current != config or current["enabled"] is not True or type(current["port"]) is not int:
            raise PermissionError("route_disabled")
        identity = credential(folder)
        if guard is not None:
            guard()
        return identity

    return Client(endpoint, service)


@contextmanager
def pairing(folder: Path, active: Callable[[], bool]):
    """Fence the whole five-call sequence, including recording its provisional receipt."""
    names = ("endpoint.json", "identity.json", "root.crt", "worker.crt", "worker.key")

    def revision():
        files = [(folder / name).lstat() for name in names]
        return tuple((info.st_dev, info.st_ino, info.st_ctime_ns) for info in files)

    original = revision()
    identity = credential(folder)

    def guard():
        if active() is not True or revision() != original:
            raise PermissionError("pairing_retired")
        identity.authorization()

    guard()
    client = configured(folder, guard=guard)
    guard()
    yield client
    if client.unsettled is not None:
        raise Unavailable("reconciliation_required")
    guard()


async def smoke(client: Client) -> int:
    # A single correlation and attempt budget across readiness and all four cases.
    turn = TurnBudget(uuid4(), monotonic() + 15)
    await client.health(turn)
    for expected, key in enumerate(FIXTURES, start=1):
        if turn.attempts != expected:
            raise Unavailable("unexpected_transport_count")
        await client.fixture(turn, key)
    if turn.attempts != 5:
        raise Unavailable("unexpected_transport_count")
    return turn.attempts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--service-directory", type=Path)
    args = parser.parse_args()
    if args.service_directory is None:
        print("DISABLED R08 private synthetic check")
        return 0

    def enabled():
        return read_local(args.service_directory, "endpoint.json").get("enabled") is True

    try:
        with pairing(args.service_directory, enabled) as client:
            attempts = asyncio.run(smoke(client))
    except (OSError, TypeError, ValueError, Unavailable):
        print("FAIL R08 private check. Reconcile any outstanding request before repeating.")
        return 1
    print(
        f"PASS R08 authenticated fixture service. Four verified proposals in {attempts} total transports."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
