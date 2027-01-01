"""The private receiver does not trust a write response, a title or an ambiguous lookup."""

import io
import os
import runpy
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx

from apps.bi_loss import Lost, lose, permit
from checks.bi_visibility import Unverified
from src.kestrel.adapters.superset import Tile


class Readback(unittest.TestCase):
    def setUp(self):
        self.tile = Tile(uuid4(), 4, 7, "bar")

    def test_exact_match_without_trusting_title(self):
        tile = self.tile
        record = tile.body | {"id": 8, "owners": [{"id": 7}], "is_managed_externally": False}
        self.assertTrue(tile.matches(record, 8))
        for field, wrong in {
            "id": True,
            "owners": [{"id": 7}, {"id": 8}],
            "uuid": str(uuid4()),
            "description": None,
            "params": "{}",
            "query_context": "{}",
            "viz_type": "other",
            "datasource_id": 3,
            "datasource_type": "query",
            "dashboards": [2],
            "is_managed_externally": True,
        }.items():
            with self.subTest(key=field):
                self.assertFalse(tile.matches(record | {field: wrong}, 8))
        self.assertFalse(tile.matches(record, 7))
        for wrong in (True, 0, 2**31, 3.0, None):
            with self.assertRaises(ValueError):
                Tile(uuid4(), wrong, 1, "bar")
        with self.assertRaises(ValueError):
            Tile(uuid4(), 3, 1, "publish")

    def test_lookup_is_read_only_and_requires_one_current_match(self):
        meta = Mock()
        rows = meta.execute.return_value.fetchall
        ok = (self.tile.operation, self.tile.digest, 4, 7, 8, True)
        rows.return_value = [ok]
        self.assertEqual(permit(meta, "qa", "unknown"), (self.tile, 8))
        for invalid in (
            [],
            [ok, ok],
            [(*ok[:4], None, None)],
            [(*ok[:5], False)],
            [(uuid4(), *ok[1:])],
            [(ok[0], "0" * 64, *ok[2:])],
            [(ok[0], ok[1], 5, *ok[3:])],
            [(*ok[:3], 8, *ok[4:])],
        ):
            rows.return_value = invalid
            with self.assertRaises(Unverified):
                permit(meta, "qa", "unknown")
        meta.execute.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            permit(meta, "qa", "unknown")
        for call in meta.execute.call_args_list:
            self.assertTrue(call.args[0].startswith("SELECT"))
            self.assertIn("LIMIT 2", call.args[0])

    def test_lost_response_body_is_never_read_or_retried(self):
        calls = []

        def answer(req):
            calls.append(req.content)
            return httpx.Response(201, stream=SecretBody())

        with httpx.Client(
            base_url="https://unused.invalid", transport=httpx.MockTransport(answer)
        ) as client:
            with self.assertRaises(Lost):
                lose(client, self.tile.payload)
        self.assertEqual(calls, [self.tile.payload])


class SecretBody(httpx.SyncByteStream):
    def __iter__(self):
        raise AssertionError("create response was not discarded")


class WireGate(unittest.TestCase):
    def test_refuse_before_framework_dispatch(self):
        run = runpy.run_path
        read = Mock(side_effect=AssertionError("invalid request reached Superset"))
        baseline = {"prepare": Mock(), "limited": Mock(return_value=read), "private_response": read}
        with patch("runpy.run_path", return_value=baseline):
            profile = run("deploy/docker/superset/write_profile.py")
        gate = profile["limited"](read, 3, 4, local="<local>")
        approve = Mock(return_value=False)
        body = Tile(uuid4(), 3, 1, "bar").payload
        with patch.dict(gate.__globals__, {"allowed": approve}), patch.dict(os.environ, clear=True):
            for change in (
                {"CONTENT_LENGTH": "8193"},
                {"CONTENT_LENGTH": "3"},
                {"HTTP_X_HTTP_METHOD_OVERRIDE": "PUT"},
                {"HTTP_TRANSFER_ENCODING": "chunked"},
                {"QUERY_STRING": "a=b"},
                {"HTTP_AUTHORIZATION": ""},
                {"CONTENT_TYPE": "text/plain"},
                {"REMOTE_ADDR": "127.0.0.1"},
                {},
            ):
                codes = []
                env = {
                    "REQUEST_METHOD": "POST",
                    "PATH_INFO": "/api/v1/chart/",
                    "REMOTE_ADDR": "<local>",
                    "wsgi.url_scheme": "https",
                    "CONTENT_TYPE": "application/json",
                    "CONTENT_LENGTH": str(len(body)),
                    "HTTP_AUTHORIZATION": "Bearer test",
                    "wsgi.input": io.BytesIO(body),
                } | change
                result = gate(env, lambda code, headers, codes=codes: codes.append(code.split()[0]))
                self.assertEqual(codes, ["405" if change else "403"])
                self.assertEqual(b"".join(result), b"")
        self.assertEqual(approve.call_count, 1)
