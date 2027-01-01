"""One synthetic Superset sandbox. No IP listeners or Internet route."""

import fcntl
import json
import logging
import os
import runpy
import secrets
import signal
import socket
import ssl
import sys
import tempfile
import traceback
from importlib.metadata import version
from pathlib import Path

ROOT = Path("/opt/kestrel")
PRIVATE = Path("/run/kestrel/bi-private")
CLIENT = Path("/run/kestrel/bi-client")
SOCKET = CLIENT / "bi.sock"


def write(path, value, mode):
    temp = path.parent / ("." + secrets.token_hex(16))
    with temp.open("xb") as target:
        target.write(value)
        target.flush()
        os.fsync(target.fileno())
    temp.chmod(mode)
    temp.replace(path)


def health():
    ctx = ssl.create_default_context(cafile=CLIENT / "issuer.crt")
    ctx.load_cert_chain(CLIENT / "worker.crt", CLIENT / "worker.key")
    with socket.socket(socket.AF_UNIX) as raw:
        raw.settimeout(3)
        raw.connect(str(SOCKET))
        with ctx.wrap_socket(raw, server_hostname="127.0.0.1") as s:
            s.sendall(b"GET /api/v1/me/ HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
            line = s.makefile("rb").readline(128)
            if line.split()[1] != b"401":
                raise RuntimeError("Missing authenticated service")


def run():
    from superset.app import create_app
    from werkzeug.serving import make_server

    stopping = False

    def stop(*_args):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    if (
        os.environ.get("KESTREL_BI") != "compose_synthetic"
        or os.getuid() != 1000
        or not sys.flags.isolated
        or version("apache-superset") != "6.1.0"
        or version("psycopg2-binary") != "2.9.9"
    ):
        raise RuntimeError("Invalid lab configuration")
    for folder in (PRIVATE, CLIENT):
        if folder.is_symlink() or folder.stat().st_uid != 1000 or folder.stat().st_mode & 0o027:
            raise RuntimeError("Unexpected volume")
    private_key = PRIVATE / "key"
    logins = PRIVATE / "identities"
    lab = runpy.run_path(str(ROOT / "lab.py"))
    with (PRIVATE / "server.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not private_key.exists() and not logins.exists():
            write(private_key, secrets.token_urlsafe(64).encode(), 0o600)
            write(logins, json.dumps([secrets.token_urlsafe(48) for _ in range(2)]).encode(), 0o600)
        passwords = json.loads(logins.read_bytes())
        app = create_app()
        db, dataset, chart = lab["prepare"](app, passwords)
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            runpy.run_path(str(ROOT / "lab_tls.py"))["issue"](directory)
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            ctx.verify_mode = ssl.CERT_REQUIRED
            ctx.load_verify_locations(cafile=directory / "issuer.crt")
            ctx.load_cert_chain(directory / "peer.crt", directory / "peer.key")
            for file in ("issuer.crt", "worker.crt", "worker.key"):
                write(CLIENT / file, (directory / file).read_bytes(), 0o640)
        wrapped = lab["limited"](app, dataset, chart, local="<local>")
        with make_server("unix://" + str(SOCKET), 0, wrapped, ssl_context=ctx) as server:
            SOCKET.chmod(0o660)
            write(
                CLIENT / "binding",
                json.dumps(
                    {
                        "deployment": secrets.token_hex(16),
                        "ids": [db, dataset, chart],
                        "identities": passwords,
                    }
                ).encode(),
                0o640,
            )
            server.timeout = 0.25
            while not stopping:
                server.handle_request()


if __name__ == "__main__":
    os.umask(0o077)
    logging.disable(logging.CRITICAL)
    # Keep migrations, framework logs, SQL, secrets and HTTP bodies out of the service log.
    status = os.fdopen(os.dup(1), "w")
    with open(os.devnull, "w") as devnull:
        os.dup2(devnull.fileno(), 1)
        os.dup2(devnull.fileno(), 2)
    try:
        if sys.argv[1:] == ["health"]:
            health()
        elif not sys.argv[1:]:
            run()
        else:
            raise ValueError("Unknown command")
    except BaseException as exc:
        frames = traceback.extract_tb(exc.__traceback__)[-4:]
        print(
            "BI unavailable",
            type(exc).__name__,
            [(Path(f.filename).name, f.lineno) for f in frames],
            file=status,
            flush=True,
        )
        sys.exit(1)
