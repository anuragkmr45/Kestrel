"""K20 large synthetic metadata checks. Run through checks.catalogue only."""

from datetime import UTC, datetime, timedelta
from time import perf_counter

from checks.catalogue import refresh
from checks.identities import INDIA, TENANT
from checks.install import CONTROL, connect
from checks.scale_domains import verify
from src.kestrel.catalogue import Catalogue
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


if __name__ == "__main__":
    measure()
