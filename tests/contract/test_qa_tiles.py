"""Failure modes of the sealed K28 Compose reader, before any dashboard writes."""

import io
import json
import os
import runpy
import unittest
from unittest.mock import patch

import httpx

from apps.bi.lab import limited, private_response
from apps.bi_tiles import observe, tiles
from checks.bi_visibility import Unverified
from src.kestrel.adapters.bi_query import query


class Probe(unittest.TestCase):
    def request(self, data, *, code=200, cache="private, no-store", encoding="identity", denied=False):
        def answer(request):
            return httpx.Response(
                code,
                headers={
                    "Cache-Control": cache,
                    "Content-Encoding": encoding,
                    "Content-Type": "application/json",
                },
                stream=httpx.ByteStream(data),
            )

        with httpx.Client(transport=httpx.MockTransport(answer), base_url="https://unused.invalid") as c:
            return tiles(c, query(1, "bar"), blocked=denied)

    def test_forbidden_is_empty_and_uncacheable(self):
        self.assertEqual(self.request(b"", code=403, denied=True), 403)
        for kwargs in (dict(code=404, cache="public"), dict(code=401), dict(code=403, encoding="gzip")):
            with self.assertRaises(Unverified):
                self.request(b"", denied=True, **kwargs)
        with self.assertRaises(Unverified):
            self.request(b"dataset", code=403, denied=True)

    def test_bounded_series_only(self):
        rows = [{"product_id": p, "inr_2025": 90, "inr_2024": 0.50} for p in "ABCDE"]

        def payload(rows):
            return json.dumps({"result": [{"status": "success", "data": rows}]}).encode()

        self.assertEqual(self.request(payload(rows))[0], ["A", "90.00", "0.50"])
        for invalid in (
            rows[:-1],
            rows + [rows[0]],
            [rows[0]] * 5,
            *(
                [rows[0] | extra, *rows[1:]]
                for extra in (
                    {"inr_2024": False},
                    {"inr_2025": 0.001},
                    {"inr_2025": 1000},
                    {"sql": "text"},
                    {"product_id": "XY"},
                )
            ),
        ):
            with self.assertRaises(Unverified):
                self.request(payload(invalid))
        for invalid in (b" " * 65537, payload(rows).replace(b'"data":', b'"data":[], "data":')):
            with self.assertRaises(Unverified):
                self.request(invalid)

    def test_qa_only(self):
        for name in ("", "kestrel", "kestrel-qa-live", "kestrel-qa-" + "0" * 17):
            with patch.dict(os.environ, {"KESTREL_DRAFT_PROJECT": name}), self.assertRaises(Unverified):
                observe()


class Gate(unittest.TestCase):
    def setUp(self):
        # Exercise the very same interpreter entrypoint used by the offline receiver.
        launch = runpy.run_path
        with patch(
            "runpy.run_path",
            side_effect=[{"limited": limited, "private_response": private_response}, {"query": query}],
        ):
            self.gate = launch("deploy/docker/superset/qa_profile.py")["limited"]
        self.enterContext(
            patch.dict(
                os.environ,
                {"KESTREL_BI": "compose_synthetic", "KESTREL_DRAFT_PROJECT": "kestrel-qa-" + "1" * 16},
            )
        )
        self.seen = []

    def receive(self, env, start):
        self.seen.append(env["wsgi.input"].read())
        start("403 Forbidden", [("X-Object", "denied resource")])
        return [b"private detail"]

    def call(self, body, **extra):
        env = {
            "PATH_INFO": "/api/v1/chart/data",
            "REMOTE_ADDR": "<local>",
            "REQUEST_METHOD": "POST",
            "wsgi.url_scheme": "https",
            "CONTENT_LENGTH": str(len(body)),
            "wsgi.input": io.BytesIO(body),
            "CONTENT_TYPE": "application/json",
        } | extra
        headers = []
        app = self.gate(self.receive, 1, 2, local="<local>")
        response = app(env, lambda status, pairs, *args: headers.append((status, dict(pairs))))
        self.assertEqual(b"".join(response), b"")
        ((status, pairs),) = headers
        self.assertNotIn("X-Object", pairs)
        self.assertEqual(pairs["Cache-Control"], "private, no-store")
        return int(status.split()[0])

    def test_fixed_templates_and_scrub(self):
        bar = query(1, "bar")
        self.assertEqual(self.call(bar), 403)
        for patch_env in (
            {"QUERY_STRING": "q=1"},
            {"HTTP_TRANSFER_ENCODING": "chunked"},
            {"HTTP_CONTENT_ENCODING": "gzip"},
            {"CONTENT_LENGTH": str(len(query(1, "table")))},
            {"HTTP_X_HTTP_METHOD_OVERRIDE": "PUT"},
            {"REMOTE_ADDR": "127.0.0.1"},
        ):
            self.assertEqual(self.call(bar, **patch_env), 405)
        self.assertEqual(self.call(query(2, "bar")), 405)
        self.assertEqual(self.seen, [bar])

    def test_api_not_mounted_on_existing_project(self):
        for key in ("KESTREL_BI", "KESTREL_DRAFT_PROJECT"):
            with patch.dict(os.environ, {key: "default"}), self.assertRaises(RuntimeError):
                self.gate(self.receive, 1, 2, local="<local>")
        with self.assertRaises(RuntimeError):
            self.gate(self.receive, 1, 2, local="127.0.0.1")
