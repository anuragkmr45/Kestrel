"""K27 stub checks only. No installation or live acceptance."""

import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import httpx

from checks.bi_visibility import INDIA, TENANT, VIEWER, Fixture, Unverified, check
from src.kestrel.domain.identity import Principal


class Visibility(unittest.TestCase):
    def setUp(self):
        self.fixture = Fixture("https://bi.invalid", 7, 8, 9, "sales", "pilot")
        self.tokens = {INDIA: "synthetic-a", VIEWER: "synthetic-b"}
        self.revisions = {INDIA: "a", VIEWER: "b"}
        self.calls = []
        self.actors = {}
        for key, role, scope in (
            (INDIA, "business_analyst", "india:v1"),
            (VIEWER, "restricted_viewer", "viewer:v1"),
        ):
            self.actors[key] = Principal(
                TENANT,
                key,
                role,
                scope,
                self.revisions[key],
                datetime.now(UTC) + timedelta(minutes=1),
                frozenset({"view_dashboard"}),
            )
        self.override = {}

    def reply(self, request):
        self.assertEqual(request.method, "GET")
        self.assertEqual(request.url.host, "bi.invalid")
        name = request.url.path.removeprefix("/api/v1/")
        viewer = request.headers["authorization"] == "Bearer synthetic-b"
        self.calls.append((viewer, name))
        if (viewer, name) in self.override:
            return self.override[viewer, name]
        if name == "me/":
            data = {
                "id": 2 if viewer else 1,
                "username": "kestrel_viewer" if viewer else "kestrel_india",
                "is_active": True,
                "is_anonymous": False,
                "groups": [],
            }
        elif name == "me/roles/":
            data = {"roles": {"Gamma": [], ("KestrelViewer" if viewer else "KestrelIndia"): []}}
        elif viewer:
            return httpx.Response(403 if name == "dataset/8" else 404)
        elif name == "dataset/8":
            data = {
                "id": 8,
                "database": {"id": 7},
                "table_name": "sales",
                "schema": "pilot",
                "sql": None,
            }
        else:
            self.assertEqual(name, "chart/9")
            data = {"id": 9, "datasource_type": "table", "datasource_id": 8}
        return httpx.Response(200, json={"result": data})

    def probe(self):
        return check(
            self.fixture,
            self.actors.__getitem__,
            self.revisions,
            self.tokens,
            transport=httpx.MockTransport(self.reply),
        )

    def test_owner_viewer_owner(self):
        self.assertEqual(self.probe(), (403, 404))
        self.assertEqual(
            self.calls,
            [(v, k) for v in (False, True, False) for k in ("me/", "me/roles/", "dataset/8", "chart/9")],
        )

    def test_denial_must_be_authenticated(self):
        for status in (200, 302, 401, 429, 500):
            for path in ("dataset/8", "chart/9"):
                self.override = {
                    (True, path): httpx.Response(status, headers={"Location": "https://other.invalid"})
                }
                with self.assertRaisesRegex(Unverified, "viewer_access_unverified"):
                    self.probe()

    def test_denied_body_cannot_return_object(self):
        self.override = {(True, "chart/9"): httpx.Response(403, json={"result": {"id": 9}})}
        with self.assertRaisesRegex(Unverified, "denial_body"):
            self.probe()

    def test_policy(self):
        owner = self.actors[INDIA]
        for change in (
            {"scope_ref": "viewer:v1"},
            {"grants": frozenset()},
            {"policy_revision": "new"},
            {"principal_id": VIEWER},
            {"expires_at": datetime.now(UTC)},
        ):
            self.actors[INDIA] = replace(owner, **change)
            with self.assertRaisesRegex(Unverified, "local_policy"):
                self.probe()
        self.assertEqual(self.calls, [])

    def test_mapping_and_roles(self):
        for key, data in [
            (
                "dataset/8",
                {"id": 8, "database": {"id": 6}, "table_name": "sales", "schema": "pilot", "sql": None},
            ),
            (
                "dataset/8",
                {
                    "id": 8,
                    "database": {"id": 7},
                    "table_name": "sales",
                    "schema": "pilot",
                    "sql": "select 1",
                },
            ),
            ("chart/9", {"id": 9, "datasource_type": "table", "datasource_id": 7}),
            ("me/roles/", {"roles": {"Gamma": [], "KestrelIndia": [], "Admin": []}}),
            (
                "me/",
                {
                    "id": 1,
                    "username": "kestrel_viewer",
                    "is_active": True,
                    "is_anonymous": False,
                    "groups": [],
                },
            ),
        ]:
            self.override = {(False, key): httpx.Response(200, json={"result": data})}
            with self.assertRaises(Unverified):
                self.probe()

    def test_bounded_and_distinct(self):
        self.override = {(False, "me/"): httpx.Response(200, json={"result": "x" * 262144})}
        with self.assertRaisesRegex(Unverified, "oversize"):
            self.probe()
        self.tokens[INDIA] = self.tokens[VIEWER]
        with self.assertRaisesRegex(Unverified, "session_pair"):
            self.probe()

    def test_no_insecure_origin(self):
        for origin in ("http://bi.invalid", "https://untrusted@bi.invalid", "https://bi.invalid/path"):
            with self.assertRaisesRegex(Unverified, "origin"):
                replace(self.fixture, origin=origin)
