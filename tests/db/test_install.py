"""K06 acceptance uses actual peer-mapped logins, never SET ROLE from the runtime."""

import unittest
from hashlib import sha256
from uuid import uuid4

import psycopg

from checks.install import CONTROL, LOGINS, MIGRATIONS, ROOT, WAREHOUSE, connect, install, migrate


def bind(conn, tenant, principal, scope="india"):
    for field, value in (("tenant_id", tenant), ("principal_id", principal), ("scope_ref", scope)):
        if value is not None:
            conn.execute("SELECT set_config(%s,%s,true)", ("kestrel." + field, str(value)))


class Provisioning(unittest.TestCase):
    def test_ledger_and_isolation(self):
        with self.assertRaises(PermissionError):
            install(dataset="customer")
        for name in (CONTROL, WAREHOUSE):
            other = CONTROL if name == WAREHOUSE else WAREHOUSE
            with connect(name) as owner:
                schema = "kestrel" if name == WAREHOUSE else "kestrel_jobs"
                self.assertEqual(
                    owner.execute("select to_regnamespace(%s)", (schema,)).fetchone(), (None,)
                )
                self.assertEqual(
                    owner.execute(
                        "select path,digest from installation.ledger order by version"
                    ).fetchall(),
                    [(p, sha256((ROOT / p).read_bytes()).hexdigest()) for p in MIGRATIONS[name]],
                )
                migrate(owner, MIGRATIONS[name][0])
                with self.assertRaisesRegex(RuntimeError, "digest drift"):
                    migrate(owner, MIGRATIONS[other][0])
                self.assertEqual(
                    owner.execute("""SELECT count(*) FROM pg_tables WHERE
                    schemaname IN ('kestrel','kestrel_jobs') AND NOT rowsecurity""").fetchone(),
                    (0,),
                )
            for role in LOGINS[name]:
                with self.subTest(role=role), connect(name, role) as c:
                    self.assertEqual(
                        c.execute(
                            """SELECT current_user, session_user,
                        rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolinherit,
                        has_database_privilege(current_user,%s,'connect'),
                        has_database_privilege(current_user,current_database(),'temp')
                        FROM pg_roles WHERE rolname=current_user""",
                            (other,),
                        ).fetchone(),
                        (role, role, False, False, False),
                    )
                    for stmt in (
                        "SELECT * FROM installation.ledger",
                        "CREATE TABLE public.x(n integer)",
                        "SET ROLE k_control_owner",
                        "SET ROLE k_warehouse_owner",
                    ):
                        with self.assertRaises(
                            (psycopg.errors.InsufficientPrivilege, psycopg.errors.ReadOnlySqlTransaction)
                        ):
                            c.execute(stmt)
                with self.assertRaises(psycopg.OperationalError):
                    connect(other, role)

    def test_private_control(self):
        tenant, actor, peer, thread, branch, turn = [uuid4() for _ in range(6)]
        with connect(CONTROL) as seed:
            for who in (actor, peer):
                seed.execute(
                    "INSERT INTO kestrel.principals VALUES (%s,%s,'synthetic',%s)",
                    (tenant, who, str(who)),
                )
        with connect(CONTROL, "k_api") as api, api.transaction():
            bind(api, tenant, actor)
            api.execute(
                "INSERT INTO threads (tenant_id,thread_id,owner_id,title) VALUES (%s,%s,%s,'Test')",
                (tenant, thread, actor),
            )
            api.execute(
                "INSERT INTO branches(tenant_id,thread_id,branch_id,is_root) VALUES (%s,%s,%s,true)",
                (tenant, thread, branch),
            )
            api.execute(
                """INSERT INTO turns (tenant_id,turn_id,thread_id,branch_id,expected_version,
                input_text,release_id) VALUES (%s,%s,%s,%s,0,'India',gen_random_uuid())""",
                (tenant, turn, thread, branch),
            )
            self.assertEqual(api.execute("select append_event(%s,%s)", (tenant, turn)).fetchone(), (1,))
            for stmt in (
                "UPDATE branches SET version = 1",
                "DELETE FROM threads",
                "UPDATE principals SET disabled_at = now()",
                "UPDATE analysis_states SET state='{}'",
                "UPDATE turns SET input_text='hidden'",
                "SELECT * FROM audit",
                "INSERT INTO results DEFAULT VALUES",
                "DELETE FROM catalogue_items",
                "UPDATE idempotency SET receipt='{}'",
            ):
                with (
                    self.subTest(stmt=stmt),
                    self.assertRaises(psycopg.errors.InsufficientPrivilege),
                    api.transaction(),
                ):
                    api.execute(stmt)
        for login in LOGINS[CONTROL]:
            with connect(CONTROL, login) as c:
                for active_tenant, active_id, expected in (
                    (tenant, actor, 1),
                    (tenant, peer, 0),
                    (tenant, None, 0),
                    (uuid4(), actor, 0),
                    (None, None, 0),
                    (tenant, actor, 1),
                ):
                    with self.subTest(role=login), c.transaction():
                        bind(c, active_tenant, active_id)
                        self.assertEqual(
                            c.execute(
                                "SELECT count(*) FROM turn_events WHERE turn_id=%s", (turn,)
                            ).fetchone(),
                            (expected,),
                        )
        with connect(CONTROL) as seed:
            seed.execute(
                "UPDATE kestrel.principals SET disabled_at=now() WHERE principal_id=%s", (actor,)
            )
        with connect(CONTROL, "k_api") as api, api.transaction():
            bind(api, tenant, actor)
            self.assertIsNone(
                api.execute("SELECT * FROM threads WHERE thread_id=%s", (thread,)).fetchone()
            )
            with self.assertRaises(psycopg.errors.InsufficientPrivilege), api.transaction():
                api.execute(
                    "INSERT INTO threads(tenant_id,thread_id,owner_id,title) VALUES (%s,%s,%s,'X')",
                    (tenant, uuid4(), actor),
                )

    def test_two_warehouse_sessions_across_both_logins(self):
        with connect(WAREHOUSE, "k_reader"), connect(WAREHOUSE, "k_executor"):
            with self.assertRaises(psycopg.OperationalError):
                connect(WAREHOUSE, "k_executor")
        with connect(WAREHOUSE, "k_executor") as c:
            self.assertEqual(c.execute("select 1").fetchone(), (1,))

    def test_private_receipt(self):
        tenant, actor, op = uuid4(), uuid4(), uuid4()
        with connect(WAREHOUSE, "k_reader") as reader:
            self.assertEqual(reader.execute("show transaction_read_only").fetchone(), ("on",))
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                reader.execute("select * from kestrel_jobs.receipts")
        with connect(WAREHOUSE, "k_executor") as c:
            with c.transaction():
                bind(c, tenant, actor)
                c.execute(
                    """INSERT INTO kestrel_jobs.receipts(tenant_id,operation_id,principal_id,
                    scope_ref,request,status,expires_at) VALUES (%s,%s,%s,'india','{}','stopped',
                    now()+interval '1 day')""",
                    (tenant, op, actor),
                )
            for user, scope, visible in (
                (actor, "india", True),
                (uuid4(), "india", False),
                (actor, "other", False),
                (actor, None, False),
                (None, "india", False),
            ):
                with c.transaction():
                    bind(c, tenant, user, scope)
                    self.assertEqual(
                        c.execute(
                            """SELECT EXISTS(SELECT FROM kestrel_jobs.receipts
                        WHERE operation_id=%s)""",
                            (op,),
                        ).fetchone(),
                        (visible,),
                    )
            for stmt in (
                "DELETE FROM kestrel_jobs.receipts",
                "UPDATE kestrel_jobs.receipts SET request='{}'",
            ):
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    c.execute(stmt)
