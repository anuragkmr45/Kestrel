"""K27 private ARM64 lab. The injected grant changes only touch a new test database."""

import json

from scripts.validation.project import disposable, docker


def require(ok):
    if not ok:
        raise RuntimeError("Superset Docker acceptance failed")


def verify(trial):
    run = trial.compose
    run("up", "-d", "bi-check", timeout=240)
    service = run("ps", "--all", "-q", "bi-check").stdout.strip().decode()
    require(service and docker("wait", service, timeout=80).stdout.strip() == b"0")
    require(b"PASS K27 independent grants" in docker("logs", service).stdout)

    def sql(statement):
        return run(
            "exec",
            "-T",
            "bi-db",
            "psql",
            "-XAtq",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "postgres",
            "-d",
            "kestrel_bi_meta",
            "-c",
            statement,
        ).stdout.strip()

    def check(failure=None):
        outcome = run("run", "--rm", "--no-deps", "-T", "bi-check", check=False)
        if failure is None:
            require(outcome.returncode == 0 and b"PASS K27 independent grants" in outcome.stdout)
        else:
            require(outcome.returncode != 0 and failure in outcome.stderr)

    def counts():
        return sql("""SELECT (SELECT count(*) FROM ab_user),(SELECT count(*) FROM dbs),
            (SELECT count(*) FROM tables),(SELECT count(*) FROM slices),(SELECT count(*) FROM dashboards),
            (SELECT count(*) FROM logs)""")

    def identities():
        return sql("""SELECT (SELECT id FROM dbs),(SELECT id FROM tables),(SELECT id FROM slices),
                    (SELECT min(id) FROM ab_user),(SELECT max(id) FROM ab_user)""")

    def posture():
        ref = run("ps", "-q", "superset").stdout.strip().decode()
        (record,) = json.loads(docker("inspect", ref).stdout)
        host = record["HostConfig"]
        require(
            record["Config"]["User"] == "1000:1000"
            and host["ReadonlyRootfs"]
            and host["NetworkMode"] == "none"
            and not host.get("PortBindings")
            and "ALL" in host["CapDrop"]
            and "no-new-privileges:true" in host["SecurityOpt"]
            and not host["Privileged"]
            and not any(m.get("Source", "").endswith("docker.sock") for m in record["Mounts"])
        )

    posture()
    before = counts()
    original = identities()
    require(before == b"2|1|1|1|0|0")
    run(
        "exec",
        "-T",
        "superset",
        "python",
        "-IB",
        "-c",
        "import psycopg2; c=psycopg2.connect(host='/run/kestrel/warehouse',port=54717,dbname='kestrel_warehouse',user='k_bi_reader'); "
        "q=c.cursor(); q.execute('SELECT * FROM bi_fixture.sales LIMIT 2'); assert q.fetchall()==[(2025,400)]; "
        "q.execute('SHOW transaction_read_only'); assert q.fetchone()==('on',); c.close()",
    )
    run("up", "--force-recreate", "--no-deps", "--wait", "-d", "superset", timeout=180)
    posture()
    check()
    require(counts() == before and identities() == original)
    sql("""WITH g AS (INSERT INTO ab_group(id,name) VALUES (-1,'synthetic') RETURNING id)
        INSERT INTO ab_user_group(id,group_id,user_id)
        SELECT -1,g.id,u.id FROM g,ab_user u WHERE u.username='kestrel_viewer'""")
    check(b"operator_accounts")
    sql("DELETE FROM ab_user_group WHERE id=-1")
    sql("""INSERT INTO ab_permission_view_role(id,role_id,permission_view_id)
        SELECT -1,v.id,p.permission_view_id FROM ab_role v,ab_role o
        JOIN ab_permission_view_role p ON p.role_id=o.id WHERE v.name='KestrelViewer' AND o.name='KestrelIndia'""")
    check(b"operator_permissions")
    sql("DELETE FROM ab_permission_view_role WHERE id=-1")
    check()
    sql("UPDATE ab_user SET active=false WHERE username='kestrel_india'")
    check(b"operator_accounts")
    run("up", "--force-recreate", "--no-deps", "--wait", "-d", "superset", timeout=180)
    check(b"operator_accounts")
    require(counts() == before and identities() == original)
    ref = run("ps", "-q", "superset").stdout.strip().decode()
    run("stop", "--timeout", "8", "superset")
    require(docker("wait", ref, timeout=10).stdout.strip() == b"0")
    print(
        "PASS K27 two sessions, two restarts, isolated grants, hidden group, revocation, no writes or request logs"
    )


if __name__ == "__main__":
    with disposable() as trial:
        verify(trial)
