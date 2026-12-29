"""R13. Disclosure and authorization checks at the two private boundaries."""

import io
import json
import runpy
import socket
import struct
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from threading import Event
from unittest.mock import MagicMock, patch
from uuid import uuid4

from apps import board_acl
from apps.bi.lab import limited, private_response
from src.kestrel.http.routes import Problem


class Boundary(unittest.TestCase):
    def exchange(self, path, code, doc, method="GET", session=False):
        received = []

        def reply(env, start):
            start(
                code,
                [
                    ("Link", "hidden"),
                    ("Content-Type", "application/json"),
                    ("Set-Cookie", "private"),
                    ("Content-Length", "1"),
                    ("Cache-Control", "public"),
                ],
            )
            return [doc]

        def headers(status, pairs, *other):
            received.append((status, dict(pairs)))

        env = {
            "REQUEST_METHOD": method,
            "REMOTE_ADDR": "127.0.0.1",
            "wsgi.url_scheme": "https",
            "PATH_INFO": path,
        }
        if session:
            source = private_response(reply, env, headers, session=True)
        else:
            source = limited(reply, 3, 9)(env, headers)
        body = b"".join(source)
        ((status, head),) = received
        self.assertEqual(head["Cache-Control"], "private, no-store")
        self.assertNotIn("Link", head)
        if not session or not code.startswith("200 "):
            self.assertNotIn("Set-Cookie", head)
        return status, body, head

    def test_discovery_is_bounded_and_contains_only_consistent_handles(self):
        for kind in ("chart", "dataset"):
            path = f"/api/v1/{kind}/"
            for rows in ([], [{"id": 3, "note": "sensitive"}]):
                doc = dict(result=rows, count=len(rows), columns=["sensitive"], url="hidden")
                status, body, headers = self.exchange(path, "200 OK", json.dumps(doc).encode())
                self.assertEqual(status, "200 OK")
                self.assertEqual(int(headers["Content-Length"]), len(body))
                self.assertEqual(
                    json.loads(body),
                    dict(
                        result=[{"id": item["id"]} for item in rows],
                        ids=[item["id"] for item in rows],
                        count=len(rows),
                    ),
                )
            for value in [
                b"x",
                b"x" * 262145,
                b'{"count":1,"result":[]}',
                b'{"result":[],"count":0,"ids":[3]}',
                b'{"count":2,"result":[{"id":1},{"id":1}]}',
                b'{"count":1,"result":[{"id":true}]}',
            ]:
                status, body, _ = self.exchange(path, "200 OK", value)
                self.assertEqual((status, body), ("503 Service Unavailable", b""))

    def test_denials_and_cookie_are_separate(self):
        for path in ("chart/", "dataset/", "dataset/3", "chart/9", "me/", "me/roles/"):
            status, body, _ = self.exchange("/api/v1/" + path, "403 Forbidden", b"sensitive")
            self.assertEqual((status, body), ("403 Forbidden", b""))
        status, body, _ = self.exchange("/api/v1/chart/data/token", "200 OK", b"sensitive")
        self.assertEqual((status, body), ("405 Method Not Allowed", b""))
        for code in ("200 OK", "403 Forbidden"):
            _, _, headers = self.exchange("/api/v1/security/csrf_token/", code, b"1", session=True)
            self.assertEqual("Set-Cookie" in headers, code == "200 OK")

    def test_both_evidences_and_limited_warehouse(self):
        control = MagicMock()
        actor = MagicMock(scope_ref="india:v1", role="business_analyst")
        warehouse = MagicMock()
        thread = uuid4()
        pair = uuid4(), uuid4()
        control.execute.return_value.fetchone.return_value = (thread,)
        with (
            patch.object(board_acl, "bind", return_value=actor),
            patch.object(board_acl, "transaction", return_value=nullcontext(control)),
            patch.object(board_acl, "evidence") as check,
        ):
            warehouse.visible.return_value = set(pair)
            self.assertTrue(board_acl.granted(control, warehouse, pair, False))
            self.assertEqual([x.args[2] for x in check.call_args_list], list(pair))
            warehouse.visible.assert_called_once_with(actor, set(pair))
            warehouse.visible.return_value = {pair[1]}
            self.assertFalse(board_acl.granted(control, warehouse, pair, False))
            check.side_effect = Problem(404, "not_found")
            with self.assertRaises(Problem):
                board_acl.granted(control, warehouse, pair, False)
            check.reset_mock()
            for denied in ("view_dashboard", "read_result", "edit_dashboard"):
                actor.allows.side_effect = lambda right: right != denied
                self.assertFalse(board_acl.granted(control, warehouse, pair, True))
            check.assert_not_called()

    def test_socket_only_accepts_exact_private_sender_and_verb(self):
        window = board_acl.WriteWindow()
        with (
            window.issuing(lambda: True),
            patch.object(socket, "SO_PEERCRED", 17, create=True),
            patch.object(board_acl, "granted", return_value=True) as ask,
        ):
            for verb, uid, ok in [
                (b"read\n", 1000, True),
                (b"write\n", 1000, True),
                (b"read\n", 11002, False),
                (b"write", 1000, False),
                (b"write\n.", 1000, False),
                (b"read\nx\n", 1000, False),
            ]:
                sock = MagicMock()
                sock.getsockopt.return_value = struct.pack("3i", 11, uid, 101)
                sock.makefile.return_value = io.BytesIO(verb)
                self.assertEqual(board_acl.answer(sock, None, None, None, window), ok)
            self.assertEqual(ask.call_count, 2)
            self.assertTrue(ask.call_args.args[-1])

    def test_expired_check_cannot_approve_a_reopened_write_window(self):
        window = board_acl.WriteWindow()
        self.assertFalse(window.current())
        began, resume = Event(), Event()

        def blocked():
            began.set()
            return resume.wait(2)

        with ThreadPoolExecutor(max_workers=1) as pool:
            with window.issuing(blocked):
                verdict = pool.submit(window.current)
                self.assertTrue(began.wait(1))
                with self.assertRaises(PermissionError), window.issuing(blocked):
                    self.fail("concurrent write")
            with window.issuing(blocked):
                resume.set()
                self.assertFalse(verdict.result(1))
                self.assertTrue(window.current())
        self.assertFalse(window.current())
        for value in (1, {}, None, False):
            with window.issuing(lambda: value):
                self.assertFalse(window.current())
        with self.assertRaises(TimeoutError), window.issuing(MagicMock(side_effect=TimeoutError)):
            window.current()
        self.assertFalse(window.current())

    def test_without_an_issuer_only_reads_may_pass(self):
        window = board_acl.WriteWindow()
        with (
            patch.object(socket, "SO_PEERCRED", 17, create=True),
            patch.object(board_acl, "granted", return_value=True),
        ):
            for verb in (b"read\n", b"write\n"):
                sock = MagicMock()
                sock.getsockopt.return_value = struct.pack("3i", 11, 1000, 101)
                sock.makefile.return_value = io.BytesIO(verb)
                self.assertEqual(board_acl.answer(sock, None, None, None, window), verb == b"read\n")

    def test_unavailable_native_authority_is_not_a_grant(self):
        launch = runpy.run_path
        with patch("runpy.run_path", return_value={"BASE": {"prepare": None}, "refuse": None}):
            gate = launch("deploy/docker/superset/revision_profile.py")["readable"]
        db = MagicMock()
        cur = db.cursor.return_value.__enter__.return_value
        approve = MagicMock(return_value=False)
        with patch.dict(
            gate.__globals__, {"metadata_connection": lambda: db, "application_grant": approve}
        ):
            cur.fetchone.return_value = (False,)
            self.assertFalse(gate(False))
            approve.assert_not_called()
            cur.fetchone.return_value = (True,)
            self.assertFalse(gate(False))
            approve.assert_called_once_with(b"read\n")
            approve.return_value = True
            self.assertTrue(gate(False))
            cur.execute.side_effect = OSError()
            self.assertFalse(gate(True))
            self.assertFalse(gate(False))
