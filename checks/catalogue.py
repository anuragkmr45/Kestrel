"""K20 synthetic publisher. Uses only the protected disposable cluster in checks.install."""

import sys
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from checks.identities import TENANT
from checks.isolated_pg import disposable


@contextmanager
def publisher(c, tenant=TENANT):
    with c.transaction():
        c.execute("SET LOCAL ROLE k_catalogue; SET LOCAL search_path=pg_catalog,kestrel")
        c.execute("SELECT set_config('kestrel.tenant_id',%s,true)", (str(tenant),))
        c.execute("SELECT pg_advisory_xact_lock(196023,20)")
        yield


def refresh(c, *, count=0, tenant=TENANT):
    if count not in (0, 100, 10000):
        raise ValueError("fixture_size")
    domain = "r07" if count else "sales"
    release = uuid4()
    with publisher(c, tenant):
        c.execute(
            """INSERT INTO catalogue_releases(tenant_id,catalogue_id,domain,source_revision,status)
                VALUES(%s,%s,%s,%s,'building')""",
            (tenant, release, domain, f"synthetic-{domain}-v1"),
        )
        if count:
            index_scale(c, tenant, release, count)
        else:
            index_sales(c, tenant, release)
        c.execute(
            """UPDATE catalogue_releases SET status='retired'
                WHERE tenant_id=%s AND domain=%s AND status='active'""",
            (tenant, domain),
        )
        c.execute(
            """UPDATE catalogue_releases SET status='active'
                WHERE tenant_id=%s AND catalogue_id=%s""",
            (tenant, release),
        )
    return release


def index_sales(c, tenant, release):
    ids = {}
    for key, kind, revision, description, scope in [
        ("net_revenue", "metric", 5, "Net revenue in INR after eligible deductions", "india:v1"),
        ("certified.daily_sales", "dataset", 1, "Daily synthetic sales", "india:v1"),
        ("product_id", "column", 1, "Product identifier", "india:v1"),
        ("business_day", "column", 1, "Invoice date in Asia/Kolkata", "india:v1"),
        ("regional_sales", "dataset", 1, "Regional net revenue", "regional:v1"),
    ]:
        ids[key] = uuid4()
        c.execute(
            """INSERT INTO catalogue_items
            (tenant_id,catalogue_id,item_id,kind,item_key,revision,description,definition,access_key)
            VALUES(%s,%s,%s,%s,%s,%s,%s,'{}',%s)""",
            (tenant, release, ids[key], kind, key, revision, description, scope),
        )
    for key in ("net_revenue", "regional_sales"):
        c.execute(
            "INSERT INTO catalogue_aliases VALUES(%s,%s,'sales amount',%s,NULL)",
            (tenant, release, ids[key]),
        )
    for source, target, relation in [
        ("net_revenue", "certified.daily_sales", "requires"),
        ("certified.daily_sales", "business_day", "contains"),
        ("certified.daily_sales", "product_id", "contains"),
        ("regional_sales", "product_id", "contains"),
    ]:
        c.execute(
            "INSERT INTO catalogue_links VALUES(%s,%s,%s,%s,%s,'{}')",
            (tenant, release, ids[source], ids[target], relation),
        )


def index_scale(c, tenant, release, count):
    # R07 ordered binary tree, 50 metadata fields per node. No warehouse connection.
    args = (tenant, release, count)
    c.execute(
        """INSERT INTO catalogue_items
        (tenant_id,catalogue_id,item_id,kind,item_key,revision,description,definition,access_key)
        SELECT %s,%s,lpad(to_hex(i),32,'0')::uuid,'dataset','table_'||i,1,
               'Synthetic relation '||i,'{}','india:v1'
        FROM generate_series(1,%s::int) i""",
        args,
    )
    c.execute(
        """INSERT INTO catalogue_items
        (tenant_id,catalogue_id,item_id,kind,item_key,revision,description,definition,access_key)
        SELECT %s,%s,lpad(to_hex(i*100+n+10000),32,'0')::uuid,'column','table_'||i||'.col_'||n,1,
               'Field '||n||' for relation '||i,jsonb_build_object('relation',i,'field',n),'india:v1'
        FROM generate_series(1,%s::int) i CROSS JOIN generate_series(1,50) n""",
        args,
    )
    c.execute(
        """INSERT INTO catalogue_links
        SELECT %s,%s,lpad(to_hex(i),32,'0')::uuid,lpad(to_hex(i/2),32,'0')::uuid,
               'approved_join','{"left":"col_1","right":"col_2"}'::jsonb
        FROM generate_series(2,%s::int) i""",
        args,
    )


if __name__ == "__main__":
    with disposable(Path(".private/pg17/bin")) as (_, invoke):
        invoke(sys.executable, "-B", "-m", "checks.install")
        invoke(sys.executable, "-B", "-m", "unittest", "tests.db.test_catalogue", "-v")
        invoke(sys.executable, "-B", "-m", "checks.catalogue_scale")
