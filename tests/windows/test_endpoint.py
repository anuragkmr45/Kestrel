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
        self.secret = dict(token=self.token, expires_at=(self.now + timedelta(minutes=15)).isoformat())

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

    def test_model_leaf_age_includes_issuer_clock_allowance(self):
        with patch.object(endpoint, "time", return_value=100):
            endpoint.check_model_lifetime(95, 995)
            for start, end in ((95, 996), (101, 130), (75, 100), (98, 99)):
                with self.subTest(start=start, end=end), self.assertRaisesRegex(ValueError, "model_certificate"):
                    endpoint.check_model_lifetime(start, end)

    def test_pairing_bearer_is_limited_even_if_the_chain_will_expire_first(self):
        cutoff = self.now + timedelta(minutes=2)
        for seconds in (900.000001, 901, 1800, 3600):
            expiry = self.now + timedelta(seconds=seconds)
            secret = dict(self.secret, expires_at=expiry.isoformat())
            for limit in (None, cutoff):
                with self.subTest(seconds=seconds, limit=limit), self.assertRaisesRegex(ValueError, "expiry"):
                    endpoint.parse(self.config, secret, self.now, valid_until=limit)
            # MAC-K21-007 restricts the separate model identity to the same 15 minutes.
            live = dict(self.config, protocol="MAC-K21-002", worker=endpoint.MODEL_WORKER)
            for limit in (None, cutoff):
                with self.subTest(seconds=seconds, limit=limit), self.assertRaisesRegex(ValueError, "expiry"):
                    endpoint.parse(live, secret, self.now, model=True, valid_until=limit)
            with self.assertRaisesRegex(ValueError, "disabled"):
                endpoint.parse(self.config, secret, self.now, model=True)
        short = self.now + timedelta(seconds=900)
        _, end = endpoint.parse(self.config, self.secret, self.now)
        self.assertEqual(end, short)
        _, end = endpoint.parse(live, self.secret, self.now, model=True)
        self.assertEqual(end, short)
        excessive = dict(self.secret, expires_at=(self.now + timedelta(seconds=3601)).isoformat())
        with self.assertRaisesRegex(ValueError, "expiry"):
            endpoint.parse(live, excessive, self.now, model=True, valid_until=cutoff)

    def test_content_rotation_even_if_all_metadata_is_preserved(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.assertFalse(folder.is_relative_to(fixture.ROOT))
        for model, names in ((False, endpoint.FILES), (True, endpoint.identity_store.MODEL_FILES)):
            for name in names:
                (folder / name).write_bytes(b"first")
            for i, name in enumerate(names):
                item = folder / name
                before = endpoint.stamp(folder, model=model)
                info = item.stat()
                item.write_bytes(b"other")
                os.utime(item, ns=(info.st_atime_ns, info.st_mtime_ns))
                after = endpoint.stamp(folder, model=model)
                self.assertEqual(before[i].metadata, after[i].metadata)
                self.assertNotEqual(before, after)
                self.assertNotIn(repr(after[i].digest), repr(after))

    def test_changed_json_is_refused_before_decoding_during_activation(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.assertFalse(folder.is_relative_to(fixture.ROOT))
        path = folder / endpoint.FILES[1]
        path.write_bytes(fixture.encode(self.secret))
        prior, _ = endpoint._read(path)
        self.assertEqual(endpoint._configuration_item(path, prior), self.secret)
        info = path.stat()
        path.write_bytes(fixture.encode(dict(self.secret, token=secrets.token_hex(32))))
        os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
        with patch.object(fixture, "decode") as decode, self.assertRaisesRegex(ValueError, "store_changed"):
            endpoint._configuration_item(path, prior)
        decode.assert_not_called()

    def test_handle_substitution_and_oversize_refused_before_use(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.assertFalse(folder.is_relative_to(fixture.ROOT))
        path, other = folder / endpoint.FILES[1], folder / "other"
        path.write_bytes(b"data")
        other.write_bytes(b"data")
        with other.open("rb") as handle, patch.object(Path, "open", return_value=handle):
            with self.assertRaisesRegex(ValueError, "store_changed"):
                endpoint._read(path)
        path.write_bytes(b"x" * 2049)
        with patch.object(Path, "open") as opened, self.assertRaisesRegex(ValueError, "invalid_private_file"):
            endpoint._read(path)
        opened.assert_not_called()

    def test_bearer_and_certificate_both_bound_the_active_window(self):
        cutoff = self.now + timedelta(minutes=2)
        with patch.object(gateway, "monotonic", return_value=100):
            identity, expiry = endpoint.parse(self.config, self.secret, self.now, valid_until=cutoff)
        self.assertEqual(expiry, cutoff)
        with patch.object(gateway, "monotonic", return_value=220), self.assertRaises(fixture.Rejected):
            identity.check(identity.epoch)
        _, expiry = endpoint.parse(self.config, self.secret, self.now,
                                   valid_until=self.now + timedelta(days=1))
        self.assertEqual(expiry.isoformat(), self.secret["expires_at"])
        with self.assertRaisesRegex(ValueError, "certificate_expiry"):
            endpoint.parse(self.config, self.secret, self.now, valid_until=self.now)
        overlong = dict(self.secret, expires_at=(self.now + timedelta(hours=2)).isoformat())
        with self.assertRaisesRegex(ValueError, "expiry_or_worker"):
            endpoint.parse(self.config, overlong, self.now, valid_until=cutoff)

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
        # Renaming the long-lived synthetic test material cannot qualify a model identity.
        with self.assertRaisesRegex(ValueError, "model_certificate_lifetime"):
            endpoint.context(folder, "127.0.0.1", openssl, model=True)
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
        tls = await asyncio.to_thread(endpoint.context, folder, "127.0.0.1", openssl)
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

    def test_short_model_leaf_requires_a_verified_client(self):
        folder, openssl, _ = self.issuer()
        (folder / "index").touch(exist_ok=False)
        (folder / "short.cnf").write_text(
            "[ca]\ndefault_ca=local\n[local]\ndatabase=index\nserial=serial\nnew_certs_dir=.\ncertificate=ca.crt\n"
            "private_key=ca.key\ndefault_md=sha256\npolicy=policy\n[policy]\ncommonName=supplied\n"
            "[leaf]\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
            "extendedKeyUsage=serverAuth\nsubjectAltName=IP:127.0.0.1\n", encoding="ascii")
        end = (self.now + timedelta(minutes=12)).replace(microsecond=0)
        subprocess.run([openssl, "ca", "-config", "short.cnf", "-batch", "-rand_serial", "-notext",
                        "-extensions", "leaf", "-enddate", end.strftime("%y%m%d%H%M%SZ"),
                        "-in", "server.csr", "-out", "model-server.crt"],
                       cwd=folder, stdin=subprocess.DEVNULL, timeout=6, check=True, capture_output=True)
        for item in ("root.crt", "server.key"):
            shutil.copyfile(folder / item, folder / ("model-" + item))
        tls, expires = endpoint.server_material(folder, "127.0.0.1", openssl, model=True)
        self.assertEqual(expires, end)
        self.assertEqual(tls.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(tls.verify_flags & ssl.VERIFY_X509_STRICT)

    def test_two_real_lifetimes_use_the_first_expiration(self):
        folder, openssl, _ = self.issuer()

        def issue(*args):
            subprocess.run([openssl, "x509", *args], cwd=folder, stdin=subprocess.DEVNULL,
                           capture_output=True, check=True, timeout=5)

        # Reissue the disposable leaf for two days, first beneath a one-day issuer
        # and then the same issuer key and subject with a four-day validity period.
        (folder / "profile").write_text(
            "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
            "extendedKeyUsage=serverAuth\nsubjectAltName=IP:127.0.0.1\n", encoding="ascii")
        issue("-req", "-in", "server.csr", "-CA", "ca.crt", "-CAkey", "ca.key", "-CAcreateserial",
              "-days", "2", "-extfile", "profile", "-out", "server.crt")
        tls, cutoff = endpoint.server_material(folder, "127.0.0.1", openssl)
        self.assertEqual(cutoff.timestamp(), ssl.cert_time_to_seconds(tls.get_ca_certs()[0]["notAfter"]))
        issue("-in", "ca.crt", "-signkey", "ca.key", "-days", "4", "-out", "root.crt")
        tls, later = endpoint.server_material(folder, "127.0.0.1", openssl)
        self.assertAlmostEqual((later - cutoff).total_seconds(), 86400, delta=20)
        self.assertLess(later.timestamp(), ssl.cert_time_to_seconds(tls.get_ca_certs()[0]["notAfter"]))

    def test_duplicate_issuer_or_bundled_leaf_never_starts(self):
        folder, openssl, _ = self.issuer()
        for name, reason in (("root.crt", "issuer_scope"), ("server.crt", "server_scope")):
            original = (folder / name).read_bytes()
            (folder / name).write_bytes(original + original)
            with self.assertRaisesRegex(ValueError, reason):
                endpoint.context(folder, "127.0.0.1", openssl)
            (folder / name).write_bytes(original)

    def test_both_services_use_the_verified_chain_cutoff(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.assertFalse(folder.is_relative_to(fixture.ROOT))
        cutoff = self.now + timedelta(minutes=2)
        for model in (False, True):
            names = endpoint.identity_store.MODEL_FILES if model else endpoint.FILES
            config = dict(self.config, protocol="MAC-K21-002", worker=endpoint.MODEL_WORKER) if model else self.config
            (folder / names[0]).write_bytes(fixture.encode(config))
            (folder / names[1]).write_bytes(fixture.encode(self.secret))
            for name in names[2:]:
                (folder / name).write_bytes(b"disposable")
            with (patch.dict(os.environ, {"ProgramFiles": str(folder)}),
                  patch.object(endpoint.identity_store, "verify", return_value=folder),
                  patch.object(endpoint.identity_store, "network"),
                  patch.object(endpoint, "server_material", return_value=(object(), cutoff)) as material):
                settings, selected, stamps = endpoint.configured(model=model)
            material.assert_called_once_with(folder, config["address"], unittest.mock.ANY, model=model)
            self.assertEqual((settings.expires_at, selected, len(stamps)), (cutoff, folder, 5))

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
            with self.assertRaisesRegex(ValueError, "server_scope"):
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
            await handler(None, writer)
            handle.assert_awaited_once()
            self.assertEqual(writer.close.call_count, 3)

    async def test_transport_timeout_never_reports_clean_or_skips_worker_drain(self):
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.verify_mode = ssl.CERT_REQUIRED
        service = gateway.Gateway(gateway.ServiceIdentity(self.token), gateway.Synthetic())
        server = unittest.mock.Mock()
        server.sockets = [unittest.mock.Mock()]
        server.sockets[0].getsockname.return_value = ("127.0.0.1", 0)
        server.wait_closed = AsyncMock(side_effect=asyncio.Event().wait)
        with (patch.object(asyncio, "start_server", return_value=server),
              patch.object(gateway, "TRANSPORT_DRAIN_SECONDS", 0.01),
              patch.object(service.gate, "drain", wraps=service.gate.drain) as drain):
            async with asyncio.timeout(1):
                with self.assertRaisesRegex(RuntimeError, "unconfirmed_transport_shutdown"):
                    async with service.loopback(tls):
                        pass
            server.close.assert_called_once()
            server.wait_closed.assert_awaited_once()
            drain.assert_awaited_once()
            self.assertFalse(service.gate.ready)
