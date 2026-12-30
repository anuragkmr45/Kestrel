"""Isolated PostgreSQL extension checks. Never use either pinned project."""

import os

from apps import migrate
from apps.interactive.catalogue import browse, domains, rank
from apps.interactive.install import profile, sync


def require(ok):
    if not ok:
        raise ValueError("interactive discovery check")


def verify():
    require(
        profile() == "local_test" and os.environ["KESTREL_INTERACTIVE"].startswith("kestrel-live-check-")
    )
    with migrate.admin("warehouse", migrate.WAREHOUSE) as c:
        before = c.execute("SELECT revision FROM insight.epoch WHERE NOT dirty").fetchone()
        with c.transaction(force_rollback=True):
            c.execute("SET LOCAL ROLE k_warehouse_owner")
            c.execute("SET LOCAL search_path=pg_catalog")
            c.execute("SET LOCAL statement_timeout='4s'")
            c.execute("SET LOCAL lock_timeout='2s'")
            c.execute("""
                CREATE SCHEMA observatory;
                CREATE TABLE observatory.shifts (n integer PRIMARY KEY, lab text, weight numeric, hidden text);
                GRANT USAGE ON SCHEMA observatory TO k_executor;
                GRANT SELECT(n,lab,weight) ON observatory.shifts TO k_executor;
                INSERT INTO insight.domain(namespace,label,classification)
                    VALUES('observatory'::regnamespace,'Experimental','synthetic');
                INSERT INTO insight.field VALUES
                  ('observatory.shifts'::regclass,3,'{"aggregates":["avg"],"unit":"mg"}');
                INSERT INTO insight.metric VALUES
                  ('observatory.shifts'::regclass,'mean_mass',1,true,
                    '{"description":"Average mass per shift.","grain":"shift",
                    "requires":["weight"],"operation":"avg","field":"weight","unit":"mg",
                    "dimensions":["lab"],"timezone":"UTC","calendar":"gregorian"}');
            """)
            # New and overlapping domains. The second namespace has a homonym.
            c.execute("""
                CREATE SCHEMA timelog;
                CREATE TABLE timelog.shifts (event_id integer PRIMARY KEY, station_name text);
                GRANT USAGE ON SCHEMA timelog TO k_executor;
                GRANT SELECT(event_id,station_name) ON timelog.shifts TO k_executor;
                INSERT INTO insight.domain(namespace,label,classification)
                    VALUES ('timelog'::regnamespace,'Timekeeping','synthetic');
                INSERT INTO insight.topic(relation,label,approved)
                VALUES ('timelog.shifts'::regclass,'Cross-site',true),
                       ('observatory.shifts'::regclass,'Cross-site',true),
                       ('timelog.shifts'::regclass,'Unapproved',false);
                INSERT INTO insight.metric
                  SELECT relation, 'assay_'||lpad(n::text,2,'0'),1,n<>16,
                    definition||jsonb_build_object('description','Calibrated mass channel '||n)
                  FROM insight.metric CROSS JOIN generate_series(1,16) n
                  WHERE name='mean_mass' AND relation='observatory.shifts'::regclass;
            """)
            sync(c)
            c.execute("""SELECT set_config('kestrel.tenant_id',tenant::text,true),
                 set_config('kestrel.principal_id',principal::text,true),
                 set_config('kestrel.scope_ref',scope,true) FROM insight.subject""")
            c.execute("SET LOCAL ROLE k_results")
            require("Cross-site" in domains(c) and "Unapproved" not in domains(c))

            def read_page(category="table", **overrides):
                query = {
                    "category": category,
                    "table": 0,
                    "after": "",
                    "domain": "Cross-site",
                    "query": "",
                }
                return browse(c, **{**query, **overrides})

            docs = read_page()["items"]
            require({item["name"] for item in docs} == {"timelog.shifts", "observatory.shifts"})
            require(
                [item["name"] for item in read_page(query="timelog.shifts")["items"]]
                == ["timelog.shifts"]
            )
            other = next(item["id"] for item in docs if item["name"] == "timelog.shifts")
            require(rank(c, "Which fields are in timelog.shifts?") == [(other, 90.0)])
            require(not rank(c, "missing.shifts"))
            require(not read_page(query="timelog.shifts", domain="Experimental")["items"])
            one = read_page("metric")
            two = read_page("metric", after=one["after"])
            shown = one["items"] + two["items"]
            require(len(one["items"]) == 12 and len(two["items"]) == 4 and not two["after"])
            require(
                {x["name"] for x in shown} == {"mean_mass", *(f"assay_{i:02}" for i in range(1, 16))}
            )
            require(all(x["source"] == "observatory.shifts" for x in shown))
            hit = read_page("metric", query="assay_15")["items"]
            require(len(hit) == 1 and hit[0]["definition"] == "Calibrated mass channel 15")
            require(not read_page("metric", query="assay_16")["items"])
            require(not read_page("metric", domain="Timekeeping")["items"])
            c.execute("SET LOCAL ROLE k_warehouse_owner")
            c.execute("ALTER TABLE timelog.shifts RENAME TO crossings")
            sync(c)
            c.execute("SET LOCAL ROLE k_results")
            require(not rank(c, "timelog.shifts") and rank(c, "timelog.crossings") == [(other, 90.0)])
            c.execute("SET LOCAL ROLE k_warehouse_owner")

            c.execute("REVOKE SELECT(weight) ON observatory.shifts FROM k_executor")
            sync(c)
            c.execute("SET LOCAL ROLE k_results")
            require(not read_page("metric")["items"])
            c.execute("SELECT set_config('kestrel.scope_ref','',true)")
            require(not domains(c) and not rank(c, "timelog.crossings"))
            try:
                read_page("metric")
            except PermissionError:
                pass
            else:
                raise AssertionError("unscoped metric page")
        require(
            before
            and c.execute("SELECT revision FROM insight.epoch WHERE NOT dirty").fetchone() == before
        )
        require(
            c.execute("SELECT to_regnamespace('observatory'),to_regnamespace('timelog')").fetchone()
            == (None, None)
        )
    print(
        "PASS two overlapping domains, qualified homonyms, rename, 16 certified metrics across two pages, hidden and withdrawn fields, rollback"
    )


if __name__ == "__main__":
    verify()
