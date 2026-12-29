"""R08 configuration and private-source controls. Never start a non-loopback listener."""
import asyncio
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import secrets
import shutil
import ssl
import subprocess
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from deploy.windows import fixture, gateway, loopback_client, private_endpoint as endpoint, trace_probe


def private(n):
    return ".".join(map(str, (10, 1, 2, n)))


class Pairing(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.config = dict(protocol="MAC-R08-001", enabled=True, address=private(4), source=private(9),
                           worker=endpoint.WORKER, port=43181)
        self.token = secrets.token_hex(32)
        self.secret = dict(token=self.token, expires_at=(self.now + timedelta(minutes=30)).isoformat())

    def test_disabled_or_unbounded_configs_are_refused(self):
        identity, _ = endpoint.parse(self.config, self.secret, self.now)
        self.assertNotIn(self.token, repr(identity))
        for delta in (dict(enabled=False), dict(enabled=1), dict(protocol="anything"),
                      dict(port=80), dict(port=True), dict(port=65536), dict(worker="bad name"),
                      dict(worker="other.test"), dict(worker="worker.test"),
                      dict(source=private(4)), dict(endpoint="extra"), dict(address=None)):
            with self.assertRaises(ValueError):
                endpoint.parse({**self.config, **delta}, self.secret, self.now)
        for address in ("0.0.0.0", "127.0.0.1", "::", "224.0.0.1", "169.254.0.1",
                        "203.0.113.1", "100.64.0.1", "example.invalid"):
            for field in ("source", "address"):
                with self.assertRaises(ValueError):
                    endpoint.parse({**self.config, field: address}, self.secret, self.now)

    def test_expiry_token_and_unexpected_material(self):
        for delta in (dict(token="too-short"), dict(token=None), dict(user="unknown"),
                      dict(expires_at="2030-01-01"), dict(expires_at=self.now.isoformat()),
                      dict(expires_at=(self.now + timedelta(hours=2)).isoformat())):
            with self.assertRaises(ValueError):
                endpoint.parse(self.config, {**self.secret, **delta}, self.now)

    def issuer(self):
        if Path(tempfile.gettempdir()).resolve().is_relative_to(fixture.ROOT):
            self.fail("isolated_temp_required")
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        openssl = shutil.which("openssl")
        if os.name == "nt" and not openssl:
            openssl = Path(os.environ["ProgramFiles"]) / "Git/usr/bin/openssl.exe"
        _, client = trace_probe.tls_pair(folder)
        shutil.copyfile(folder / "ca.crt", folder / "root.crt")
        return folder, openssl, client

    def test_server_cert_is_bound_to_private_trust_and_ip(self):
        folder, openssl, _ = self.issuer()
        tls = endpoint.context(folder, "127.0.0.1", openssl)
        self.assertEqual(tls.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(tls.verify_flags & ssl.VERIFY_X509_STRICT)
        with self.assertRaises(subprocess.CalledProcessError):
            endpoint.context(folder, "127.0.0.1", openssl, model=True)
        for leaf in ("root.crt", "server.crt", "server.key"):
            shutil.copyfile(folder / leaf, folder / ("model-" + leaf))
        model = endpoint.context(folder, "127.0.0.1", openssl, model=True)
        self.assertEqual(model.verify_mode, ssl.CERT_REQUIRED)
        with self.assertRaises(subprocess.CalledProcessError):
            endpoint.context(folder, private(4), openssl)
        for name in ("endpoint.json", "identity.json"):
            (folder / name).write_bytes(b"{}")
        previous = endpoint.stamp(folder)
        (folder / "endpoint.json").write_bytes(b"changed")
        self.assertNotEqual(endpoint.stamp(folder), previous)
        (folder / "identity.json").write_bytes(b"a" * 2049)
        with self.assertRaisesRegex(ValueError, "invalid_private_file"):
            endpoint.stamp(folder)

    async def test_scoped_server_completes_mutual_tls(self):
        folder, openssl, client = await asyncio.to_thread(self.issuer)
        tls = endpoint.context(folder, "127.0.0.1", openssl)
        service = gateway.Gateway(gateway.ServiceIdentity(self.token), gateway.Synthetic())
        async with service.loopback(tls) as target:
            denied = await loopback_client.exchange(target, client, secrets.token_hex(32))
            self.assertEqual(denied.status, 401)
            ready = await loopback_client.exchange(target, client, self.token, ready=True)
            self.assertTrue(ready.status == 200 and ready.echoed)
        self.assertEqual(service.gate.dispatched, 0)

    def test_additional_trust_root_is_not_an_issuer_rotation(self):
        folder, openssl, _ = self.issuer()
        other, _, _ = self.issuer()
        with (folder / "root.crt").open("ab") as f:
            f.write((other / "ca.crt").read_bytes())
        with self.assertRaisesRegex(ValueError, "issuer_scope"):
            endpoint.context(folder, "127.0.0.1", openssl)

    def test_matching_ip_does_not_permit_other_names_or_dual_role(self):
        folder, openssl, _ = self.issuer()
        for role, other in (("serverAuth", ",DNS:alias.test"), ("serverAuth,clientAuth", ""), (None, "")):
            usage = f"extendedKeyUsage={role}\n" if role else ""
            (folder / "extensions").write_text(
                "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
                f"{usage}subjectAltName=IP:127.0.0.1{other}\n", encoding="ascii")
            subprocess.run([openssl, "x509", "-req", "-in", "server.csr", "-CA", "ca.crt", "-CAkey",
                            "ca.key", "-CAcreateserial", "-days", "1", "-extfile", "extensions",
                            "-out", "server.crt"], cwd=folder, check=True, capture_output=True, timeout=5)
            with self.assertRaisesRegex(ValueError, "leaf_(scope|extensions)"):
                endpoint.context(folder, "127.0.0.1", openssl)

    async def test_no_listener_before_prerequisites_and_private_identity(self):
        with (patch.object(endpoint.pilot_gates, "check") as gate,
              patch.object(endpoint, "configured") as settings,
              patch.object(asyncio, "start_server") as start):
            gate.side_effect = ValueError("waiting_for K19")
            with self.assertRaisesRegex(ValueError, "K19"):
                await endpoint.serve(15)
            gate.assert_called_once_with("R08")
            gate.side_effect = None
            for seconds in (0, True, 901, 1.1):
                with self.assertRaises(ValueError):
                    await endpoint.serve(seconds)
            settings.assert_not_called()
            settings.side_effect = ValueError("missing_identity")
            with self.assertRaisesRegex(ValueError, "missing_identity"):
                await endpoint.serve(15)
            start.assert_not_called()

    async def test_only_expected_peer_reaches_parser(self):
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.verify_mode = ssl.CERT_REQUIRED
        service = gateway.Gateway(gateway.ServiceIdentity(self.token), gateway.Synthetic())
        server = unittest.mock.Mock()
        server.sockets = [unittest.mock.Mock()]
        server.sockets[0].getsockname.return_value = (private(4), 43181)
        server.wait_closed = AsyncMock()
        writer = unittest.mock.Mock()
        with (patch.object(asyncio, "start_server", return_value=server) as start,
              patch.object(service, "handle", new_callable=AsyncMock) as handle):
            tls.verify_flags &= ~ssl.VERIFY_X509_STRICT
            with self.assertRaisesRegex(ValueError, "private_client_scope_required"):
                async with service._listen(tls, private(4), 43181, private(9)):
                    self.fail("no scope")
            service.client_scope = endpoint.ClientScope("unused", endpoint.WORKER)
            with self.assertRaisesRegex(ValueError, "private_client_scope_required"):
                async with service._listen(tls, private(4), 43181, private(9)):
                    self.fail("no strict verification")
            start.assert_not_called()
            tls.verify_flags |= ssl.VERIFY_X509_STRICT
            async with service._listen(tls, private(4), 43181, private(9)):
                handler, bound, port = start.call_args.args
                self.assertEqual((bound, port), (private(4), 43181))
                for value in (None, (private(10), 111)):
                    writer.get_extra_info.return_value = value
                    await handler(None, writer)
                handle.assert_not_awaited()
                self.assertEqual(writer.close.call_count, 2)
                writer.get_extra_info.return_value = (private(9), 111)
                await handler(None, writer)
                handle.assert_awaited_once()
            server.close.assert_called_once()
