from dataclasses import replace
from unittest.mock import patch

from checks.catalogue import publisher, refresh
from src.kestrel.catalogue import Catalogue
from src.kestrel.http.routes import Problem
from src.kestrel.store import scoped, service_pool
from tests.db.support import DatabaseCase


class Search(DatabaseCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.release = refresh(self.admin)
        self.workers = self.enterContext(service_pool("k_worker"))
        self.index = Catalogue(self.workers)

    def subject_actor(self, subject):
        return self.auth.resolve(self.issuer.issue(subject), "listThreads")

    async def test_exact_scope_before_rank(self):
        index = self.index
        (exact,) = index.search(self.actor, "NET_REVENUE")
        self.assertEqual((exact.ref.release, exact.ref.revision), (self.release, 5))
        self.assertEqual(index.search(self.actor, "net revenue", lexical=True), (exact,))
        self.assertEqual(index.search(self.actor, "regional_sales"), ())
        regional = self.subject_actor("synthetic-regional")
        other = self.subject_actor("synthetic-other")
        self.assertEqual(index.search(regional, "sales amount")[0].key, "regional_sales")
        self.assertFalse(index.search(other, "product_id"))
        self.assertIsNone(index.resolve(regional, exact.ref))
        self.assertIsNone(index.resolve(self.actor, replace(exact.ref, revision=4)))
        with self.assertRaises(Problem):
            index.search(self.subject_actor("synthetic-viewer"), "product_id")
        with scoped(self.workers, self.actor, "createTurn") as c:
            self.assertEqual(
                c.execute(
                    "SELECT count(*) FROM catalogue_links WHERE catalogue_id=%s", (self.release,)
                ).fetchone()[0],
                3,
            )

    async def test_revoke_alias_and_target(self):
        # This test owns its withdrawn release. Later CPU workflows also
        # require a current catalogue in the shared disposable cluster.
        self.addCleanup(refresh, self.admin)
        (alias,) = self.index.search(self.actor, "sales amount")
        self.assertEqual(self.index.resolve(self.actor, alias.ref), alias)
        with publisher(self.admin):
            self.admin.execute(
                "UPDATE catalogue_aliases SET revoked_at=now() WHERE catalogue_id=%s AND item_id=%s",
                (self.release, alias.ref.item),
            )
        self.assertFalse(self.index.search(self.actor, "sales amount"))
        self.assertIsNone(self.index.resolve(self.actor, alias.ref))
        (canonical,) = self.index.search(self.actor, "net_revenue")
        with publisher(self.admin):
            self.admin.execute(
                "UPDATE catalogue_items SET revoked_at=now() WHERE catalogue_id=%s AND item_id=%s",
                (self.release, canonical.ref.item),
            )
        self.assertIsNone(self.index.resolve(self.actor, canonical.ref))
        self.assertFalse(self.index.search(self.actor, "net revenue", lexical=True))

    async def test_atomic_replacement(self):
        (hit,) = self.index.search(self.actor, "product_id")
        with (
            patch("checks.catalogue.index_sales", side_effect=RuntimeError("interrupted")),
            self.assertRaises(RuntimeError),
        ):
            refresh(self.admin)
        self.assertEqual(self.index.resolve(self.actor, hit.ref), hit)
        new = refresh(self.admin)
        self.assertNotEqual(new, hit.ref.release)
        self.assertIsNone(self.index.resolve(self.actor, hit.ref))
        self.assertEqual(self.index.search(self.actor, "product_id")[0].ref.release, new)
