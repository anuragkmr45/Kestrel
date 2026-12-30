"""Test publisher isolation on a private check database. The transaction always rolls back."""

import os

from apps import migrate
from apps.interactive.install import profile, sync


def require(ok):
    if not ok:
        raise ValueError("interactive registry check")


def verify():
    require(
        profile() == "local_test" and os.environ["KESTREL_INTERACTIVE"].startswith("kestrel-live-check-")
    )
    with migrate.admin("warehouse", migrate.WAREHOUSE) as c:

        def read(statement):
            return c.execute(statement).fetchone()[0]

        previous = read("SELECT revision FROM insight.epoch WHERE NOT dirty")
        with c.transaction(force_rollback=True):
            c.execute("SET LOCAL ROLE k_warehouse_owner")
            c.execute("SET LOCAL search_path=pg_catalog")
            c.execute("SET LOCAL statement_timeout='4s'")
            c.execute("SET LOCAL lock_timeout='2s'")
            stamp = read("SELECT max(changed_at) FROM insight.document WHERE domain='Retail'")
            c.execute("""
                CREATE SCHEMA observatory;
                CREATE TABLE observatory.shifts (
                    shift_no integer PRIMARY KEY, lab text, weight numeric,
                    currency_key text, purchase numeric, restricted_text text
                );
                GRANT USAGE ON SCHEMA observatory TO k_executor;
                GRANT SELECT ON observatory.shifts TO k_executor;
                INSERT INTO insight.domain(namespace,label,classification)
                    VALUES('observatory'::regnamespace,'Experimental','synthetic');
                INSERT INTO insight.field VALUES
                  ('observatory.shifts'::regclass,3,'{"aggregates":["avg"],"unit":"mg"}'),
                  ('observatory.shifts'::regclass,5,'{"aggregates":["sum"],"currency":"currency_key"}'),
                  ('observatory.shifts'::regclass,6,'{"roles":["group"],"classification":"masked"}');
                INSERT INTO insight.metric VALUES
                  ('observatory.shifts'::regclass,'mean_mass',1,true,
                    '{"description":"Average mass per shift.","grain":"shift",
                    "requires":["weight"],"operation":"avg","field":"weight","unit":"mg",
                    "dimensions":["lab"],"timezone":"UTC","calendar":"gregorian"}');
                INSERT INTO insight.metric SELECT relation,'unbound',1,true,
                    definition||'{"where":{"restricted_text":"unreviewed"}}'::jsonb
                    FROM insight.metric WHERE relation='observatory.shifts'::regclass AND name='mean_mass';
            """)
            require(read("SELECT dirty FROM insight.epoch"))
            sync(c)

            def labels():
                return set(
                    read("SELECT array_agg(label) FROM insight.document WHERE domain='Experimental'")
                )

            allowed = {"shifts", "shift_no", "lab", "weight", "currency_key", "purchase", "mean_mass"}
            require(labels() == allowed)
            require(
                not read(
                    "SELECT EXISTS(SELECT FROM insight.posting WHERE relation='observatory.shifts'::regclass AND term IN ('i:restricted_text','i:unbound'))"
                )
            )
            current = read("SELECT revision FROM insight.epoch WHERE NOT dirty")
            require(current != previous)
            sync(c)
            require(current == read("SELECT revision FROM insight.epoch WHERE NOT dirty"))
            c.execute("REVOKE SELECT ON observatory.shifts FROM k_executor")
            c.execute("GRANT SELECT(shift_no,lab,purchase) ON observatory.shifts TO k_executor")
            require(read("SELECT dirty FROM insight.epoch"))
            sync(c)
            require(labels() == {"shifts", "shift_no", "lab"})
            require(read("SELECT max(changed_at) FROM insight.document WHERE domain='Retail'") == stamp)
            c.execute("ALTER TABLE observatory.shifts RENAME COLUMN lab TO site")
            sync(c)
            require(labels() == {"shifts", "shift_no", "site"})
            c.execute("REVOKE USAGE ON SCHEMA observatory FROM k_executor")
            sync(c)
            require(not read("SELECT EXISTS(SELECT FROM insight.document WHERE domain='Experimental')"))
        require(read("SELECT revision FROM insight.epoch WHERE NOT dirty") == previous)
        require(read("SELECT to_regnamespace('observatory') IS NULL"))
    print(
        "PASS masked fields, certified inputs, currency withdrawal, unchanged metadata, rename and revocation"
    )


if __name__ == "__main__":
    verify()
