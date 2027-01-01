"""Independent CPU fault tests. Formal R08 pairing requires a real K19 record."""
import ssl
import unittest
from unittest.mock import patch
from uuid import uuid4

from deploy.windows import gateway, loopback_client as client, r08_probe as probe


class ProbeBoundaries(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.contexts = probe.credentials()

    def test_pairing_command_does_not_bypass_prerequisites(self):
        with (patch.object(probe.pilot_gates, "check", side_effect=ValueError) as gate,
              patch.object(probe.runtime_log, "evidence"),
              patch.object(probe.runtime_log, "record"),
              patch.object(probe, "paired") as exercise):
            with self.assertRaises(ValueError):
                probe.main()
            gate.assert_called_once_with("R08")
            exercise.assert_not_called()

    def test_framing_is_strict(self):
        key = str(uuid4())
        header = gateway.response(200, {}, key)[:-2]
        self.assertEqual(client.parse_headers(header, key), (200, 2, True))
        for bad in (header.replace(b"200 OK", b"302 Found"),
                    header.replace(b"Length: 2", b"Length: 02"),
                    header.replace(b"Length: 2", b"Length: 65537"),
                    header.replace(b"Length: 2", b"Length: 2\r\nContent-Length: 2"),
                    header.replace(b"Length: 2", b"Length: 2\r\nTransfer-Encoding: chunked"),
                    header.replace(b"Length: 2", b"Length: 2\r\nLocation: nowhere"),
                    header.replace(b"no-store", b"public"), header[:-1], b"\r\n\r\n"):
            with self.assertRaisesRegex(client.Discard, "framing"):
                client.parse_headers(bad, key)
        with self.assertRaisesRegex(client.Discard, "correlation"):
            client.parse_headers(header, str(uuid4()))

    async def test_probe_is_local_authenticated_and_bounded(self):
        tls = self.contexts[1]
        local = ("127.0.0.1", 1)
        wrong = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        wrong.check_hostname = False
        with patch.object(client.asyncio, "open_connection") as connect:
            for address, ctx, remaining in ((("example.invalid", 1), tls, 1),
                                            (local, wrong, 1), (local, tls, 0),
                                            (local, tls, float("nan")), (local, tls, 121)):
                with self.assertRaisesRegex(ValueError, "unsafe_probe"):
                    await client.exchange(address, ctx, "a" * 64, remaining=remaining)
            connect.assert_not_called()

    async def test_denial_and_rotation(self):
        denied = await probe.exercise("R08-DENY", self.contexts)
        rotated = await probe.exercise("R08-ROTATE", self.contexts)
        self.assertEqual(denied["dispatches"], 0)
        self.assertEqual(rotated["observations"], ["denied", "ok"])

    async def test_interrupt_and_timeout_drop_incomplete_body(self):
        for fault in ("PARTIAL", "TIME"):
            result = await probe.exercise("R08-" + fault, self.contexts)
            self.assertEqual((result["requests"], result["visible"], result["retries"]), (1, 0, 0))

    async def test_concurrent_and_cancelled_calls(self):
        busy = await probe.exercise("R08-BUSY", self.contexts)
        cancelled = await probe.exercise("R08-CANCEL", self.contexts)
        self.assertEqual((busy["dispatches"], busy["visible"]), (1, 1))
        self.assertEqual((cancelled["dispatches"], cancelled["visible"]), (1, 0))

    async def test_discard_wrong_correlation_and_mutations(self):
        for fault, count in (("ID", 3), ("SHAPE", 4)):
            result = await probe.exercise("R08-" + fault, self.contexts)
            self.assertEqual((result["requests"], result["visible"]), (count, 0))
