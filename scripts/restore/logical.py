"""K35. Restore only a verified, local QA snapshot into three unused PG17 targets."""

import subprocess

from scripts.backup.logical import STORES, approved, check_database, cluster, require, verified
from scripts.validation.project import docker


def fresh_db(target, service):
    require(service in STORES, "known target")
    mode = "bi" if service == "bi-db" else service
    runner = "bi-init" if mode == "bi" else "migrate"
    result = target.compose(
        "run",
        "-T",
        "--rm",
        "--no-deps",
        "-e",
        "KESTREL_QA_PROJECT=" + target.name,
        runner,
        "apps.migrate",
        "restore-" + mode,
        check=False,
    )
    require(
        result.returncode == 0 and result.stdout.strip() == ("EMPTY " + mode).encode(), "unused database"
    )


def restore(target, folder, pin):
    with verified(folder, pin) as archives:
        approved(target)
        destinations = {name: cluster(target, name) for name in STORES}
        for name, item in destinations.items():
            require(
                (item.image, item.architecture) == (pin.image, pin.architecture),
                "platform or PostgreSQL image",
            )
            # Verify every target before creating even the first role.
            result = docker(
                "exec",
                item.container,
                "psql",
                "-XAtq",
                "--no-password",
                "-U",
                "postgres",
                "-d",
                "postgres",
                "-c",
                """SELECT current_setting('kestrel.instance'),
                     current_setting('server_version_num')::int/10000,
                     inet_server_addr() IS NULL AND current_setting('listen_addresses')=''
                     AND current_setting('data_checksums')='on'
                     AND NOT EXISTS (SELECT FROM pg_database WHERE datname NOT IN
                       ('postgres','template0','template1'))
                     AND NOT EXISTS (SELECT FROM pg_roles WHERE rolname<>'postgres'
                       AND left(rolname,3)<>'pg_')
                     AND NOT EXISTS (SELECT FROM pg_stat_activity WHERE pid<>pg_backend_pid()
                       AND backend_type='client backend')
                     AND NOT EXISTS (SELECT FROM pg_prepared_xacts)""",
            )
            expected = "bi" if name == "bi-db" else name
            require(
                result.stdout.strip() == f"{expected}|17|t".encode(),
                "target already initialized, in use or incompatible",
            )
        for name in STORES:
            fresh_db(target, name)
        for name, item in destinations.items():
            require(cluster(target, name) == item, "restored target replaced")
            # pg_restore receives only the verified descriptors held since
            # preflight. Never use --clean, --create or a globals dump.
            result = subprocess.run(
                [
                    "docker",
                    "exec",
                    "-i",
                    item.container,
                    "pg_restore",
                    "--no-password",
                    "--exit-on-error",
                    "--single-transaction",
                    "--no-tablespaces",
                    "-U",
                    "postgres",
                    "-d",
                    item.database,
                ],
                stdin=archives[name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=120,
            )
            require(result.returncode == 0, "restore " + name)
        approved(target)
        for name, item in destinations.items():
            require(cluster(target, name) == item, "target restarted")
            check_database(target.compose, name)
    # Only after every import passed can the verified installer check the
    # pre-existing release, seed markers, roles and BI fixture in place.
    for runner in ("migrate", "bi-init"):
        result = target.compose("run", "-T", "--rm", "--no-deps", runner)
        require(b"APPLIED " not in result.stdout, "unexpected upgrade")
    approved(target)
