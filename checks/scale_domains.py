"""Independent R07 probes. Run python -B -m checks.scale_domains on the Mac."""

import json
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


def run(kind, size):
    verify(
        (kind == "facts" and size in (10000, 1000000)) or (kind == "catalogue" and size in (100, 10000)),
        "fixture_size",
    )
    start = perf_counter()
    with connect("postgres") as c, c.transaction(force_rollback=True):
        c.execute("SET LOCAL statement_timeout='60s'; SET LOCAL max_parallel_workers_per_gather=0")
        result = {"kind": kind, **{"facts": facts, "catalogue": catalogue}[kind](c, size)}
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
            for kind, sizes in (("facts", (10000, 1000000)), ("catalogue", (100, 10000))):
                for size in sizes:
                    invoke(sys.executable, "-B", "-m", "checks.scale_domains", kind, str(size))
    else:
        run(sys.argv[1], int(sys.argv[2]))
