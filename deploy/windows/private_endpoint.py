"""Operator-controlled, time-bounded Windows pairing service. No implicit network access."""
import argparse
import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import ssl
import stat
import subprocess
import sys
from time import monotonic, time

from . import fixture, gateway, identity_store, observations, pilot_gates, runtime_log
from .offline_checks import require

FILES = identity_store.FILES
CONFIG = {"protocol", "enabled", "address", "source", "port", "worker"}
WORKER = "worker.kestrel.test"
MODEL_WORKER = "model-worker.test"
PAIRING_SECONDS = 15 * 60
EXTENSIONS = "subjectAltName,extendedKeyUsage,basicConstraints,keyUsage"


def leaf_scope(raw, *, name, role):
    """OpenSSL has validated the chain. Enforce the narrower single-role development profile."""
    lines = [line.strip() for line in raw.decode("ascii").splitlines()]
    require(len(lines) == 8, "leaf_extensions")
    pairs = {key.removesuffix(" critical"): value for key, value in zip(lines[::2], lines[1::2])}
    require(pairs == {"X509v3 Basic Constraints:": "CA:FALSE",
                      "X509v3 Extended Key Usage:": role,
                      "X509v3 Key Usage:": "Digital Signature",
                      "X509v3 Subject Alternative Name:": name}, "leaf_scope")


def server_extensions(raw, address):
    """Use the same complete profile for the original request and the returned server leaf."""
    try:
        leaf_scope(raw, name="IP Address:" + address, role="TLS Web Server Authentication")
    except ValueError:
        raise ValueError("server_scope") from None


def check_model_lifetime(start, end):
    """The pairing allowance includes any issuer clock allowance on the leaf."""
    require(start <= time() < end and end - start <= PAIRING_SECONDS, "model_certificate_lifetime")


class ClientScope:
    """One already authenticated leaf for a short operator window. Keep its bytes in memory only."""

    def __init__(self, openssl, worker):
        self.openssl, self.worker = openssl, worker
        self.lock = asyncio.Lock()
        self.leaf = None
        self.expires = self.deadline = 0

    def _profile(self, der):
        report = subprocess.run([str(self.openssl), "x509", "-inform", "DER", "-noout", "-ext", EXTENSIONS],
                                input=der, capture_output=True, shell=False, check=True, timeout=1)
        leaf_scope(report.stdout, name="DNS:" + self.worker, role="TLS Web Client Authentication")

    async def bind(self, session):
        """After strict TLS, DNS and bearer checks, bind only the first successful client profile."""
        try:
            der = session.getpeercert(binary_form=True)
            require(type(der) is bytes and 0 < len(der) <= 16384, "worker_leaf")
            async with self.lock:
                if self.leaf is None:
                    expires = ssl.cert_time_to_seconds(session.getpeercert()["notAfter"])
                    require(expires > time(), "worker_expiry")
                    if self.worker == MODEL_WORKER:
                        start = ssl.cert_time_to_seconds(session.getpeercert()["notBefore"])
                        check_model_lifetime(start, expires)
                    await asyncio.to_thread(self._profile, der)
                    self.expires = expires
                    self.deadline = monotonic() + expires - time()
                    self.leaf = der
                require(der == self.leaf, "changed_worker")
            self.check()
        except (KeyError, OSError, ValueError, TypeError, subprocess.SubprocessError):
            raise fixture.Rejected("unauthenticated", 401) from None

    def check(self):
        # The certificate can expire while a request is queued or a model is generating.
        if self.leaf is None or time() >= self.expires or monotonic() >= self.deadline:
            raise fixture.Rejected("unauthenticated", 401)


@dataclass(frozen=True, repr=False)
class Settings:
    address: str
    source: str
    port: int
    identity: gateway.ServiceIdentity
    expires_at: datetime
    tls: ssl.SSLContext
    client_scope: ClientScope | None = None


def check_config(config, model):
    protocol = "MAC-K21-002" if model else "MAC-R08-001"
    require(type(model) is bool and set(config) == CONFIG and config["enabled"] is True
            and config["protocol"] == protocol, "disabled")
    require(config["worker"] == (MODEL_WORKER if model else WORKER), "worker_profile")
    gateway.private_pair(config["address"], config["source"], config["port"])


def parse(config, secret, now, *, model=False, valid_until=None):
    check_config(config, model)
    require(set(secret) == {"token", "expires_at"} and type(secret["expires_at"]) is str,
            "credential")
    expires = datetime.fromisoformat(secret["expires_at"])
    require(expires.utcoffset() is not None, "expiry")
    require(1 <= (expires - now).total_seconds() <= PAIRING_SECONDS and type(config["worker"]) is str,
            "expiry_or_worker")
    # A shorter certificate cannot make an overlong bearer acceptable.
    if valid_until is not None:
        expires = min(expires, valid_until)
    lifetime = (expires - now).total_seconds()
    require(lifetime >= 1, "certificate_expiry")
    return gateway.ServiceIdentity(secret["token"], config["worker"], lifetime=int(lifetime)), expires


@dataclass(frozen=True, slots=True, repr=False)
class FileStamp:
    """Private, in-memory comparisons only. Never export credential fingerprints."""
    metadata: tuple[int, ...]
    digest: bytes


def _read(item):
    """Check the opened file and its directory entry before accepting any of its bytes."""
    limit = 2048 if item.name.endswith(".json") else 16384

    def metadata(info):
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= limit
                and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                "invalid_private_file")
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns

    before = metadata(item.lstat())
    require(item.resolve(strict=True) == item, "invalid_private_file")
    with item.open("rb") as stream:
        require(metadata(os.fstat(stream.fileno())) == before, "store_changed")
        raw = stream.read(limit + 1)
        require(len(raw) == before[2] and metadata(os.fstat(stream.fileno())) == before, "store_changed")
    require(metadata(item.lstat()) == before, "store_changed")
    return FileStamp(before, sha256(raw).digest()), raw


def stamp(folder, *, model=False):
    names = identity_store.MODEL_FILES if model else FILES
    return tuple(_read(folder / name)[0] for name in names)


def verify_files(folder, expected, *, model=False):
    """Any directory entry at the stop marker withdraws access, even a broken link."""
    def running():
        try:
            (folder / "stop").lstat()
        except FileNotFoundError:
            return True
        return False

    require(running() and stamp(folder, model=model) == expected and running(), "withdrawn_window")


def _configuration_item(path, expected):
    observed, raw = _read(path)
    require(observed == expected, "store_changed")
    return fixture.decode(raw, 2048)


def server_material(folder, address, openssl, *, model=False):
    """Require one isolated issuer and one direct server leaf. Never outlive either."""
    _, _, root, cert, key = identity_store.MODEL_FILES if model else FILES

    def run(*args):
        return subprocess.run([str(openssl), *args], cwd=folder, capture_output=True,
                              timeout=5, check=True).stdout

    def expiry(name, error):
        # Loading a PEM bundle can admit additional trust or send unrelated certificates.
        # Compare the entire file against the one certificate parsed by OpenSSL.
        canonical = run("x509", "-in", name, "-outform", "PEM")
        require((folder / name).read_bytes().split() == canonical.split(), error)
        label, _, value = run("x509", "-in", name, "-noout", "-enddate").strip().partition(b"=")
        require(label == b"notAfter" and value.endswith(b" GMT"), "certificate_time")
        end = ssl.cert_time_to_seconds(value.decode("ascii"))
        if model and name == cert:
            start_label, _, start = run("x509", "-in", name, "-noout", "-startdate").strip().partition(b"=")
            require(start_label == b"notBefore" and start.endswith(b" GMT"), "certificate_time")
            check_model_lifetime(ssl.cert_time_to_seconds(start.decode("ascii")), end)
        return datetime.fromtimestamp(end, timezone.utc)

    run("verify", "-x509_strict", "-check_ss_sig", "-verify_depth", "0", "-trusted", root,
        "-purpose", "sslserver", "-verify_ip", address, cert)
    valid_until = min(expiry(root, "issuer_scope"), expiry(cert, "server_scope"))
    # Chain verification checks permitted use and a matching SAN. Restrict additional roles and names too.
    server_extensions(run("x509", "-in", cert, "-noout", "-ext", EXTENSIONS), address)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.verify_mode = ssl.CERT_REQUIRED
    tls.verify_flags |= ssl.VERIFY_X509_STRICT
    tls.load_verify_locations(cafile=str(folder / root))
    require(tls.cert_store_stats() == {"x509": 1, "x509_ca": 1, "crl": 0}, "issuer_scope")
    tls.load_cert_chain(folder / cert, folder / key, password=lambda: "")
    return tls, valid_until


def context(folder, address, openssl, *, model=False):
    """For enrollment verification only. Active services also need the certificate deadline."""
    return server_material(folder, address, openssl, model=model)[0]


def configured(*, model=False, trial=None):
    folder = identity_store.verify(model=model, trial=trial)
    before = stamp(folder, model=model)
    names = identity_store.MODEL_FILES if model else FILES
    config = _configuration_item(folder / names[0], before[0])
    check_config(config, model)
    identity_store.network(config["address"])
    secret = _configuration_item(folder / names[1], before[1])
    openssl = Path(os.environ["ProgramFiles"]) / "Git/usr/bin/openssl.exe"
    tls, deadline = server_material(folder, config["address"], openssl, model=model)
    identity, expires = parse(config, secret, datetime.now(timezone.utc), model=model, valid_until=deadline)
    require(stamp(folder, model=model) == before, "store_changed")
    scope = ClientScope(openssl, identity.worker)
    return Settings(config["address"], config["source"], config["port"], identity, expires, tls, scope), folder, before


async def serve(seconds):
    """No fault switches on the network. Only K05 deterministic fixtures are reachable."""
    pilot_gates.check("R08")
    require(type(seconds) is int and 1 <= seconds <= PAIRING_SECONDS, "bounded_window")
    settings, folder, expected = configured()
    require(not (folder / "stop").exists(), "operator_stop")
    service = Pairing(settings, folder, expected, monotonic() + seconds)
    require(service.open(), "withdrawn")
    async with service._listen(settings.tls, settings.address, settings.port, settings.source):
        print("Authenticated synthetic pairing window open.", flush=True)
        while service.open():
            if service.finished and not service.connections and not service.gate.active:
                break
            await asyncio.sleep(min(0.1, max(0.0, service.end - monotonic())))
    return service.report()


class Pairing(gateway.Gateway):
    """One MAC-R08-001 smoke turn. Never infer a complete peer run from a clean shutdown."""

    def __init__(self, settings, folder, expected, end):
        super().__init__(settings.identity, gateway.Synthetic(), waiting=0, client_scope=settings.client_scope)
        observations.Window(self, 256)
        self.folder, self.expected = folder, expected
        self.end, self.expires = end, settings.expires_at
        self.epoch = self.identity.epoch
        self.turn = None
        self.first = None
        self.sent = set()
        self.withdrawn = False

    @property
    def finished(self):
        return len(self.sent) == len(fixture.FIXTURES)

    def withdraw(self):
        self.withdrawn = True
        self.gate.available(False)

    def authorized(self):
        # The gate has already stopped at final accounting. Recheck the identity
        # and clock after synchronous file reads independently of admission.
        if self.withdrawn:
            return False
        try:
            verify_files(self.folder, self.expected)
            self.identity.check(self.epoch)
            require(monotonic() < self.end and datetime.now(timezone.utc) < self.expires, "withdrawn")
        except (OSError, ValueError):
            self.withdraw()
        return not self.withdrawn

    def open(self):
        if not self.gate.ready or self.accepted >= 256:
            self.withdraw()
        return self.authorized()

    def serial_fixture(self, request):
        """An ordered list of replies alone cannot establish that the calls were serial."""
        rows = self.observations.rows
        if (self.first is None or self.observations.dropped or self.accepted != len(rows)
                or not rows or rows[-1] is not request.observation or request.key != self.turn):
            return False
        # The only allowed prefix before health consists of unattributed denials.
        for row in rows[:self.first - 1]:
            if (row.turn is not None or not row.valid() or row.span.outcome != "denied"
                    or row.last_arrival >= self.first):
                return False
        prior = rows[self.first - 1:-1]
        return (1 <= len(prior) <= len(fixture.FIXTURES)
                and all(row.turn == self.turn and row.route == ("execute" if i else "health")
                        and row.valid() and row.span.outcome == "ok" and row.last_arrival == row.arrival
                        for i, row in enumerate(prior)))

    def current(self, request):
        super().current(request)
        if not self.open():
            raise fixture.Rejected("unavailable", 503)
        # Recheck at the header, body, dispatch and response boundaries. A span
        # is terminal only after sending finishes. Never advance on a failed write.
        if request.route == "POST /v1/chat/completions" and not self.serial_fixture(request):
            self.withdraw()
            raise fixture.Rejected("unavailable", 503)

    async def execute(self, request, reader, deadline):
        self.current(request)
        if request.route == "GET /health" and self.turn is None:
            self.turn = request.key
            self.first = self.accepted
            self.end = min(self.end, monotonic() + 15)
        if self.turn is not None and (request.key != self.turn or self.accepted - self.first >= 6):
            self.withdraw()
            raise fixture.Rejected("unavailable", 503)
        return await super().execute(request, reader, deadline)

    def prepare(self, request, payload, deadline):
        operation = super().prepare(request, payload, deadline)
        name = payload["messages"][0]["content"]
        if request.key != self.turn or name in self.sent:
            raise fixture.Rejected("unavailable", 503)

        async def once():
            if name in self.sent:
                raise fixture.Rejected("unavailable", 503)
            self.sent.add(name)
            return await operation()

        return once

    def report(self):
        rows = self.traces.export()
        require(not self.connections and not self.gate.active and not self.gate.depth
                and not self.traces.evicted and len(rows) == self.accepted, "reconcile")
        ok = [r for r in rows if r["outcome"] == "ok"]
        require(len(ok) == self.responses, "trace_mismatch")
        same = bool(ok) and all(r["correlation_id"] == self.turn for r in ok)
        stages = [r["stage"] for r in ok]
        evidence = self.observations.report(self)
        expected = [("health", "ok")] + [("execute", "ok")] * len(fixture.FIXTURES)
        complete = (not self.withdrawn and same and self.sent == set(fixture.FIXTURES)
                    and evidence["covered"] and not evidence["reconciliation_required"]
                    and self.observations.matches({self.turn: expected}, unattributed=len(rows) - len(ok))
                    and self.gate.dispatched == len(self.completed_ms) == len(self.sent)
                    and stages == ["health"] + ["execute"] * len(fixture.FIXTURES)
                    and all(r["outcome"] == "denied" for r in rows[:-len(ok)])
                    and rows[-len(ok):] == ok and self.authorized())
        return dict(requests=self.accepted, successes=self.responses, clean=True, smoke_complete=complete,
                    dispatches=self.gate.dispatched, cancelled=self.gate.cancelled,
                    trace_evictions=self.traces.evicted, successful_spans=len(ok),
                    denied=sum(r["outcome"] == "denied" for r in rows),
                    distinct_fixtures=len(self.sent), same_correlation=same, withdrawn=self.withdrawn)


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
            require(report["smoke_complete"], "incomplete_smoke")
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
