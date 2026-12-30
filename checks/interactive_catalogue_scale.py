"""Rollback-only dynamic search checks on the R07 binary tree, never a personal database.

Run inside the isolated check project's migration role, using this file on standard input.
No business rows, embeddings, model or network. Every generated item is local to one transaction.
"""

import resource
from statistics import median
from time import perf_counter

from apps import migrate
from apps.interactive.catalogue import entries, rank, snapshot
from apps.interactive.context import project
from apps.interactive.install import profile
from src.kestrel.http.contract import encode


def check(value, label):
    if not value:
        raise ValueError(label)


def generate(db, count):
    check(count in (100, 10000), "approved size")
    db.execute("""SET LOCAL ROLE k_warehouse_owner;
               SET LOCAL search_path=pg_catalog;
               SET LOCAL work_mem='4MB'; SET LOCAL max_parallel_workers_per_gather=0""")
    check(
        db.execute("SELECT count(*) FROM insight.document WHERE relation>=1900000000::oid").fetchone()
        == (0,),
        "reserved range",
    )
    db.execute(
        """INSERT INTO insight.document (relation,category,item,domain,label,words,detail)
         SELECT (1900000000+i)::oid,'table','','r07','table_'||i,'Synthetic relation '||i,
              jsonb_build_object('schema','lab','kind','table','description','Synthetic relation '||i,
                            'classification','synthetic','indexes','[]'::jsonb)
         FROM generate_series(1,%s::int) i""",
        (count,),
    )
    for first in range(1, count + 1, 500):
        db.execute(
            """INSERT INTO insight.document (relation,category,item,domain,label,words,detail)
            SELECT (1900000000+i)::oid,'column',n::text,'r07','col_'||n,
                'Field '||n||' for relation '||i,
                '{"type":"integer","sql_type":"integer","nullable":false,"description":"","rules":{}}'
            FROM generate_series(%s::int,%s::int) i CROSS JOIN generate_series(1,50) n""",
            (first, min(first + 499, count)),
        )
    db.execute(
        """INSERT INTO insight.edge
              SELECT (1900000000+i)::oid,1,(1900000000+i/2)::oid,2,'many_one','logical'
              FROM generate_series(2,%s::int) i""",
        (count,),
    )
    db.execute("ANALYZE insight.document; ANALYZE insight.edge; ANALYZE insight.posting")
    db.execute("""SELECT set_config('kestrel.tenant_id',tenant::text,true),
                       set_config('kestrel.principal_id',principal::text,true),
                       set_config('kestrel.scope_ref',scope,true) FROM insight.subject""")
    db.execute("RESET ROLE;SET LOCAL ROLE k_executor; SET LOCAL statement_timeout='2s'")
    check(
        db.execute("SELECT count(*) FROM insight.document WHERE domain='r07'").fetchone()
        == (51 * count,),
        "inventory",
    )
    check(
        db.execute("SELECT count(*) FROM insight.edge WHERE lhs>=1900000000::oid").fetchone()
        == (count - 1,),
        "links",
    )


def evaluate(db, count):
    a = snapshot(db)
    sample = (4, 9, 37, 107, 952, 1212, 2921, 4212, 8021, 10000) if count == 10000 else (4, 9, 37, 100)
    correct = [0] * 5
    milliseconds = []
    largest = 0
    for key in sample:
        label = f"table_{key}"
        start = perf_counter()
        exact = rank(db, label, domain="r07")
        lexical = rank(db, f"synthetic relation {key}", domain="r07")
        correct[0] += int(bool(exact and exact[0][0] == 1900000000 + key))
        correct[1] += int(bool(lexical and lexical[0][0] == 1900000000 + key))
        correct[2] += int(
            any(
                name == "col_50"
                for _, name, _ in entries(db, 1900000000 + key, "column", cap=3, labels=["col_50"])
            )
        )
        ctx, _ = project(
            db, a, question=f"Link {label} to table_{key // 4} and count col_50.", today="2031-05-06"
        )
        selected = {v.name for v in ctx.tables}
        sizes = len(
            encode(
                ctx.model_dump(
                    include={"tables", "metrics", "columns", "links", "values", "capabilities"}
                )
            )
        )
        largest = max(largest, sizes)
        correct[3] += int(
            {f"lab.table_{n}" for n in (key, key // 2, key // 4)} <= selected and len(ctx.links) >= 2
        )
        correct[4] += int(any(c.table == "t1" and c.name == "col_50" for c in ctx.columns))
        check(len(ctx.tables) <= 4 and len(ctx.columns) <= 18 and sizes <= 4400, "bounded")
        milliseconds.append((perf_counter() - start) * 1000)
    # With no application identity, no metadata may be returned even for a known identifier.
    db.execute("SELECT set_config('kestrel.principal_id','',true)")
    check(not rank(db, "table_1", domain="r07"), "withdrawal")
    print(
        "samples",
        len(sample),
        "exact lexical column paths projected",
        correct,
        "largest",
        largest,
        "ms median max",
        round(median(milliseconds), 2),
        round(max(milliseconds), 2),
        "peak KiB",
        resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        flush=True,
    )
    return correct == [len(sample)] * 5


def measure(count=10000):
    check(profile() == "local_test", "isolated QA only")
    with migrate.admin("warehouse", migrate.WAREHOUSE) as db:
        check(db.execute("SELECT NOT dirty FROM insight.epoch").fetchone() == (True,), "dirty release")
        initial = db.execute("SELECT count(*) FROM insight.document").fetchone()
        with db.transaction(force_rollback=True):
            start = perf_counter()
            generate(db, count)
            print(
                "tree",
                count,
                count * 50,
                count - 1,
                "build seconds",
                round(perf_counter() - start, 2),
                flush=True,
            )
            ok = evaluate(db, count)
        check(db.execute("SELECT count(*) FROM insight.document").fetchone() == initial, "rollback")
        print("rollback verified", flush=True)
        check(ok, "search quality")


if __name__ == "__main__":
    measure()
