"""Exercise in-flight cancellation and post-cancel reuse on the private test socket."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import time
from unittest import TestCase

import psycopg
from psycopg.pq import TransactionStatus


def exercise():
    host = Path(os.environ["PGHOST"])
    if not host.is_absolute() or not host.name.startswith("kestrel-pg-"):
        raise RuntimeError("Use checks/isolated_pg.py")
    test = TestCase()
    with psycopg.connect(autocommit=True) as job, psycopg.connect(autocommit=True) as probe:
        test.assertEqual(job.info.server_version // 10000, 17)
        test.assertEqual(job.execute("SHOW listen_addresses").fetchone(), ("",))
        test.assertIsNone(job.execute("SELECT inet_server_addr()").fetchone()[0])
        job.execute("SET default_transaction_read_only=on")
        job.execute("SET statement_timeout='5s'")
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(job.execute, "SELECT pg_sleep(15)")
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                waiting = probe.execute(
                    "SELECT wait_event FROM pg_stat_activity WHERE pid=%s",
                    (job.info.backend_pid,),
                ).fetchone()
                if waiting == ("PgSleep",):
                    job.cancel_safe(timeout=2)
                    break
                time.sleep(0.01)
            else:
                raise AssertionError("Query never reached its wait")
            with test.assertRaises(psycopg.errors.QueryCanceled) as stopped:
                future.result(timeout=3)
            test.assertIn("user request", str(stopped.exception))
        test.assertEqual(job.info.transaction_status, TransactionStatus.IDLE)
        test.assertEqual(job.execute("SELECT 42").fetchone(), (42,))
        with test.assertRaises(psycopg.errors.ReadOnlySqlTransaction):
            job.execute("CREATE TABLE unexpected_write(id int)")
        test.assertEqual(job.info.transaction_status, TransactionStatus.IDLE)
    print("PASS client cancellation, read-only denial and idle connection reuse")


if __name__ == "__main__":
    exercise()
