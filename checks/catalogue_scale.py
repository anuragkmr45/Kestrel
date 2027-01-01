"""K20 large synthetic metadata checks. Run through checks.catalogue only."""

from datetime import UTC, datetime, timedelta
from statistics import median
from time import perf_counter

from checks.catalogue import refresh
from checks.identities import INDIA, TENANT
from checks.install import CONTROL, connect
from checks.scale_domains import stub_tokens, verify
from src.kestrel.catalogue import Catalogue
from src.kestrel.evidence import retrieve
from src.kestrel.store import bind, service_pool, transaction


def measure():
    with connect(CONTROL) as c, service_pool("k_worker") as pool:
        start = perf_counter()
        release = refresh(c, count=10000)
        c.execute("ANALYZE kestrel.catalogue_items; ANALYZE kestrel.catalogue_links")
        counts = c.execute(
            """SELECT kind,count(*) FROM kestrel.catalogue_items
            WHERE catalogue_id=%s GROUP BY kind""",
            (release,),
        ).fetchall()
        verify(dict(counts) == {"dataset": 10000, "column": 500000}, "inventory")
        verify(
            c.execute(
                "SELECT count(*) FROM kestrel.catalogue_links WHERE catalogue_id=%s", (release,)
            ).fetchone()
            == (9999,),
            "edges",
        )
        print("K20 build and verify seconds", round(perf_counter() - start, 3), flush=True)
        with transaction(pool) as conn:
            actor = bind(conn, TENANT, INDIA, datetime.now(UTC) + timedelta(minutes=5))
        index = Catalogue(pool)
        for term in ("table_1", "table_5000.col_2", "table_10000.col_50"):
            begin = perf_counter()
            (found,) = index.search(actor, term, domain="r07")
            verify(found.key == term and found.ref.release == release, "lookup")
            print("K20 exact ms", round((perf_counter() - begin) * 1000, 3))
        verify(not index.search(actor, "table_10001", domain="r07"), "out_of_range")

        for lexical in (False, True):
            timings = []
            seeds = complete = max_units = 0
            sample = (4, 9, 37, 107, 952, 1212, 2921, 4212, 8021, 10000)
            for leaf in sample:
                ids = (leaf, leaf // 2, leaf // 4)
                expected = tuple(f"table_{n}" for n in ids)
                terms = tuple(f"synthetic relation {n}" if lexical else f"table_{n}" for n in ids[::2])
                for term, key in zip(terms, expected[::2], strict=True):
                    hits = index.search(actor, term, domain="r07", lexical=lexical)
                    seeds += int(len(hits) == 1 and hits[0].key == key)
                start = perf_counter()
                bundle = retrieve(
                    index, actor, terms, domain="r07", lexical=lexical, count_tokens=stub_tokens
                )
                timings.append((perf_counter() - start) * 1000)
                complete += int(
                    bundle.release == release and bundle.repairs == 0 and bundle.path[0:6:2] == expected
                )
                max_units = max(max_units, bundle.tokens)
            print(
                "K22 lexical",
                lexical,
                "seeds",
                seeds,
                "of",
                2 * len(sample),
                "paths",
                complete,
                "of",
                len(sample),
                "max units",
                max_units,
                "median ms",
                round(median(timings), 3),
                flush=True,
            )
            verify(seeds == 2 * len(sample) and complete == len(sample), "complete_path")


if __name__ == "__main__":
    measure()
