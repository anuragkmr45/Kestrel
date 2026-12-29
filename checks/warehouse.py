"""Run with python -B checks/warehouse.py on the disposable PG17 cluster."""
from pathlib import Path
import sys

# Keep the sibling queue command out of standard library imports.
ROOT = Path(__file__).resolve().parents[1]
if sys.path and Path(sys.path[0]).resolve() == ROOT / "checks":
    sys.path.pop(0)
sys.path.insert(0, str(ROOT))

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import replace
from queue import Queue
from threading import Barrier
from datetime import date, datetime, timedelta, timezone
import json
from unittest import TestCase
from uuid import uuid4

import psycopg

from warehouse.adapter import Comparison, Identity, receipt, result_page, json_size

test = TestCase()


def connect(database):
    return psycopg.connect(dbname=database, autocommit=True, connect_timeout=5)


def pages():
    metadata = {"columns": [{"name": "value", "type": "text"}]}
    rows = ((i, [str(i)]) for i in range(1000000))
    page = result_page(metadata, rows, 25, str)
    test.assertEqual(page["next_cursor"], "24")
    test.assertEqual(next(rows)[0], 26)
    wide = {"columns": metadata["columns"] * 100}
    with test.assertRaisesRegex(ValueError, "row_too_wide"):
        result_page(wide, [(0, ["₹" * 8000] * 100)], 100, str)
    with test.assertRaisesRegex(ValueError, "invalid result cell"):
        result_page(metadata, [(0, ["a" * 8001])], 25, str)
    big = ((i, ["₹" * 8000]) for i in range(100))
    page = result_page(metadata, big, 100, str)
    test.assertLessEqual(json_size(page), 1048576)
    test.assertEqual(int(page["next_cursor"]), len(page["rows"]) - 1)
    test.assertEqual(result_page(metadata, [(1, [None])], 1, str)["rows"], [[None]])
    print("PASS bounded iterator, Unicode byte cap, oversize row, null and keyset cursor")


def install(admin, role, request, identity):
    admin.execute((ROOT / "warehouse/001_receipts.sql").read_text())
    admin.execute("""
        CREATE SCHEMA certified;
        CREATE TABLE certified.authorized_members (
            tenant_id uuid, principal_id uuid, scope_ref text, cohort_id uuid,
            product_id varchar(128) NOT NULL, member_rank integer NOT NULL,
            PRIMARY KEY(cohort_id, product_id), UNIQUE(cohort_id, member_rank));
        CREATE TABLE certified.daily_sales (
            snapshot_id uuid, country text, currency text, product_id varchar(128),
            business_day date, net_amount numeric(18,2) NOT NULL,
            PRIMARY KEY(snapshot_id,country,currency,product_id,business_day));
        ALTER TABLE certified.authorized_members ENABLE ROW LEVEL SECURITY;
        CREATE POLICY members ON certified.authorized_members USING (
            tenant_id=current_setting('kestrel.tenant_id',true)::uuid
            AND principal_id=current_setting('kestrel.principal_id',true)::uuid
            AND scope_ref=current_setting('kestrel.scope_ref',true));
        ALTER TABLE certified.daily_sales ENABLE ROW LEVEL SECURITY;
        CREATE POLICY india ON certified.daily_sales USING (
            country='India' AND current_setting('kestrel.scope_ref',true)='India:v1');
    """)
    for rank, product in enumerate(request.members, 1):
        admin.execute("INSERT INTO certified.authorized_members VALUES (%s,%s,%s,%s,%s,%s)",
                      (identity.tenant_id, identity.principal_id, identity.scope_ref,
                       request.cohort_id, product, rank))
    for product, amount in zip("ABCDEF", [50, 60, 40, 20, 10, 100]):
        admin.execute("""INSERT INTO certified.daily_sales VALUES
                      (%s,'India','INR',%s,'2024-01-01',%s),
                      (%s,'India','INR',%s,'2025-01-01',100),
                      (%s,'India','USD',%s,'2024-01-01',500),
                      (gen_random_uuid(),'India','INR',%s,'2024-01-01',700)""",
                      (request.snapshot_id, product, amount, request.snapshot_id, product,
                       request.snapshot_id, product, product))
    admin.execute("CREATE ROLE " + role)
    admin.execute("GRANT USAGE ON SCHEMA certified, kestrel_jobs TO " + role)
    admin.execute("GRANT SELECT ON ALL TABLES IN SCHEMA certified TO " + role)
    admin.execute("GRANT SELECT, INSERT, UPDATE(status,result_id,payload) "
                  "ON kestrel_jobs.receipts TO " + role)


def race_submit_and_stop(name, role, user, request):
    start = Barrier(2, timeout=5)

    def compete(action):
        with connect(name) as client:
            client.execute("SET ROLE " + role)
            start.wait()
            try:
                return receipt(client, user, request, action, max_cost=100000)
            except (psycopg.errors.SerializationFailure, psycopg.errors.LockNotAvailable):
                # A fresh lookup is the only safe retry on a lost race.
                return receipt(client, user, request)

    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(pool.map(compete, ("submit", "stop_if_absent")))
    with connect(name) as inspector:
        inspector.execute("SET ROLE " + role)
        settled = receipt(inspector, user, request)
        test.assertIn(settled["status"], ("ready", "stopped"))
        for reply in replies:
            if reply["status"] != "unknown":
                test.assertEqual(reply, settled)
        test.assertEqual(receipt(inspector, user, request, "submit", max_cost=0.001), settled)
    print("PASS two-session submit and stop race")


def concurrent_lookups(name, role, owner, request, expected):
    """Hold the database pool at two sessions while varying reader demand."""
    pool = Queue(maxsize=2)
    peer = replace(owner, principal_id=uuid4())
    with ExitStack() as sessions:
        for _ in range(2):
            conn = sessions.enter_context(connect(name))
            conn.execute("SET ROLE " + role)
            pool.put(conn)

        def read(user):
            start.wait()
            client = pool.get(timeout=5)
            try:
                actual = receipt(client, user, request)
                test.assertEqual(actual, expected if user == owner else {"status": "unknown"})
            finally:
                pool.put(client)

        for readers in (1, 5, 10, 20):
            start = Barrier(readers, timeout=10)
            identities = [owner if i % 2 == 0 else peer for i in range(readers)]
            with ThreadPoolExecutor(max_workers=readers) as workers:
                list(workers.map(read, identities))
            test.assertEqual(pool.qsize(), 2)
    print("PASS 1/5/10/20 concurrent lookup clients sharing two sessions, owner and peer")


def exercise(admin, name, role, user, request):
    race_submit_and_stop(name, role, user, replace(request, operation_id=uuid4()))
    exchanges = json.loads((ROOT / "examples/api/cohort.json").read_text())
    expected = next(e["response"]["payload"]["rows"] for e in exchanges
                    if e["operationId"] == "getResult")
    with connect(name) as worker:
        worker.execute("SET ROLE " + role)
        test.assertEqual(receipt(worker, user, request)["status"], "unknown")
        with test.assertRaisesRegex(ValueError, "budget"):
            receipt(worker, user, request, "submit", max_cost=0.001)
        test.assertEqual(receipt(worker, user, request)["status"], "unknown")
        first = receipt(worker, user, request, "submit", max_cost=100000)
        test.assertEqual(first["rows"], expected)
    concurrent_lookups(name, role, user, request, first)
    # Discard the original session and change the underlying facts. A new worker
    # must recover the committed rows without computing a new answer.
    admin.execute("DELETE FROM certified.daily_sales WHERE product_id='E'")
    admin.execute("UPDATE certified.daily_sales SET net_amount=0 WHERE product_id='A'")
    with connect(name) as recovery:
        recovery.execute("SET ROLE " + role)
        test.assertEqual(receipt(recovery, user, request), first)
        test.assertEqual(receipt(recovery, user, request, "stop_if_absent"), first)
        test.assertEqual(receipt(recovery, user, request, "submit", max_cost=0.001), first)
        with test.assertRaisesRegex(ValueError, "intent"):
            receipt(recovery, user, replace(request, start=date(2023,1,1)))
        for other in (replace(user, principal_id=uuid4()), replace(user, tenant_id=uuid4()),
                      replace(user, scope_ref="India:v2")):
            test.assertEqual(receipt(recovery, other, request), {"status": "unknown"})
        cancelled = replace(request, operation_id=uuid4())
        test.assertEqual(receipt(recovery, user, cancelled, "stop_if_absent")["status"], "stopped")
        test.assertEqual(receipt(recovery, user, cancelled, "submit", max_cost=100000)["status"], "stopped")
        other = replace(request, operation_id=uuid4())
        updated = receipt(recovery, user, other, "submit", max_cost=100000)
        test.assertEqual(updated["rows"][0], ["A","0.00"])
        test.assertEqual(updated["rows"][-1], ["E",None])
        admin.execute("UPDATE kestrel_jobs.receipts SET revoked_at=now() WHERE operation_id=%s",
                      (other.operation_id,))
        with test.assertRaises(PermissionError):
            receipt(recovery, user, other)
        with test.assertRaises(PermissionError):
            receipt(recovery, user, replace(request, operation_id=uuid4(),
                    expires_at=datetime.now(timezone.utc)-timedelta(seconds=1)), "submit", max_cost=100000)
        admin.execute("DELETE FROM certified.authorized_members WHERE product_id='B'")
        with test.assertRaises(PermissionError):
            receipt(recovery, user, request)
        with test.assertRaises(PermissionError):
            receipt(recovery, user, replace(request, operation_id=uuid4()), "submit", max_cost=100000)
        test.assertEqual(admin.execute("SELECT count(*) FROM kestrel_jobs.receipts").fetchone()[0], 4)
    print("PASS T4 SQL, cost rejection, lost reply, duplicate, changed intent, late submit, "
          "scope, revocation, expiry, missing versus zero")


if __name__ == "__main__":
    pages()
    database = "wh_" + uuid4().hex[:12]
    worker_role = "worker_" + database
    identity = Identity(uuid4(), uuid4(), "India:v1")
    comparison = Comparison(uuid4(), uuid4(), uuid4(), tuple("ABCDE"), date(2024,1,1),
                            date(2025,1,1), "India", "INR",
                            datetime.now(timezone.utc) + timedelta(days=1))
    with connect("postgres") as cluster:
        if cluster.info.server_version // 10000 != 17:
            raise RuntimeError("Requires a disposable PostgreSQL 17 cluster")
        cluster.execute("CREATE DATABASE " + database)
        try:
            with connect(database) as admin:
                install(admin, worker_role, comparison, identity)
                exercise(admin, database, worker_role, identity, comparison)
        finally:
            cluster.execute("DROP DATABASE " + database)
            cluster.execute("DROP ROLE IF EXISTS " + worker_role)
