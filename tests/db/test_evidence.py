from checks.catalogue import publisher, refresh
from checks.scale_domains import stub_tokens
from src.kestrel.catalogue import Catalogue
from src.kestrel.evidence import retrieve
from src.kestrel.store import service_pool
from tests.db.support import DatabaseCase


class Evidence(DatabaseCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.release = refresh(self.admin)
        self.index = Catalogue(self.enterContext(service_pool("k_worker")))

    def get(self, terms=("net_revenue", "product_id"), **kwargs):
        return retrieve(self.index, self.actor, terms, count_tokens=stub_tokens, **kwargs)

    async def test_complete(self):
        expected = (
            "net_revenue",
            5,
            "certified.daily_sales",
            1,
            "product_id",
            1,
            "requires",
            "contains",
        )
        for terms, lexical, repairs in [
            (("net_revenue", "product_id"), False, 0),
            (("sales amount", "product_id"), False, 0),
            (("eligible deductions", "product identifier"), True, 0),
            (("eligible deductions", "product identifier"), False, 1),
        ]:
            bundle = self.get(terms, lexical=lexical)
            self.assertEqual(bundle.release, self.release)
            self.assertEqual(bundle.path[:8], expected)
            self.assertEqual(bundle.repairs, repairs)
            self.assertLessEqual(bundle.tokens, 2048)

    async def test_bridge_withdrawn(self):
        self.addCleanup(refresh, self.admin)
        self.assertFalse(self.get().clarify)
        with publisher(self.admin):
            self.admin.execute(
                """UPDATE catalogue_items SET revoked_at=now()
                WHERE catalogue_id=%s AND item_key='certified.daily_sales'""",
                (self.release,),
            )
        missing = self.get()
        self.assertTrue(missing.clarify)
        self.assertEqual((missing.path, missing.repairs, missing.tokens), ((), 1, 0))

    async def test_no_partial_or_cross_scope(self):
        self.assertTrue(self.get(budget=1).clarify)
        self.assertTrue(self.get(("regional_sales", "product_id")).clarify)
        self.assertTrue(self.get(("net_revenue", "missing")).clarify)
        with self.assertRaisesRegex(ValueError, "invalid_request"):
            self.get(budget=2049)
