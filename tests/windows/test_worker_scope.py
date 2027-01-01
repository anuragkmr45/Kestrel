"""Isolated single-role mTLS checks with disposable leaves. Never touches the operator store."""
import asyncio
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import secrets
import shutil
import ssl
import subprocess
import tempfile
from time import monotonic
import unittest
from unittest.mock import patch
from uuid import uuid4

from deploy.windows import fixture, gateway, loopback_client, private_endpoint as endpoint, trace_probe


def client(folder, openssl, *, role="clientAuth", usage="digitalSignature", extra="", expired=False):
    """Reissue only the disposable test leaf. Each call returns an independent client context."""
    profile = ("basicConstraints=critical,CA:FALSE\nkeyUsage=critical," + usage + "\n"
               "extendedKeyUsage=" + role + "\nsubjectAltName=DNS:" + endpoint.WORKER + extra + "\n")
    if expired:
        # Use explicit dates instead of changing the clock on either host.
        (folder / "index").touch(exist_ok=False)
        (folder / "test.cnf").write_text(
            "[ca]\ndefault_ca=local\n[local]\ndatabase=index\nserial=serial\nnew_certs_dir=.\ncertificate=ca.crt\n"
            "private_key=ca.key\ndefault_md=sha256\npolicy=policy\n[policy]\ncommonName=supplied\n"
            "[leaf]\n" + profile, encoding="ascii")
        command = ["ca", "-config", "test.cnf", "-batch", "-rand_serial", "-notext", "-extensions", "leaf",
                   "-startdate", "200101000000Z", "-enddate", "200102000000Z"]
    else:
        (folder / "scope").write_text(profile, encoding="ascii")
        command = ["x509", "-req", "-CA", "ca.crt", "-CAkey", "ca.key",
                   "-CAcreateserial", "-days", "1", "-extfile", "scope"]
    subprocess.run([openssl, *command, "-in", "client.csr", "-out", "worker.crt"],
                   cwd=folder, stdin=subprocess.DEVNULL, timeout=5, check=True, capture_output=True)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.verify_flags |= ssl.VERIFY_X509_STRICT
    ctx.hostname_checks_common_name = False
    ctx.load_verify_locations(cafile=str(folder / "ca.crt"))
    ctx.load_cert_chain(folder / "worker.crt", folder / "client.key")
    return ctx


class WorkerScope(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.assertFalse(self.folder.is_relative_to(fixture.ROOT))
        self.openssl = shutil.which("openssl")
        if os.name == "nt" and not self.openssl:
            self.openssl = Path(os.environ["ProgramFiles"]) / "Git/usr/bin/openssl.exe"
        _, self.other = await asyncio.to_thread(trace_probe.tls_pair, self.folder)
        shutil.copyfile(self.folder / "ca.crt", self.folder / "root.crt")
        self.server = await asyncio.to_thread(endpoint.context, self.folder, "127.0.0.1", self.openssl)
        for item in ("endpoint.json", "identity.json"):
            (self.folder / item).write_bytes(b"isolated")
        self.token = secrets.token_hex(32)
        self.key = str(uuid4())
        self.primary = await self.issue()

    async def issue(self, **kwargs):
        return await asyncio.to_thread(client, self.folder, self.openssl, **kwargs)

    def window(self):
        self.scope = endpoint.ClientScope(self.openssl, endpoint.WORKER)
        settings = endpoint.Settings("127.0.0.1", "127.0.0.1", 0,
                                     gateway.ServiceIdentity(self.token, endpoint.WORKER),
                                     datetime.now(timezone.utc) + timedelta(minutes=5), self.server, self.scope)
        return endpoint.Pairing(settings, self.folder, endpoint.stamp(self.folder), monotonic() + 30)

    async def test_only_current_leaf_can_complete_full_sequence(self):
        service = self.window()
        async with service.loopback(self.server) as address:
            with patch.object(self.scope, "_profile", wraps=self.scope._profile) as inspect:
                for request in (None, *(fixture.request(item) for item in fixture.FIXTURES)):
                    response = await loopback_client.exchange(address, self.primary, self.token, request, key=self.key)
                    self.assertEqual(response.status, 200)
                    self.assertTrue(response.echoed)
                    if request:
                        fixture.verify(request, response.body)
                inspect.assert_called_once()
        report = service.report()
        self.assertTrue(report["smoke_complete"] and report["same_correlation"] and report["clean"])
        self.assertEqual((report["successes"], report["dispatches"], report["distinct_fixtures"]), (5, 4, 4))

    async def test_window_expiring_during_an_admitted_request_suppresses_reply(self):
        service = self.window()
        original = service.backend.prepare

        def expire(payload):
            operation = original(payload)

            async def admitted():
                result = await operation()
                service.expires = datetime.now(timezone.utc)
                return result

            return admitted

        async with service.loopback(self.server) as address:
            ready = await loopback_client.exchange(address, self.primary, self.token, key=self.key)
            self.assertEqual(ready.status, 200)
            with patch.object(service.backend, "prepare", side_effect=expire):
                late = await loopback_client.exchange(address, self.primary, self.token,
                                                      fixture.request(), key=self.key)
            self.assertEqual((late.status, fixture.decode(late.body)), (503, {"error": "unavailable"}))
        report = service.report()
        self.assertTrue(report["withdrawn"] and report["clean"])
        self.assertFalse(report["smoke_complete"])
        self.assertEqual((report["dispatches"], report["successes"]), (1, 1))

    async def test_wrong_name_extra_name_mixed_role_and_extra_usage_fail_before_dispatch(self):
        service = self.window()
        async with service.loopback(self.server) as address:
            invalid = (self.other, await self.issue(extra=",DNS:extra.test"),
                       await self.issue(role="serverAuth,clientAuth"),
                       await self.issue(usage="digitalSignature,keyAgreement"))
            for ctx in invalid:
                denied = await loopback_client.exchange(address, ctx, self.token, fixture.request(), key=self.key)
                self.assertEqual(denied.status, 401)
                self.assertIsNone(self.scope.leaf)
            wrong = await loopback_client.exchange(address, self.primary, secrets.token_hex(32), key=self.key)
            self.assertEqual(wrong.status, 401)
            self.assertIsNone(self.scope.leaf)
            self.assertEqual((await loopback_client.exchange(address, self.primary, self.token)).status, 200)
        self.assertEqual(service.gate.dispatched, 0)
        self.assertEqual(service.report()["denied"], 5)

    async def test_new_leaf_needs_new_window_and_old_leaf_cannot_follow_it(self):
        replacement = await self.issue()
        for first, other in ((self.primary, replacement), (replacement, self.primary)):
            service = self.window()
            async with service.loopback(self.server) as address:
                current = await loopback_client.exchange(address, first, self.token, key=self.key)
                self.assertEqual(current.status, 200)
                changed = await loopback_client.exchange(address, other, self.token, fixture.request(), key=self.key)
                self.assertEqual(changed.status, 401)
                with patch.object(endpoint, "time", return_value=self.scope.expires):
                    expired = await loopback_client.exchange(address, first, self.token, fixture.request(), key=self.key)
                self.assertEqual(expired.status, 401)
            self.assertEqual(service.gate.dispatched, 0)
            self.assertEqual(service.report()["denied"], 2)

    async def test_expired_foreign_and_missing_certificates_never_reach_http(self):
        expired = await self.issue(expired=True)
        check = subprocess.run([self.openssl, "verify", "-trusted", "ca.crt", "-x509_strict",
                                "-purpose", "sslclient", "worker.crt"], cwd=self.folder, timeout=5,
                               stdin=subprocess.DEVNULL, capture_output=True)
        self.assertNotEqual(check.returncode, 0)
        self.assertTrue(b"error 10 at 0 depth" in check.stderr, "expected an expired test leaf")
        foreign = self.folder / "foreign"
        foreign.mkdir()
        await asyncio.to_thread(trace_probe.tls_pair, foreign)
        untrusted = await asyncio.to_thread(client, foreign, self.openssl)
        # The worker trusts the server. The server does not trust this worker's separate issuer.
        untrusted.load_verify_locations(cafile=str(self.folder / "ca.crt"))
        absent = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        absent.load_verify_locations(cafile=str(self.folder / "ca.crt"))
        service = self.window()
        loop = asyncio.get_running_loop()
        previous = loop.get_exception_handler()
        errors = []

        def observe(_, context):
            exc = context.get("exception")
            if not isinstance(exc, (ssl.SSLError, ConnectionError)):
                errors.append(type(exc).__name__)

        loop.set_exception_handler(observe)
        try:
            async with service.loopback(self.server) as address:
                for ctx in (expired, untrusted, absent):
                    with self.assertRaisesRegex(loopback_client.Discard, "partial|transport"):
                        await loopback_client.exchange(address, ctx, self.token, fixture.request(), key=self.key)
                    self.assertEqual(service.accepted, 0)
                with self.assertRaises(ssl.SSLCertVerificationError):
                    await asyncio.open_connection(*address, ssl=self.primary, server_hostname="unrelated.invalid",
                                                  ssl_handshake_timeout=1)
                self.assertEqual(service.accepted, 0)
                self.assertEqual((await loopback_client.exchange(address, self.primary, self.token)).status, 200)
        finally:
            loop.set_exception_handler(previous)
        self.assertEqual(errors, [])
        self.assertEqual(service.gate.dispatched, 0)
        self.assertEqual(service.report()["requests"], 1)
