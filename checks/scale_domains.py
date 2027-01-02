"""Independent R07 probes. Run python -B -m checks.scale_domains on the Mac."""

import json
import re
import resource
import sys
from pathlib import Path
from time import perf_counter

from checks.install import connect
from checks.isolated_pg import disposable
from warehouse.adapter import PAGE_BYTES, json_size, result_page

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = json.loads((ROOT / "contracts/workflow.json").read_text())
PROFILE = WORKFLOW["profiles"]["development"]
RSS_LIMIT = 192 * 1024 * 1024
FETCH = 256


def verify(ok, message):
    if not ok:
        raise ValueError(message)


def spill(c, statement, args=()):
    plan = c.execute("EXPLAIN (ANALYZE,BUFFERS,FORMAT JSON) " + statement, args).fetchone()[0][0]["Plan"]
    return plan["Temp Written Blocks"]


def facts(c, count):
    c.execute("CREATE TABLE facts (id int PRIMARY KEY, amount integer NOT NULL)")
    c.execute("INSERT INTO facts SELECT i,mod(i,10) FROM generate_series(1,%s::int) AS i", (count,))
    c.execute("ANALYZE facts")
    statement = "SELECT id,amount FROM facts ORDER BY id"
    observed = total = maximum = 0
    with c.cursor(name="r07_scan") as rows:
        rows.execute(statement)
        while batch := rows.fetchmany(FETCH):
            maximum = max(maximum, len(batch))
            for key, value in batch:
                observed += 1
                verify(key == observed, "missing_or_repeated_row")
                total += value
    verify(maximum <= FETCH and observed == count and total == count // 10 * 45, "stream_mismatch")
    # The wide-cell boundary is exercised separately from the streaming cursor.
    meta = {"columns": [{"name": "value", "type": "text"}]}
    cell = "₹" * 8000
    page = result_page(meta, ((i, [cell]) for i in range(100)), 100, str)
    size = json_size(page)
    verify(size <= PAGE_BYTES == WORKFLOW["limits"]["page_bytes"], "page_bytes")
    verify(int(page["next_cursor"]) == len(page["rows"]) - 1, "cursor")
    for cols, text, reason in [(100, cell, "row_too_wide"), (1, cell + "x", "invalid result cell")]:
        try:
            result_page({"columns": meta["columns"] * cols}, [(1, [text] * cols)], 100, str)
        except ValueError as exc:
            verify(str(exc) == reason, "wrong_rejection")
        else:
            raise ValueError("unbounded_cell")
    return {
        "rows": observed,
        "sum": total,
        "max_batch": maximum,
        "wide_bytes": size,
        "wide_rows": len(page["rows"]),
        "temp_blocks": spill(c, statement),
        "sort_control_blocks": spill(c, "SELECT id,amount FROM facts ORDER BY amount,id DESC"),
    }


def stub_tokens(payload):
    # Deterministic byte tokenizer for a synthetic schema fragment only.
    tokens = json_size(payload)
    verify(tokens <= PROFILE["allocations"]["schema"], "schema_cap")
    verify(sum(PROFILE["allocations"].values()) <= PROFILE["input_cap"], "input_budget")
    return tokens


def metadata_fixture(c, count):
    c.execute("CREATE TABLE relations (id integer PRIMARY KEY, parent integer)")
    c.execute("CREATE TABLE fields (rel integer, n integer, label text, PRIMARY KEY(rel,n))")
    c.execute("INSERT INTO relations SELECT i,nullif(i/2,0) FROM generate_series(1,%s::int) i", (count,))
    c.execute("""INSERT INTO fields SELECT id,n,'col_'||n FROM relations
              CROSS JOIN generate_series(1,50) n""")
    c.execute("ANALYZE fields")
    c.execute("ANALYZE relations")
    size = c.execute("SELECT count(*) FROM fields").fetchone()[0]
    verify(size == count * 50, "wrong_inventory")
    return size


def catalogue(c, count):
    size = metadata_fixture(c, count)
    query = """SELECT r.id,r.parent,p.parent,f.rel,f.n,f.label FROM relations r
        JOIN relations p ON p.id=r.parent JOIN fields f ON f.rel IN (r.id,p.id,p.parent)
        WHERE r.id=%s AND f.n IN (1,2) ORDER BY f.rel DESC,f.n LIMIT 7"""
    # Return column ownership explicitly. A seventh row is an overflow signal.
    result = c.execute(query, (count,)).fetchall()
    chain = (count, count // 2, count // 4)
    expected = [(*chain, table, n, f"col_{n}") for table in chain for n in (1, 2)]
    verify(result == expected, "known_join")
    verify(not c.execute(query, (count + 1,)).fetchone(), "unknown_table")
    return {
        "tables": count,
        "columns": size,
        "edges": count - 1,
        "retrieved": len(result),
        "schema_stub_tokens": stub_tokens(result),
        "temp_blocks": spill(c, query, (count,)),
    }


BUSINESS_SQL = """SELECT s.region,o.currency,
       sum(per_order.amount_minor)::bigint AS amount_minor,
       count(*)::bigint AS order_count
    FROM service_orders o
    JOIN service_suppliers s ON s.supplier_id=o.supplier_id
    CROSS JOIN LATERAL (
        SELECT sum(l.quantity*l.unit_cost_minor) AS amount_minor
        FROM service_lines l WHERE l.order_id=o.order_id
        HAVING count(*) > 0
    ) AS per_order
    WHERE o.placed_on >= %s AND o.placed_on < %s AND o.state=%s
    GROUP BY s.region,o.currency ORDER BY s.region,o.currency"""


def business_fixture(c, count):
    """Synthetic procurement workload with two lines per order and three currencies."""
    c.execute("""CREATE TABLE service_suppliers(
        supplier_id integer PRIMARY KEY, region text NOT NULL)""")
    c.execute("""CREATE TABLE service_orders(
        order_id integer PRIMARY KEY, supplier_id integer NOT NULL REFERENCES service_suppliers,
        placed_on date NOT NULL, state text NOT NULL, currency text NOT NULL)""")
    c.execute("""CREATE TABLE service_lines(
        order_id integer NOT NULL REFERENCES service_orders, line_no smallint NOT NULL,
        quantity integer NOT NULL, unit_cost_minor integer NOT NULL,
        PRIMARY KEY(order_id,line_no))""")
    c.execute("CREATE INDEX service_orders_period_state ON service_orders(placed_on,state)")
    c.execute("CREATE INDEX service_lines_order ON service_lines(order_id)")
    c.execute("INSERT INTO service_suppliers SELECT i,'zone-'||((i-1)%4) FROM generate_series(1,100) i")
    c.execute("""INSERT INTO service_orders
        SELECT i,(mod(i-1,100))+1,
          CASE WHEN mod(i,4)=0 THEN DATE '2024-12-31'
               ELSE DATE '2025-01-01'+(mod(i*37,365)) END,
          CASE WHEN mod(i,7)=0 THEN 'void' ELSE 'posted' END,
          (ARRAY['USD','EUR','JPY'])[(mod(i-1,3))+1]
        FROM generate_series(1,%s::int) i""", (count,))
    c.execute("""INSERT INTO service_lines
        SELECT i,1,(mod(i,5))+1,1000+(mod(i,13))*25 FROM generate_series(1,%s::int) i
        UNION ALL
        SELECT i,2,(mod(i,3))+1,2000+(mod(i,11))*10 FROM generate_series(1,%s::int) i""", (count,count))
    for table in ("service_suppliers", "service_orders", "service_lines"):
        c.execute(f"ANALYZE {table}")


def expected_business(count):
    """Independent row-wise reference calculation; no query results or SQL reuse."""
    expected = {}
    currencies = ("USD", "EUR", "JPY")
    for order_id in range(1, count + 1):
        if order_id % 4 == 0 or order_id % 7 == 0:
            continue
        supplier_id = (order_id - 1) % 100 + 1
        region = f"zone-{(supplier_id - 1) % 4}"
        currency = currencies[(order_id - 1) % len(currencies)]
        amount = ((order_id % 5) + 1) * (1000 + (order_id % 13) * 25)
        amount += ((order_id % 3) + 1) * (2000 + (order_id % 11) * 10)
        key = (region, currency)
        sums, orders = expected.get(key, (0, 0))
        expected[key] = (sums + amount, orders + 1)
    return [(region, currency, amount, orders)
            for (region, currency), (amount, orders) in sorted(expected.items())]


def check_business_plan(plan, count):
    """Assert bounded grouped execution and the expected three authorized relations."""
    nodes = []

    def visit(node):
        verify(isinstance(node, dict), "invalid_business_plan")
        nodes.append(node)
        for child in node.get("Plans", []):
            visit(child)

    visit(plan)
    relations = {node["Relation Name"] for node in nodes if "Relation Name" in node}
    verify(relations == {"service_orders", "service_lines", "service_suppliers"}, "business_relations")
    verify(any(node.get("Node Type") in {"Aggregate", "HashAggregate", "GroupAggregate"}
               for node in nodes), "business_aggregate")
    verify(all(node.get("Temp Written Blocks", 0) == 0 for node in nodes), "business_spill")
    conditions = " ".join(str(node.get(key, "")) for node in nodes
                          for key in ("Hash Cond", "Merge Cond", "Index Cond", "Join Filter"))
    filters = " ".join(str(node.get(key, "")) for node in nodes
                       for key in ("Filter", "Index Cond", "Recheck Cond"))
    pairs = (
        (r"(?:l|service_lines)\.order_id", r"(?:o|service_orders)\.order_id"),
        (r"(?:o|service_orders)\.supplier_id", r"(?:s|service_suppliers)\.supplier_id"),
    )
    for left, right in pairs:
        same = rf"(?:{left}\s*=\s*{right}|{right}\s*=\s*{left})"
        verify(re.search(same, conditions) is not None, "business_join_keys")
    verify("placed_on" in filters and "state" in filters, "business_filter_plan")
    verify(0 < plan.get("Plan Rows", 0) <= 12, "business_group_bound")
    verify(count > 0, "business_size")


def amounts_by_currency(rows):
    totals = {}
    for _, currency, amount_minor, _ in rows:
        totals[currency] = totals.get(currency, 0) + amount_minor
    return totals


def business(c, count):
    business_fixture(c, count)
    query = BUSINESS_SQL
    args = ("2025-01-01", "2026-01-01", "posted")
    actual = c.execute(query, args).fetchall()
    expected = expected_business(count)
    verify(actual == expected, "business_reference_mismatch")
    explained = c.execute("EXPLAIN (ANALYZE,BUFFERS,VERBOSE,FORMAT JSON) " + query, args).fetchone()[0][0]
    check_business_plan(explained["Plan"], count)
    return {
        "orders": count,
        "lines": count * 2,
        "groups": len(actual),
        "amount_minor_by_currency": amounts_by_currency(actual),
        "plan_relations": 3,
        "temp_blocks": spill(c, query, args),
    }


def run(kind, size):
    verify(
        (kind == "facts" and size in (10000, 1000000))
        or (kind == "catalogue" and size in (100, 10000))
        or (kind == "business" and size in (10000, 1000000)),
        "fixture_size",
    )
    start = perf_counter()
    with connect("postgres") as c, c.transaction(force_rollback=True):
        c.execute("SET LOCAL statement_timeout='60s'; SET LOCAL max_parallel_workers_per_gather=0")
        result = {"kind": kind, **{"facts": facts, "catalogue": catalogue,
                                   "business": business}[kind](c, size)}
    verify(result["temp_blocks"] == 0, "unexpected_spill")
    if kind == "facts" and size == 1000000:
        verify(result["sort_control_blocks"] > 0, "spill_control")
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)
    verify(peak <= RSS_LIMIT, "process_rss")
    print(
        json.dumps(result | {"peak_client_bytes": peak, "seconds": round(perf_counter() - start, 3)}),
        flush=True,
    )


if __name__ == "__main__":
    if len(sys.argv) == 1:
        with disposable(ROOT / ".private/pg17/bin") as (_, invoke):
            for kind, sizes in (
                ("facts", (10000, 1000000)),
                ("catalogue", (100, 10000)),
                ("business", (10000, 1000000)),
            ):
                for size in sizes:
                    invoke(sys.executable, "-B", "-m", "checks.scale_domains", kind, str(size))
    else:
        run(sys.argv[1], int(sys.argv[2]))
