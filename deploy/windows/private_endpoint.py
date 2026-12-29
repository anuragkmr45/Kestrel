"""Operator-controlled, time-bounded Windows pairing service. No implicit network access."""
import argparse
import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys

from . import fixture, gateway, identity_store, pilot_gates, runtime_log
from .offline_checks import require

FILES = identity_store.FILES
CONFIG = {"protocol", "enabled", "address", "source", "port", "worker"}


@dataclass(frozen=True, repr=False)
class Settings:
    address: str
    source: str
    port: int
    identity: gateway.ServiceIdentity
    expires_at: datetime
    tls: ssl.SSLContext


def check_config(config, model):
    protocol = "MAC-K21-002" if model else "MAC-R08-001"
    require(type(model) is bool and set(config) == CONFIG and config["enabled"] is True
            and config["protocol"] == protocol, "disabled")
    gateway.private_pair(config["address"], config["source"], config["port"])


def parse(config, secret, now, *, model=False):
    check_config(config, model)
    require(set(secret) == {"token", "expires_at"} and type(secret["expires_at"]) is str,
            "credential")
    expires = datetime.fromisoformat(secret["expires_at"])
    require(expires.utcoffset() is not None, "expiry")
    lifetime = (expires - now).total_seconds()
    require(1 <= lifetime <= 3600 and type(config["worker"]) is str, "expiry_or_worker")
    return gateway.ServiceIdentity(secret["token"], config["worker"], lifetime=int(lifetime)), expires


def stamp(folder, *, model=False):
    result = []
    for name in identity_store.MODEL_FILES if model else FILES:
        item = folder / name
        info = item.stat()
        require(item.is_file() and item.resolve() == item and info.st_nlink == 1
                and 0 < info.st_size <= (2048 if name.endswith(".json") else 16384),
                "invalid_private_file")
        result.append((info.st_ino, info.st_size, info.st_mtime_ns))
    return result


def context(folder, address, openssl, *, model=False):
    """Require certificates rooted at the isolated issuer and an exact server IP SAN."""
    _, _, root, cert, key = identity_store.MODEL_FILES if model else FILES
    subprocess.run([str(openssl), "verify", "-trusted", root, "-purpose", "sslserver",
                    "-verify_ip", address, cert], cwd=folder, capture_output=True,
                   timeout=5, check=True)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.verify_mode = ssl.CERT_REQUIRED
    tls.load_verify_locations(cafile=str(folder / root))
    tls.load_cert_chain(folder / cert, folder / key, password=lambda: "")
    return tls


def configured(*, model=False):
    folder = identity_store.verify(model=model)
    before = stamp(folder, model=model)
    names = identity_store.MODEL_FILES if model else FILES
    config = fixture.decode((folder / names[0]).read_bytes(), 2048)
    check_config(config, model)
    identity_store.network(config["address"])
    secret = fixture.decode((folder / names[1]).read_bytes(), 2048)
    identity, expires = parse(config, secret, datetime.now(timezone.utc), model=model)
    openssl = Path(os.environ["ProgramFiles"]) / "Git/usr/bin/openssl.exe"
    tls = context(folder, config["address"], openssl, model=model)
    require(stamp(folder, model=model) == before, "store_changed")
    return Settings(config["address"], config["source"], config["port"], identity, expires, tls), folder, before


async def serve(seconds):
    """No fault switches on the network. Only K05 deterministic fixtures are reachable."""
    pilot_gates.check("R08")
    require(type(seconds) is int and 1 <= seconds <= 900, "bounded_window")
    settings, folder, expected = configured()
    require(not (folder / "stop").exists(), "operator_stop")
    service = gateway.Gateway(settings.identity, gateway.Synthetic(), waiting=0)
    settings.identity.check(settings.identity.epoch)
    loop = asyncio.get_running_loop()
    end = loop.time() + seconds
    async with service._listen(settings.tls, settings.address, settings.port, settings.source):
        print("Authenticated synthetic pairing window open.", flush=True)
        while loop.time() < end:
            if (datetime.now(timezone.utc) >= settings.expires_at
                    or (folder / "stop").exists() or stamp(folder) != expected):
                break
            await asyncio.sleep(min(0.25, max(0.0, end - loop.time())))
    require(not service.connections and not service.gate.active and not service.gate.depth, "reconcile")
    rows = service.traces.export()
    return {"requests": service.accepted, "successes": service.responses, "clean": True,
            "dispatches": service.gate.dispatched, "cancelled": service.gate.cancelled,
            "trace_evictions": service.traces.evicted,
            "successful_spans": sum(span["outcome"] == "ok" for span in rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--inventory", action="store_true", help="Check folder and count candidates without secrets")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--serve-seconds", type=int)
    args = parser.parse_args()
    if args.inventory:
        print(json.dumps(identity_store.inventory(), sort_keys=True))
    elif args.serve_seconds is not None:
        with runtime_log.measure("r08_pair"):
            report = asyncio.run(serve(args.serve_seconds))
        print(json.dumps(report, sort_keys=True))
    elif args.check:
        configured()
        print("Private configuration verified. Listener disabled.")
    else:
        print("Disabled. No identity accessed and no listener started.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, RuntimeError, subprocess.SubprocessError, KeyboardInterrupt):
        sys.exit("Private endpoint closed. Review prerequisites, identity and outstanding work before retry.")
