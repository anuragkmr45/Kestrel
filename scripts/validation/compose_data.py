"""Verify the Docker data plane including forced database restarts, isolated from development."""

import concurrent.futures

from scripts.validation.project import disposable


def require(ok):
    if not ok:
        raise RuntimeError("Database acceptance failed")


def verify(trial):
    run = trial.compose
    run("up", "-d", "--wait", "control", "warehouse")

    def migrate():
        return run("run", "--rm", "--no-deps", "-T", "migrate").stdout.splitlines()

    def query(service, statement):
        return run(
            "exec",
            "-T",
            service,
            "psql",
            "-XAtq",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "postgres",
            "-d",
            "kestrel_" + service,
            "-c",
            statement,
        ).stdout.strip()

    def fingerprint():
        return (
            query("control", "SELECT string_agg(digest,',' ORDER BY version) FROM installation.ledger"),
            query(
                "warehouse", "SELECT string_agg(digest,',' ORDER BY version) FROM installation.ledger"
            ),
            query(
                "control", "SELECT catalogue_id FROM kestrel.catalogue_releases WHERE status='active'"
            ),
            query("control", "SELECT count(*) FROM kestrel.principals"),
            query("warehouse", "SELECT max(captured_at) FROM sales_source.snapshots"),
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as group:
        launches = list(group.map(lambda _: migrate(), range(2)))
    baseline = fingerprint()
    require(all(baseline) and baseline[3] == b"6")
    expected = sum(len(row.split(b",")) for row in baseline[:2])
    require(
        expected >= 19
        and sum(line.startswith(b"APPLIED ") for out in launches for line in out) == expected
    )
    for service in ("control", "warehouse"):
        require(
            query(
                service, "SELECT inet_server_addr() IS NULL AND current_setting('listen_addresses')=''"
            )
            == b"t"
        )
    require(
        query("warehouse", "SELECT datconnlimit FROM pg_database WHERE datname=current_database()")
        == b"2"
    )
    require(
        query(
            "warehouse",
            "SELECT has_table_privilege('k_results','kestrel_jobs.receipts','SELECT') AND NOT has_table_privilege('k_results','kestrel_jobs.receipts','UPDATE,DELETE,INSERT')",
        )
        == b"t"
    )
    run("up", "--force-recreate", "--wait", "-d", "control", "warehouse")
    require(migrate() == [b"READY control", b"READY warehouse"] and baseline == fingerprint())
    # Only in the newly generated test project. Simulate a modified migration history.
    query("control", "UPDATE installation.ledger SET digest=repeat('0',64) WHERE version='001'")
    require(run("run", "--rm", "--no-deps", "-T", "migrate", check=False).returncode != 0)
    require(query("control", "SELECT digest FROM installation.ledger WHERE version='001'") == b"0" * 64)
    print(
        "PASS Docker PG17 two installers,",
        expected,
        "migrations, scoped roles, volume restart and drift refusal",
    )


if __name__ == "__main__":
    with disposable() as trial:
        verify(trial)
