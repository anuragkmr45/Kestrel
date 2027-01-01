"""I03/I06. Rotate short-lived mTLS listeners without replacing the interactive 4B worker."""
import asyncio
from contextlib import ExitStack
from datetime import UTC, datetime
from hashlib import sha256
import os
import ssl
import subprocess
from time import monotonic, time
from uuid import UUID

from . import (continuous_control as control, dynamic_plan, enrollment, fixture, gateway,
               identity_store as store, model_service, observations, private_endpoint as endpoint,
               private_record, trace, worker_pipe)
from .gpu_kit import require


def fingerprint(data):
    return sha256(data).digest()


def public_certificate(value):
    require(type(value) is str and 0 < len(value) <= 16384, "credential_bound")
    der = ssl.PEM_cert_to_DER_cert(value)
    require(value.split() == ssl.DER_cert_to_PEM_cert(der).split(), "single_certificate")
    return fingerprint(der)


def issuer_key(openssl, pem):
    key = subprocess.run([str(openssl), "x509", "-pubkey", "-noout"], input=pem,
                         capture_output=True, shell=False, check=True, timeout=5).stdout
    require(key, "issuer_key")
    return fingerprint(key)


class Client(endpoint.ClientScope):
    """One client leaf per epoch. A prior leaf is ineligible even with a current bearer."""

    def __init__(self, openssl, seen, until):
        super().__init__(openssl, endpoint.MODEL_WORKER)
        self.seen = seen
        self.until = until

    def _profile(self, der):
        super()._profile(der)
        digest = fingerprint(der)
        require(digest not in self.seen, "retired_leaf")
        self.seen.add(digest)

    def check(self):
        super().check()
        if self.expires > self.until:
            raise fixture.Rejected("unauthenticated", 401)


class Credentials:
    """A protected CSR and key stay local. Public chains exist on disk only during validation."""

    def __init__(self, config, folder, owner, openssl, previous):
        endpoint.check_config(config, True)
        self.config, self.folder, self.owner, self.openssl = config, folder, owner, openssl
        self.previous = previous
        self.issuer = None
        self.leaves, self.bearers, self.clients = set(), set(), set()
        self.key = endpoint._read(folder / enrollment.MODEL_KEY)[0]
        self.csr = endpoint._read(folder / enrollment.MODEL_REQUEST)[1]

    def check(self):
        store.check_path(self.folder, self.owner, directory=True)
        for name in (enrollment.MODEL_KEY, enrollment.MODEL_REQUEST):
            store.check_path(self.folder / name, self.owner, directory=False)
        require(endpoint._read(self.folder / enrollment.MODEL_KEY)[0] == self.key
                and endpoint._read(self.folder / enrollment.MODEL_REQUEST)[1] == self.csr, "identity_changed")
        require(not any(os.path.lexists(self.folder / name) for name in (*store.MODEL_FILES[:2], "stop")),
                "inactive_required")

    @staticmethod
    def remove(item, stamp):
        require(endpoint._read(item)[0] == stamp, "foreign_file")
        item.unlink()

    def check_server(self):
        def run(*args):
            return subprocess.run([str(self.openssl), *args], cwd=self.folder, stdin=subprocess.DEVNULL,
                                  capture_output=True, shell=False, check=True, timeout=5).stdout

        root, leaf = store.MODEL_FILES[2:4]
        run("verify", "-trusted", root, "-check_ss_sig", "-x509_strict", root)
        require(run("req", "-in", enrollment.MODEL_REQUEST, "-pubkey", "-noout")
                == run("x509", "-in", leaf, "-pubkey", "-noout"), "subject_key")
        require(run("x509", "-in", leaf, "-subject", "-nameopt", "RFC2253", "-noout").strip()
                == b"subject=CN=" + enrollment.MODEL_SUBJECT, "subject")
        usage = run("x509", "-in", leaf, "-ext", "keyUsage", "-noout")
        require([s.strip() for s in usage.splitlines()] == [b"X509v3 Key Usage: critical", b"Digital Signature"],
                "critical_usage")

    def load(self, bundle, cutoff):
        self.check()
        require(type(bundle) is dict and set(bundle) == set(store.FILES[1:4]), "issuer_response")
        secret, root, leaf = (bundle[name] for name in store.FILES[1:4])
        require(type(secret) is dict and type(secret.get("token")) is str
                and gateway.TOKEN.fullmatch(secret["token"]), "credential")
        bearer = fingerprint(secret["token"].encode("ascii"))
        issuer, cert = public_certificate(root), public_certificate(leaf)
        require(issuer_key(self.openssl, root.encode("ascii")) not in self.previous
                and (self.issuer is None or issuer == self.issuer)
                and cert not in self.leaves and bearer not in self.bearers, "issuer_or_reuse")
        require(control.timestamp(secret["expires_at"]) <= cutoff, "overlong_authority")
        with ExitStack() as cleanup:
            for name, pem in zip(store.MODEL_FILES[2:4], (root, leaf), strict=True):
                path = self.folder / name
                with path.open("xb") as out:
                    out.write(pem.encode("ascii"))
                    out.flush()
                    os.fsync(out.fileno())
                stamp, raw = endpoint._read(path)
                require(raw == pem.encode("ascii"), "certificate_changed")
                cleanup.callback(self.remove, path, stamp)
                store.check_path(path, self.owner, directory=False)
            tls, until = endpoint.server_material(self.folder, self.config["address"], self.openssl, model=True)
            self.check_server()
            require(until.timestamp() <= cutoff, "overlong_leaf")
            tls.options |= ssl.OP_NO_TICKET
            tls.num_tickets = 0
            identity, expires = endpoint.parse(self.config, secret, datetime.now(UTC), model=True, valid_until=until)
        self.check()
        self.issuer = issuer
        self.leaves.add(cert)
        self.bearers.add(bearer)
        return endpoint.Settings(self.config["address"], self.config["source"], self.config["port"],
                                 identity, expires, tls, Client(self.openssl, self.clients, cutoff))


class Journal:
    """Exclusive, fsynced records under the checked service ACL. Never write questions or answers."""

    def __init__(self, folder, lease):
        self.folder, self.lease = folder, lease
        self.denied = self.errors = self.peak_waiting = 0

    def event(self, kind, key, **values):
        try:
            internal = UUID(trace.correlation(key)).hex
            private_record.record(self.folder, kind, internal,
                                  dict(epoch=self.lease.epoch, utc=control.utc(time()),
                                       phase="personal" if self.lease.start else "proof", **values))
        except Exception:
            self.lease.stop("evidence_failure")
            raise

    def seen(self, key):
        internal = UUID(trace.correlation(key)).hex
        return os.path.lexists(self.folder / ("cprobe-" + internal + ".json"))


class Listener(gateway.Gateway):
    """Per-credential listener. The worker, proof counters and replay journal span rotations."""

    def __init__(self, settings, backend, peaks, journal):
        super().__init__(settings.identity, backend, waiting=1, timeout_ms=model_service.TIMEOUT * 1000,
                         client_scope=settings.client_scope)
        self.journal, self.lease, self.peaks = journal, journal.lease, peaks
        self.pending = {}
        self.claimed = set()
        self.rejections = set()
        self.observations = self
        self.epoch = self.lease.epoch

    def begin(self):
        return observations.Attempt(self.accepted)

    def finish(self, row, span):
        # Called after the final post-drain credential check. This proves the Windows
        # boundary only. The application independently reconciles and authorizes SQL.
        if row.arrival not in self.claimed:
            self.journal.denied += 1
            return
        self.claimed.remove(row.arrival)
        rejected = row.arrival in self.rejections
        self.rejections.discard(row.arrival)
        self.journal.peak_waiting = max(self.journal.peak_waiting, self.gate.peak_waiting)
        try:
            is_probe = row.route == "health"
            self.journal.event("chealth" if is_probe else "cfinish", row.turn, outcome=span.outcome,
                               duration_ms=span.duration_ms,
                               wait_ms=None if row.wait_ms is None else round(row.wait_ms))
            if span.outcome == "ok":
                if is_probe:
                    self.pending[row.turn] = monotonic() + self.timeout
                    self.lease.health += 1
                else:
                    self.lease.success(row.turn, rejected=rejected)
            else:
                self.journal.errors += 1
        except Exception:
            self.lease.stop("unreconciled_response")
            self.gate.available(False)

    def idle(self):
        self.pending = {k: v for k, v in self.pending.items() if v > monotonic()}
        return not (self.connections or self.pending or self.claimed or self.gate.active or self.gate.depth
                    or self.gate.running or self.gate.uncertain or self.backend.generating)

    def current(self, request):
        super().current(request)
        try:
            self.lease.check()
            model_service.healthy(self.backend, self.peaks)
            require(self.epoch == self.lease.epoch and self.gate.ready
                    and private_record.external_id(self.backend.run_id) == self.lease.run_id, "stale_epoch")
        except ValueError:
            raise fixture.Rejected("unavailable", 503) from None

    async def execute(self, request, reader, deadline):
        self.current(request)
        key = request.key
        if request.route == "GET /health":
            self.idle()
            if key == self.lease.run_id or self.journal.seen(key):
                raise fixture.Rejected("invalid_correlation", 400)
            if (not self.gate.has_capacity or len(self.pending) + len(self.claimed) >= 2
                    or (self.lease.start is None and self.lease.health >= self.epoch)):
                raise fixture.Rejected("capacity", 429)
            self.journal.event("cprobe", key)
        elif request.route == "POST /v1/chat/completions" and self.pending.pop(key, 0) > monotonic():
            self.journal.event("cadmit", key)
        else:
            raise fixture.Rejected("invalid_correlation", 400)
        self.claimed.add(request.observation.arrival)
        try:
            return await super().execute(request, reader, deadline)
        except worker_pipe.InvalidPlan as exc:
            # Only a matched negative engine response can take this path. The gate
            # has settled. Gateway.handle still checks identity before and after drain.
            if self.lease.start is None or request.route != "POST /v1/chat/completions":
                raise
            self.current(request)
            if asyncio.get_running_loop().time() >= deadline:
                raise TimeoutError from None
            self.journal.event("creject", key, category=exc.category)
            self.rejections.add(request.observation.arrival)
            return dict(status="rejected", reason="invalid_plan",
                        usage=dict(prompt_tokens=exc.prompt, completion_tokens=exc.generated,
                                   total_tokens=exc.prompt + exc.generated))

    def prepare(self, request, payload, deadline):
        def first(**counters):
            self.journal.event("cfirst", request.key, **counters)

        action = self.backend.prepare(payload, on_first=first)

        async def generate():
            try:
                async with asyncio.timeout_at(deadline):
                    result = await action()
                model_service.last_stat(self.backend, 1, result["usage"]["prompt_tokens"])
                dynamic_plan.verify(payload, result, self.backend.stats[-1])
                return result
            finally:
                if len(self.backend.stats) == 1 and not self.backend.stats_dropped:
                    row = self.backend.stats[-1]
                    self.journal.event("cengine", request.key, **row)

        async def once():
            self.current(request)
            # The admission gate owns the pipe until settlement. One observation
            # per operation, retained on disk before the bounded deque is reused.
            self.backend.stats.clear()
            self.journal.event("cdispatch", request.key, sequence=self.lease.dispatches + 1, first_required=True)
            self.lease.dispatches += 1
            job = asyncio.create_task(generate())
            try:
                return await asyncio.shield(job)
            except asyncio.CancelledError:
                # Disconnected clients never get a second attempt. Drain a bounded
                # original command without losing framing for the next conversation.
                if self.lease.reason is not None:
                    job.cancel()
                await asyncio.gather(job, return_exceptions=True)
                raise

        return once
