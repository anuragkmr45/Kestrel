"""Exercise R03 through an ephemeral, authenticated IPv4 loopback fixture. No live model."""
from contextlib import contextmanager
import http.client
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
from time import monotonic_ns
from uuid import uuid4

from . import fixture
from .trace import Collector, HEADER, MAX_DURATION_MS, Span, correlation

REPLAY_ID = "34c76e6c-83ef-43f1-84ab-e62357061438"


def tls_pair(folder: Path):
    """One-use test PKI. No trust-store writes and no certificates in the checkout."""
    openssl = shutil.which("openssl")
    if os.name == "nt" and not openssl:
        git_openssl = Path(os.environ["ProgramFiles"]) / "Git/usr/bin/openssl.exe"
        if git_openssl.is_file():
            openssl = str(git_openssl)
    if not openssl:
        raise RuntimeError("Use the checks container or a reviewed local OpenSSL 3 binary")

    def run(*args):
        subprocess.run([openssl, *args], cwd=folder, check=True, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=10)

    key = ("-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-noenc")
    run("req", "-x509", *key, "-days", "1", "-subj", "/CN=Kestrel synthetic test CA",
        "-addext", "basicConstraints=critical,CA:TRUE,pathlen:0", "-addext",
        "keyUsage=critical,keyCertSign,cRLSign", "-out", "ca.crt", "-keyout", "ca.key")
    for name, usage, san in (("server", "serverAuth", "IP:127.0.0.1"),
                             ("client", "clientAuth", "DNS:worker.test")):
        run("req", "-new", *key, "-subj", f"/CN={name}.test", "-keyout", name + ".key",
            "-out", name + ".csr")
        (folder / "extensions").write_text(
            "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
            f"extendedKeyUsage={usage}\nsubjectAltName={san}\n", encoding="ascii")
        run("x509", "-req", "-in", name + ".csr", "-CA", "ca.crt", "-CAkey", "ca.key",
            "-CAcreateserial", "-days", "1", "-extfile", "extensions", "-out", name + ".crt")

    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    client = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    for name, ctx in (("client", client), ("server", server)):
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.verify_mode = ssl.CERT_REQUIRED
        ctx.load_verify_locations(cafile=str(folder / "ca.crt"))
        ctx.load_cert_chain(folder / (name + ".crt"), folder / (name + ".key"))
    return server, client


class LocalServer(HTTPServer):
    """One short probe at a time. Never intended to face the LAN."""
    request_queue_size = 4
    allow_reuse_address = False

    def get_request(self):
        raw, address = super().get_request()
        try:
            raw.settimeout(2)
            return self.tls.wrap_socket(raw, server_side=True), address
        except BaseException:
            raw.close()
            raise

    def handle_error(self, request, client_address):
        # Avoid the standard traceback and source address on the stderr path.
        self.failed = True


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # The default access and error log includes caller-controlled request material.

    def send_error(self, code, *args, **kwargs):
        self.reply(code, {"error": "invalid_request"}, str(uuid4()))

    def reply(self, status, data, key):
        self.close_connection = True
        body = fixture.encode(data)
        self.send_response_only(status)
        self.send_header(HEADER, key)
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        if status == 401:
            self.send_header("WWW-Authenticate", "Bearer")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def one(self, name):
        values = self.headers.get_all(name, [])
        return values[0] if len(values) == 1 else ""

    def execute(self):
        if self.command == "GET" and self.path == "/health":
            return {"model": fixture.ALIAS, "fixtures": len(fixture.FIXTURES), "synthetic": True}
        if self.command != "POST" or self.path != "/v1/chat/completions":
            raise fixture.Rejected("not_found", 404)
        if ("Content-Encoding" in self.headers or "Transfer-Encoding" in self.headers
                or self.one("Content-Type").lower().replace(" ", "")
                not in {"application/json", "application/json;charset=utf-8"}):
            raise fixture.Rejected("media_type", 415)
        length = self.one("Content-Length")
        if not re.fullmatch(r"[0-9]{1,10}", length):
            raise fixture.Rejected("invalid_length", 400)
        size = int(length)
        if size > fixture.MAX_BODY:
            raise fixture.Rejected("payload_too_large", 413)
        body = self.rfile.read(size)
        if len(body) != size:
            raise fixture.Rejected("invalid_length", 400)
        return fixture.complete(fixture.decode(body))

    def dispatch(self):
        start = monotonic_ns()
        key = str(uuid4())
        stage = "health" if self.path == "/health" else "execute"
        outcome = "unavailable"
        try:
            auth = self.one("Authorization")
            if ("?" in self.path or not auth.isascii()
                    or not secrets.compare_digest(auth, "Bearer " + self.server.token)):
                raise fixture.Rejected("unauthenticated", 401)
            if HEADER in self.headers:
                try:
                    key = correlation(self.one(HEADER))
                except ValueError:
                    raise fixture.Rejected("invalid_correlation", 400) from None
            result = self.execute()
            self.reply(200, result, key)
            outcome = "ok"
        except fixture.Rejected as exc:
            outcome = "denied" if exc.status == 401 else "invalid"
            self.reply(exc.status, {"error": exc.code}, key)
        except TimeoutError:
            outcome = "timeout"
        except (ConnectionError, ssl.SSLError):
            outcome = "cancelled"
        finally:
            elapsed = min(MAX_DURATION_MS, (monotonic_ns() - start) // 1_000_000)
            self.server.traces.emit(Span(key, stage, outcome, elapsed))

    do_POST = dispatch
    do_GET = dispatch


@contextmanager
def loopback():
    if Path(tempfile.gettempdir()).resolve().is_relative_to(fixture.ROOT):
        raise RuntimeError("Place temporary test keys outside the repository")
    with tempfile.TemporaryDirectory(prefix="kestrel-pki-") as folder:
        server_tls, client_tls = tls_pair(Path(folder))
    # Contexts have loaded the short-lived credentials. No test key remains on disk.
    with LocalServer(("127.0.0.1", 0), Handler) as server:
        server.tls = server_tls
        server.token = secrets.token_hex(32)
        server.traces = Collector()
        server.failed = False
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            yield server, client_tls
        finally:
            server.shutdown()
            thread.join(3)
            if thread.is_alive() or server.failed:
                raise RuntimeError("Synthetic service failure")


def exchange(server, client, body=None, *, key=None, token=None, headers=None, path=None):
    conn = http.client.HTTPSConnection(*server.server_address, context=client, timeout=3)
    auth = server.token if token is None else token
    request_headers = {"Authorization": "Bearer " + auth, HEADER: key or str(uuid4()),
                       "Content-Type": "application/json"} | (headers or {})
    try:
        conn.request("GET" if body is None else "POST",
                     path or ("/health" if body is None else "/v1/chat/completions"),
                     body=body, headers=request_headers)
        res = conn.getresponse()
        return res.status, dict(res.headers), res.read(fixture.MAX_BODY + 1)
    finally:
        conn.close()


def probe(key):
    with loopback() as (server, client):
        data = fixture.request()
        status, headers, response = exchange(server, client, fixture.encode(data), key=key)
        if status != 200 or headers.get(HEADER) != key:
            raise RuntimeError("Correlation failed")
        fixture.verify(data, response)
        bad = secrets.token_hex(16)
        status, _, _ = exchange(server, client, fixture.encode(fixture.request(bad)))
        if status != 422 or exchange(server, client, token=bad)[0] != 401:
            raise RuntimeError("Negative case failed")
    encoded = server.traces.encode()
    markers = (bad, server.token, "fixture:", "user", "assistant", "content", "period")
    if any(marker.encode() in encoded for marker in markers):
        raise RuntimeError("Redaction failed")
    rows = server.traces.export()
    if [row["outcome"] for row in rows] != ["ok", "invalid", "denied"] or rows[0]["correlation_id"] != key:
        raise RuntimeError("Incomplete evidence")
    return rows


def paired_event(mac_lines):
    """Validate two reviewed data records, then return only the successful local event."""
    if len(mac_lines) != 2:
        raise ValueError("expected two records")
    for raw, stage in zip(mac_lines, ("accepted", "resolve"), strict=True):
        row = fixture.decode(raw, limit=256)
        duration = row.get("duration_ms")
        if (type(duration) is not int or not 0 <= duration <= MAX_DURATION_MS or
                row != {"correlation_id": REPLAY_ID, "stage": stage, "outcome": "ok",
                        "duration_ms": duration}):
            raise ValueError("Mac fixture mismatch")
    result = probe(REPLAY_ID)[0]
    if result["stage"] != "execute":
        raise ValueError("Windows fixture mismatch")
    return result


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--correlation-id", type=correlation, default=str(uuid4()))
    mode.add_argument("--match-mac", action="store_true", help="Read the two reviewed v1 event lines on stdin")
    args = parser.parse_args()
    if args.match_mac:
        data = sys.stdin.buffer.read(517)
        try:
            if len(data) > 516:
                raise ValueError("oversize")
            print(fixture.encode(paired_event(data.splitlines())).decode("ascii"))
        except ValueError:
            sys.exit("Rejected synthetic trace exchange")
    else:
        print(json.dumps(probe(args.correlation_id), indent=2))
