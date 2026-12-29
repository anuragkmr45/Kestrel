from unittest.mock import patch

from checks.catalogue import publisher, refresh
from checks.fallback import measure
from checks.scale_domains import stub_tokens
from src.kestrel.catalogue import Catalogue
from src.kestrel.evidence import retrieve
from src.kestrel.store import service_pool
from tests.db.support import DatabaseCase


class Fallback(DatabaseCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.release = refresh(self.admin)
        self.index = Catalogue(self.enterContext(service_pool("k_worker")))

    async def test_without_optional_ranker_or_encoder(self):
        observed = measure(self.index, self.actor, self.release)
        print("R11 validation", observed, flush=True)
        self.assertEqual(observed["failed"], [])
        self.assertEqual((observed["complete"], observed["required"]), (6, 6))
        self.assertEqual((observed["abstained"], observed["prohibited"]), (4, 4))

    async def test_withdraw_alias_in_repair(self):
        self.addCleanup(refresh, self.admin)
        original = self.index.search

        def revoke(actor, term, **kwargs):
            if kwargs["lexical"]:
                with publisher(self.admin):
                    self.admin.execute(
                        "UPDATE catalogue_aliases SET revoked_at=now() WHERE catalogue_id=%s AND alias='sales amount'",
                        (self.release,),
                    )
            return original(actor, term, **kwargs)

        with patch.object(self.index, "search", side_effect=revoke):
            got = retrieve(
                self.index, self.actor, ("sales amount", "invoice date"), count_tokens=stub_tokens
            )
        self.assertTrue(got.clarify)
        self.assertEqual(got.repairs, 1)

    async def test_retire_between_passes(self):
        original = self.index.search

        def retire(actor, term, **kwargs):
            if kwargs["lexical"]:
                refresh(self.admin)
            return original(actor, term, **kwargs)

        with patch.object(self.index, "search", side_effect=retire):
            got = retrieve(
                self.index, self.actor, ("sales amount", "invoice date"), count_tokens=stub_tokens
            )
        self.assertTrue(got.clarify)
        self.assertEqual(got.tokens, 0)
