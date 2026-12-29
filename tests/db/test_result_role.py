"""K06 and K11. The deployed API never receives a warehouse materializer identity."""

import psycopg

from src.kestrel.control.service import Control
from src.kestrel.http.routes import create_api
from src.kestrel.store import service_pool
from tests.db.test_pilot import PilotCase
from warehouse.sales import Warehouse


class RestrictedResult(PilotCase):
    async def test_scoped_page_and_materializer_isolation(self):
        # Free the inspection connection. Only the worker and result reader may occupy the two slots.
        self.source.close()
        results = self.enterContext(service_pool("k_results"))
        pages = Warehouse(results)
        self.app = create_api(self.auth, Control(self.pool, warehouse=pages).handlers())
        self.api = await self.client()
        result = await self.ask()
        self.assertEqual((await self.api.getResult(result_id=result["result_id"]))["rows"], [["400.00"]])
        actor = self.auth.resolve(self.token, "getResult")
        with self.assertRaisesRegex(PermissionError, "materialization_denied"):
            with pages.session(actor, write=True):
                self.fail("Unexpected writer session")
        with results.connection() as c:
            self.assertEqual(c.execute("SHOW transaction_read_only").fetchone(), ("on",))
            self.assertEqual(c.execute("SELECT count(*) FROM kestrel_jobs.receipts").fetchone(), (0,))
            for text in (
                "UPDATE kestrel_jobs.receipts SET status='stopped' WHERE false",
                "SELECT * FROM certified.daily_sales LIMIT 0",
                "SELECT * FROM sales_source.daily LIMIT 0",
            ):
                with self.assertRaises(psycopg.errors.InsufficientPrivilege), c.transaction():
                    c.execute("SET TRANSACTION READ WRITE")
                    c.execute(text)
        viewer = await self.client("synthetic-viewer")
        await self.rejected(viewer.getResult(result_id=result["result_id"]), 404)
