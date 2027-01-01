"""Local health checks. No HTTP payloads or identifiers in process output."""

import os
import socket
import sys
from pathlib import Path
from time import monotonic

HTTP = "/run/kestrel/http/api.sock"
PULSE = Path("/tmp/kestrel-worker-ready")


def request(path, route):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(3)
        s.connect(path)
        s.sendall(
            f"GET {route} HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n".encode("ascii")
        )
        return s.makefile("rb").readline(128).startswith(b"HTTP/1.1 200 ")


def check(service):
    if service == "api":
        return request(HTTP, "/readyz")
    if service == "worker":
        return (
            PULSE.is_file()
            and PULSE.stat().st_uid == os.getuid()
            and 0 <= monotonic() - float(PULSE.read_text()) < 20
        )
    return False


if __name__ == "__main__":
    try:
        ok = check(*sys.argv[1:])
    except Exception:
        ok = False
    raise SystemExit(0 if ok else 1)
