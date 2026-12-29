import asyncio
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx

from checks.identities import INDIA, OTHER, TENANT, add_subject
from checks.install import CONTROL, connect
from src.kestrel.http.auth import Identity, SyntheticIssuer
from src.kestrel.http.routes import Problem, create_api
from src.kestrel.store import scoped, service_pool, transaction


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.issuer = SyntheticIssuer(environment="development")
        self.pool = self.enterContext(service_pool("k_api", size=1))
        self.auth = Identity(self.issuer, self.pool)
        self.admin = self.enterContext(connect(CONTROL))
        self.subject = "synthetic-" + uuid4().hex
        self.principal = add_subject(self.admin, self.subject)
        self.token = self.issuer.issue(self.subject)
        self.actor = self.auth.resolve(self.token, "createThread")
        self.thread = uuid4()
        with scoped(self.pool, self.actor, "createThread") as c:
            c.execute(
                "INSERT INTO threads(tenant_id,thread_id,owner_id,title) VALUES(%s,%s,%s,'Private')",
                (TENANT, self.thread, self.principal),
            )

    def test_role_limits_and_missing_identity(self):
        for subject, op in (
            ("viewer", "createTurn"),
            ("viewer", "reviseDashboard"),
            ("administrator", "listThreads"),
            ("data-steward", "getDashboard"),
            ("unknown", "getResult"),
            ("india", "madeUp"),
        ):
            with self.subTest(subject=subject), self.assertRaises(Problem) as denied:
                self.auth.resolve(self.issuer.issue("synthetic-" + subject), op)
            self.assertEqual(denied.exception.status, 403)
        actor = self.auth.resolve(self.issuer.issue("synthetic-india"), "listThreads")
        self.assertEqual((actor.tenant_id, actor.principal_id), (TENANT, INDIA))
        with (
            self.assertRaises(Problem) as expired,
            scoped(
                self.pool,
                replace(self.actor, expires_at=datetime.now(UTC) - timedelta(seconds=2)),
                "getResult",
            ),
        ):
            self.fail("expired")
        self.assertEqual(expired.exception.status, 401)
        add_subject(self.admin, self.subject, tenant=OTHER)
        with self.assertRaises(Problem):
            self.auth.resolve(self.token, "createThread")

    def test_transaction_bounds_are_local_and_applied_before_use(self):
        query = """SELECT current_setting('statement_timeout'),current_setting('lock_timeout'),
                   current_setting('transaction_timeout'),current_setting('TimeZone')"""
        with self.pool.connection() as c:
            baseline = c.execute(query).fetchone()
        for should_abort in (False, True):
            try:
                with transaction(self.pool) as c:
                    self.assertEqual(c.execute(query).fetchone(), ("3s", "1s", "5s", "UTC"))
                    if should_abort:
                        raise ValueError("rollback")
            except ValueError as exc:
                self.assertEqual(str(exc), "rollback")
            with self.pool.connection() as c:
                self.assertEqual(c.execute(query).fetchone(), baseline)

    def test_reuse_and_rollback(self):
        with self.assertRaises(ValueError), scoped(self.pool, self.actor, "listThreads") as c:
            c.execute("SELECT set_config('kestrel.lease_token',%s,false)", (str(uuid4()),))
            raise ValueError("rollback")
        with self.pool.connection() as c:
            c.execute("SELECT set_config('kestrel.tenant_id',%s,false)", (str(TENANT),))
            c.execute("SELECT set_config('kestrel.principal_id',%s,false)", (str(self.principal),))
        with transaction(self.pool) as c:
            self.assertEqual(c.execute("SELECT count(*) FROM threads").fetchone(), (0,))
            for field in ("tenant_id", "principal_id", "lease_token", "scope_ref"):
                self.assertEqual(
                    c.execute(
                        "SELECT nullif(current_setting(%s,true),'')", ("kestrel." + field,)
                    ).fetchone(),
                    (None,),
                )

        def read(subject):
            actor = self.auth.resolve(self.issuer.issue(subject), "getThread")
            with scoped(self.pool, actor, "getThread") as c:
                return c.execute(
                    """SELECT pg_backend_pid(),EXISTS(SELECT FROM threads WHERE thread_id=%s)""",
                    (self.thread,),
                ).fetchone()

        subjects = [self.subject, "synthetic-india", "synthetic-other", "synthetic-viewer"] * 5
        with ThreadPoolExecutor(max_workers=5) as users:
            observations = list(users.map(read, subjects))
        self.assertEqual(len({pid for pid, _ in observations}), 1)
        self.assertEqual([seen for _, seen in observations], [True, False, False, False] * 5)

    def test_permission_updates(self):
        self.admin.execute(
            "UPDATE kestrel.entitlements SET view_dashboard=false,edit_dashboard=false "
            "WHERE principal_id=%s",
            (self.principal,),
        )
        with self.assertRaises(Problem), scoped(self.pool, self.actor, "getResult"):
            self.fail("old authorization")
        with self.assertRaises(Problem):
            self.auth.resolve(self.token, "getDashboard")
        actor = self.auth.resolve(self.token, "getResult")
        self.assertNotEqual(actor.policy_revision, self.actor.policy_revision)
        self.admin.execute(
            "UPDATE kestrel.entitlements SET view_dashboard=true,read_result=false "
            "WHERE principal_id=%s",
            (self.principal,),
        )
        for op in ("getResult", "getTurn", "getTurnEvents", "createTurn"):
            with self.assertRaises(Problem):
                self.auth.resolve(self.token, op)
        self.assertTrue(self.auth.resolve(self.token, "getDashboard").allows("view_dashboard"))
        with self.assertRaises(Problem), scoped(self.pool, actor, "getResult"):
            self.fail("revoked access")

    def test_disabled_and_reenabled(self):
        worker = self.enterContext(service_pool("k_worker", size=1))
        with scoped(worker, self.actor, "createTurn", lease=uuid4()) as c:
            self.assertIsNotNone(
                c.execute("SELECT 1 FROM threads WHERE thread_id=%s", (self.thread,)).fetchone()
            )
        self.admin.execute(
            "UPDATE kestrel.principals SET disabled_at=now() WHERE principal_id=%s", (self.principal,)
        )
        with self.assertRaises(Problem):
            self.auth.resolve(self.token, "listThreads")
        for pool in (self.pool, worker):
            with self.assertRaises(Problem), scoped(pool, self.actor, "listThreads"):
                self.fail("stale actor")
        self.admin.execute(
            "UPDATE kestrel.principals SET disabled_at=NULL WHERE principal_id=%s", (self.principal,)
        )
        with self.assertRaises(Problem), scoped(worker, self.actor, "createTurn"):
            self.fail("old worker binding")
        self.assertNotEqual(self.actor, self.auth.resolve(self.token, "listThreads"))

    def test_http_verification_on_each_request(self):
        async def probe(call):
            with scoped(self.pool, call.principal, call.operation):
                return {"items": []}

        app = create_api(self.auth, {"listThreads": probe})

        async def run():
            async with httpx.AsyncClient(
                base_url="http://localhost", transport=httpx.ASGITransport(app=app)
            ) as api:
                headers = {"Authorization": "Bearer " + self.token}
                self.assertEqual((await api.get("/v1/threads")).status_code, 401)
                self.assertEqual((await api.get("/v1/threads", headers=headers)).status_code, 200)
                self.admin.execute(
                    "UPDATE kestrel.principals SET disabled_at=now() WHERE principal_id=%s",
                    (self.principal,),
                )
                self.assertEqual((await api.get("/v1/threads", headers=headers)).status_code, 403)

        asyncio.run(run())

    def test_locked_grant_revocation(self):
        import psycopg

        # A revocation cannot race through the middle of a unit of work.
        with scoped(self.pool, self.actor, "getThread"):
            with self.assertRaises(psycopg.errors.LockNotAvailable), self.admin.transaction():
                self.admin.execute("SET LOCAL lock_timeout='60ms'")
                self.admin.execute(
                    "UPDATE kestrel.entitlements SET can_analyze=false WHERE principal_id=%s",
                    (self.principal,),
                )
        self.admin.execute(
            "UPDATE kestrel.entitlements SET can_analyze=false WHERE principal_id=%s", (self.principal,)
        )
        with self.assertRaises(Problem), scoped(self.pool, self.actor, "createTurn"):
            self.fail("stale grant")
