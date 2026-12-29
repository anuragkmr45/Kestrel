from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import secrets
import ssl
import unittest
from uuid import uuid4

from deploy.windows import fixture, trace_probe
from deploy.windows.trace import Collector, HEADER, MAX_DURATION_MS, Span, correlation


class Projection(unittest.TestCase):
    def test_only_bounded_labels(self):
        key = str(uuid4())
        for item in (key.upper(), "a" * 36, key.replace("-", ""), key + "\n", 1,
                     "00000000-0000-0000-0000-000000000000"):
            with self.assertRaises(ValueError):
                correlation(item)
        for stage, outcome, duration in [
            ("execute", "text", 1), ("input", "ok", 1), ("health", "ok", -1),
            ("health", "ok", True), ("execute", "timeout", 120001), ([], "ok", 0), ("execute", {}, 0),
        ]:
            with self.assertRaises(ValueError):
                Span(key, stage, outcome, duration)
        with self.assertRaises(ValueError):
            Collector(0)
        collector = Collector(2)
        with self.assertRaises(ValueError):
            collector.emit({"correlation_id": key, "payload": 1})
        for outcome in ("ok", "timeout", "cancelled"):
            collector.emit(Span(key, "execute", outcome, 2))
        self.assertEqual(collector.evicted, 1)
        self.assertEqual([r["outcome"] for r in json.loads(collector.encode())], ["timeout", "cancelled"])

    def test_shared_v1_trace_contract(self):
        key = "34c76e6c-83ef-43f1-84ab-e62357061438"
        api = {"correlation_id": key, "stage": "accepted", "outcome": "ok", "duration_ms": 1}
        worker = api | {"stage": "resolve", "duration_ms": 0}
        lines = [fixture.encode(api), fixture.encode(worker)]
        result = trace_probe.paired_event(lines)
        self.assertEqual(result, api | {"stage": "execute", "duration_ms": result["duration_ms"]})
        self.assertEqual(MAX_DURATION_MS, 120_000)
        for change in ({"duration_ms": True}, {"duration_ms": -1}, {"duration_ms": 120_001},
                       {"payload": "synthetic"}, {"stage": "execute"}, {"outcome": "invalid"},
                       {"correlation_id": str(uuid4())}):
            with self.assertRaises(ValueError):
                trace_probe.paired_event([lines[0], fixture.encode(worker | change)])
        for broken in (lines[::-1], lines[:1], lines + lines, [lines[0], b" " * 257],
                       [lines[0], lines[1][:-1] + b',"duration_ms":0}']):
            with self.assertRaises(ValueError):
                trace_probe.paired_event(broken)

    def test_redirect_and_request_content_absent(self):
        with redirect_stderr(StringIO()) as err, redirect_stdout(StringIO()) as out:
            key = "34c76e6c-83ef-43f1-84ab-e62357061438"
            rows = trace_probe.probe(key)
        self.assertEqual(out.getvalue() + err.getvalue(), "")
        self.assertEqual(rows[0]["correlation_id"], key)
        self.assertEqual([(r["stage"], r["outcome"]) for r in rows],
                         [("execute", "ok"), ("execute", "invalid"), ("health", "denied")])
        self.assertTrue(all(set(r) == {"correlation_id", "stage", "outcome", "duration_ms"} for r in rows))


class AuthFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server, cls.client = cls.enterClassContext(trace_probe.loopback())

    def call(self, data=None, **kwargs):
        if isinstance(data, dict):
            data = fixture.encode(data)
        return trace_probe.exchange(self.server, self.client, data, **kwargs)

    def test_all_four_shapes_and_same_correlation(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        self.assertEqual(self.server.tls.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(self.client.check_hostname)
        self.assertTrue(fixture.decode(self.call()[2])["synthetic"])
        for key, plan in fixture.FIXTURES.items():
            data = fixture.request(key)
            del data["temperature"], data["stream"]
            expected = str(uuid4())
            status, headers, raw = self.call(data, key=expected)
            self.assertEqual(status, 200)
            self.assertEqual(headers["Cache-Control"], "private, no-store")
            self.assertEqual(headers[HEADER], expected)
            self.assertEqual(fixture.verify(data, raw), plan)

    def test_redaction_and_auth_rotation(self):
        marker = secrets.token_hex(30)
        for kwargs, expected in [
            ({"token": marker}, 401), ({"path": "/health?test=" + marker}, 401),
            ({"key": marker}, 400), ({"path": "/" + marker}, 404),
        ]:
            status, headers, raw = self.call(**kwargs)
            self.assertEqual(status, expected)
            self.assertNotIn(marker.encode(), raw)
            self.assertNotIn(marker, str(headers))
        old = self.server.token
        self.server.token = secrets.token_hex(32)
        self.assertEqual(self.call(token=old)[0], 401)
        self.assertEqual(self.call()[0], 200)
        for secret in (old, marker, self.server.token):
            self.assertNotIn(secret.encode(), self.server.traces.encode())

    def test_untrusted_tls_peer(self):
        # Independent synthetic CA cannot impersonate the approved server.
        with trace_probe.loopback() as (_, other):
            with self.assertRaises(ssl.SSLCertVerificationError):
                trace_probe.exchange(self.server, other)

    def test_invalid_requests(self):
        data = fixture.request()
        for patch in ({"tools": []}, {"model": "remote"}, {"stream": True}, {"stream": 0},
                      {"max_tokens": True}, {"max_tokens": 2049}, {"max_tokens": 2},
                      {"messages": []}, {"messages": data["messages"] * 2},
                      {"temperature": False}, fixture.request("x" * 6144)):
            self.assertEqual(self.call(data | patch)[0], 422)
        for wire, code in ((b'{"x":0,"x":1}', 400), (b"\xff", 400), (b'{"a":NaN}', 400),
                           (b"{" * 5000, 400), (b'{"a":"\\u0000"}', 422), (b"[]", 422),
                           (b" " * 65537, 413), (b'{"a":"\\ud800"}', 400)):
            self.assertEqual(self.call(wire)[0], code)
        self.assertEqual(self.call(data, headers={"Content-Encoding": "gzip"})[0], 415)
        self.assertEqual(self.call(data, headers={"Content-Type": "text/plain"})[0], 415)

    def test_response_integrity(self):
        data = fixture.request()
        for field, value in (("finish_reason", "length"), ("index", False), ("tool_calls", [])):
            reply = fixture.complete(data)
            reply["choices"][0][field] = value
            with self.assertRaises(fixture.Rejected):
                fixture.verify(data, fixture.encode(reply))
        with self.assertRaises(fixture.Rejected):
            fixture.verify(data, fixture.encode(fixture.complete(fixture.request("fixture:t5"))))
