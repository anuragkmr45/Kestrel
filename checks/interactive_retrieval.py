"""Bounded retrieval evaluation. Never run in a human, proof or automated inference session.

Compare lexical/pg_trgm top five with the full bounded catalogue projection including
approved aliases and related columns. Questions and expected references stay in QA.
No model is called and wire bytes must never be reported as token counts.
"""

import os
import resource
from statistics import median
from time import perf_counter_ns

from apps import migrate
from apps.interactive.catalogue import rank, relations, snapshot
from apps.interactive.context import Bounds, project
from apps.interactive.install import profile, sync
from src.kestrel.http.contract import encode


def require(ok, label):
    if not ok:
        raise AssertionError(label)


# A field or metric must be on the right table, not just somewhere in the projection.
T = "stores.tickets"
R = "stores.refunds"
D = "logistics.depots"
M = "logistics.movements"
O = "purchasing.orders"
V = "purchasing.vendors"
H = "climate.soundings"
A = "register.districts"
CASES = [
    ("name", "Average gross for every country", {T: "gross country"}),
    ("name", "Sum returned by department for stores.refunds", {R: "returned department"}),
    ("name", "Rank countries by retained sales", {T: "retained_sales country"}),
    ("alias", "How did net sales change by department?", {T: "retained_sales department"}),
    (
        "name",
        "Compare monthly gross with total returned by country",
        {T: "booked_on gross returned country"},
    ),
    ("name", "Total units by SKU", {M: "sku units"}),
    ("alias", "Mean mass per item", {M: "weight_kg sku"}),
    ("alias", "Sum quantity per site", {M: "units", D: "hub"}),
    ("alias", "Total accepted receipts by warehouse", {M: "accepted_units", D: "hub"}),
    ("alias", "How many pieces per part in each region?", {M: "sku units", D: "region"}),
    ("name", "Find the three regions with the largest sum of units", {M: "units", D: "region"}),
    ("qualified", "Group logistics.movements units by site", {M: "units", D: "hub"}),
    ("name", "How many orders per supplier?", {O: "order_number", V: "supplier"}),
    ("alias", "Spend by supplier and currency", {O: "spend money_code", V: "supplier"}),
    ("alias", "Rank suppliers by spend in MXN", {O: "money_code spend", V: "supplier"}),
    ("alias", "Lead time for each market", {O: "delivery_time", V: "market"}),
    ("name", "Mean lead_days per supplier", {O: "lead_days", V: "supplier"}),
    ("alias", "Average delay for each supplier", {O: "lead_days", V: "supplier"}),
    (
        "qualified",
        "Sum cost in purchasing.orders by market and currency",
        {O: "cost money_code", V: "market"},
    ),
    ("name", "What is the maximum air_pressure for each station?", {H: "air_pressure station"}),
    ("alias", "Mean barometer reading per agency", {H: "air_pressure", A: "agency"}),
    ("alias", "Show daily storm index by county", {H: "storm_index logged_at", A: "county"}),
    ("alias", "Lowest ambient pressure by agencies", {H: "air_pressure", A: "agency"}),
    ("alias", "Mean pressure by reporting office", {H: "air_pressure", A: "agency"}),
    (
        "qualified",
        "Average air pressure from climate.soundings by counties",
        {H: "air_pressure", A: "county"},
    ),
    ("alias", "List the highest approved adjusted pressure by agency", {H: "storm_index", A: "agency"}),
    ("name", "Count observations by station for each county", {H: "station", A: "county"}),
    (
        "qualified",
        "Storm index from climate.soundings by reporting offices",
        {H: "storm_index", A: "agency"},
    ),
]


def late(c):
    c.execute("""CREATE SCHEMA climate; CREATE SCHEMA register;
        CREATE TABLE register.districts(code integer PRIMARY KEY, agency text, county text, withheld text);
        CREATE TABLE climate.soundings(sensor_id integer PRIMARY KEY, station text, logged_at date,
           air_pressure numeric, district_code integer REFERENCES register.districts(code));
        GRANT USAGE ON SCHEMA climate,register TO k_executor;
        GRANT SELECT(code,agency,county) ON register.districts TO k_executor;
        GRANT SELECT(sensor_id,station,logged_at,air_pressure,district_code) ON climate.soundings TO k_executor;
        INSERT INTO insight.domain(namespace,label,classification) VALUES
            ('register'::regnamespace,'Registry','synthetic'),('climate'::regnamespace,'Climate','synthetic');
        INSERT INTO insight.field VALUES
           ('climate.soundings'::regclass,2,'{"roles":["group","filter"]}'),
           ('climate.soundings'::regclass,3,'{"roles":["date","group"]}'),
           ('climate.soundings'::regclass,4,'{"aggregates":["avg","min","max"],"unit":"hPa",
             "aliases":["barometer reading","ambient pressure","pressure"]}'),
           ('register.districts'::regclass,2,'{"roles":["group"],"aliases":["Reporting Office"]}'),
           ('register.districts'::regclass,3,'{"roles":["group"]}');
        INSERT INTO insight.metric VALUES
           ('climate.soundings'::regclass,'storm_index',7,true,'{
             "description":"Mean instrument reading.","aliases":["adjusted pressure"],"grain":"sounding",
             "requires":["logged_at","air_pressure"],"operation":"avg","field":"air_pressure",
             "unit":"hPa","date":"logged_at","dimensions":["station","register.districts.county","register.districts.agency"],
             "timezone":"UTC","calendar":"gregorian"}');
        INSERT INTO insight.metric SELECT relation,'alt_'||n,1,true,
          (definition-'aliases')||jsonb_build_object('description','Control definition '||n)
          FROM insight.metric CROSS JOIN generate_series(1,7) n WHERE relation='climate.soundings'::regclass;
    """)
    sync(c)


def report(c):
    timings, context_ms, wire = [], [], []
    labels = total = present = selected = correct = hits = aliases = matched = 0
    failures = []
    limit = Bounds()
    for pos, (kind, question, required) in enumerate(CASES, 1):
        begin = perf_counter_ns()
        ids = [k for k, _ in rank(c, question, count=5)]
        first = {d["schema"] + "." + d["name"] for d in relations(c, ids)}
        timings.append((perf_counter_ns() - begin) / 1e6)
        begin = perf_counter_ns()
        ctx, _ = project(c, snapshot(c), question=question, today="2036-02-23")
        context_ms.append((perf_counter_ns() - begin) / 1e6)
        wire.append(len(ctx.payload()))
        tables = {t.id: t.name for t in ctx.tables}
        seen = {name for name in tables.values()}
        fields = {(tables[obj.table], obj.name) for obj in [*ctx.columns, *ctx.metrics]}
        needed = {(table, key) for table, names in required.items() for key in names.split()}
        data = ctx.model_dump(
            include={"capabilities", "tables", "columns", "links", "values", "metrics"}
        )
        require(
            len(encode(data)) <= limit.schema_bytes
            and len(ctx.tables) <= limit.tables
            and len(ctx.columns) <= limit.columns
            and len(ctx.metrics) <= limit.metrics,
            "limits",
        )
        require(all(field != "withheld" for _, field in fields), "hidden field")
        total += len(required)
        hits += len(first & set(required))
        present += len(seen & set(required))
        selected += len(seen)
        labels += len(needed)
        correct += len(fields & needed)
        match = needed <= fields
        if kind == "alias":
            aliases += 1
            matched += int(match)
        if not match:
            failures.append(pos)
    print(
        "Cases",
        len(CASES),
        "lexical@5",
        hits,
        total,
        "bounded",
        present,
        total,
        "selected",
        selected,
        "fields",
        correct,
        labels,
        "aliases",
        matched,
        aliases,
        "misses",
        failures,
    )
    print(
        "median_ms",
        round(median(timings), 2),
        round(median(context_ms), 2),
        "max_ms",
        round(max(context_ms), 2),
        "request_bytes",
        median(wire),
        max(wire),
        "process_rss_KiB",
        resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    )
    return failures


def verify():
    require(
        profile() == "local_test"
        and os.environ["KESTREL_INTERACTIVE"].startswith("kestrel-live-check-"),
        "QA only",
    )
    with migrate.admin("warehouse", migrate.WAREHOUSE) as c:
        original = c.execute("SELECT revision FROM insight.epoch WHERE NOT dirty").fetchone()
        with c.transaction(force_rollback=True):
            c.execute("SET LOCAL ROLE k_warehouse_owner")
            c.execute("SET LOCAL search_path=pg_catalog")
            c.execute("SET LOCAL statement_timeout='4s'")
            c.execute("SET LOCAL lock_timeout='2s'")
            late(c)
            c.execute("""SELECT set_config('kestrel.tenant_id',tenant::text,true),
                 set_config('kestrel.principal_id',principal::text,true),
                 set_config('kestrel.scope_ref',scope,true) FROM insight.subject""")
            c.execute("SET LOCAL ROLE k_executor")
            failures = report(c)
            prior = snapshot(c)
            c.execute("SET LOCAL ROLE k_warehouse_owner")
            c.execute("REVOKE SELECT(agency) ON register.districts FROM k_executor")
            sync(c)
            c.execute("SET LOCAL ROLE k_executor")
            try:
                snapshot(c, prior)
            except PermissionError:
                pass
            else:
                raise AssertionError("stale projection after revocation")
            for q in ("Mean air pressure by reporting office", "Storm index per agency"):
                ctx, _ = project(c, snapshot(c), question=q, today="2036-02-23")
                require(all(col.name != "agency" for col in ctx.columns), "revoked name")
                require(
                    b"reporting office" not in encode([col.description for col in ctx.columns]).lower(),
                    "revoked alias",
                )
        require(
            original
            and original == c.execute("SELECT revision FROM insight.epoch WHERE NOT dirty").fetchone(),
            "rollback",
        )
    require(not failures, "missing references")
    print("PASS cross-domain bounded projection, hidden columns, withdrawal and rollback")


if __name__ == "__main__":
    verify()
