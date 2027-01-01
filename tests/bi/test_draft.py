"""K28 uses authenticated chart data on the native disposable BI server."""

import asyncio
import json
import os
import subprocess
from decimal import Decimal

import httpx

from checks.bi_lab import BI, INDIA, META, ROOT, VIEWER, check, login, provision, review, server
from checks.install import connect
from src.kestrel.adapters.bi_draft import comparison
from src.kestrel.adapters.bi_query import query
from tests.db.test_operations import T3, T4, sales_turn
from tests.db.test_pilot import PilotCase


class PrivateDraft(PilotCase):
    async def test_scoped_comparison(self):
        rank = await sales_turn(self, T3, 0)
        fixed = await sales_turn(self, T4, 1)
        args = (rank["turn_id"], fixed["turn_id"])
        saved = await comparison(self.api, *args)
        viewer = await self.client("synthetic-viewer")
        await self.rejected(viewer.getTurn(turn_id=args[1]), 404)
        self.source.close()
        provision()
        self.source = self.enterContext(connect("kestrel_warehouse"))
        with self.source.transaction():
            self.source.execute((BI / "draft.sql").read_text())
            for i, row in enumerate(saved.rows, 1):
                self.source.execute(
                    "INSERT INTO bi_fixture.members VALUES(%s,%s,%s,%s,%s)", (i, *row, saved.expires)
                )
        self.source.close()
        with (
            server(ROOT / ".private/k27/.venv/bin/python", draft=True) as (fixture, passwords, ctx),
            connect(META) as meta,
        ):
            local = {INDIA: self.token, VIEWER: self.issuer.issue("synthetic-viewer")}

            def resolve(who):
                return self.auth.resolve(local[who], "getDashboard")

            revisions = {who: resolve(who).policy_revision for who in local}
            tokens = {who: login(fixture, ctx, who, passwords.pop(who)) for who in local}

            def operator(who):
                return review(meta, who, fixture, revisions[who], os.environ["PGHOST"], 54717)

            def authorize():
                check(
                    fixture,
                    resolve,
                    revisions,
                    tokens,
                    operator_review=operator,
                    transport=httpx.HTTPTransport(verify=ctx, trust_env=False),
                )

            authorize()
            before = meta.execute(
                "SELECT (SELECT count(*) FROM slices),(SELECT count(*) FROM dashboards)"
            ).fetchone()
            self.assertEqual(before, (1, 0))
            tiles = {}
            denials = []
            for who in (INDIA, VIEWER, INDIA):
                with httpx.Client(
                    base_url=fixture.origin,
                    verify=ctx,
                    trust_env=False,
                    headers={
                        "Authorization": "Bearer " + tokens[who],
                        "Content-Type": "application/json",
                    },
                ) as client:
                    for kind in ("bar", "table"):
                        payload = query(fixture.dataset, kind)
                        response = client.post("/api/v1/chart/data", content=payload)
                        if who == VIEWER:
                            self.assertIn(response.status_code, (403, 404))
                            denials.append(response.status_code)
                            continue
                        self.assertEqual(response.status_code, 200)
                        records = json.loads(response.content, parse_float=Decimal)["result"][0]["data"]
                        saved.match(records)
                        observed = [
                            [r["product_id"], format(r["inr_2025"], ".2f"), format(r["inr_2024"], ".2f")]
                            for r in records
                        ]
                        self.assertEqual(tiles.setdefault(kind, observed), observed)
                        self.assertEqual(
                            client.post(
                                "/api/v1/chart/data",
                                content=payload.replace(b'"row_limit":6', b'"row_limit":7'),
                            ).status_code,
                            405,
                        )
                    for route in ("chart/", "dashboard/", "chart/data"):
                        self.assertEqual(client.post("/api/v1/" + route, content=b"{}").status_code, 405)
            authorize()
            self.assertEqual(saved, await comparison(self.api, *args))
            self.assertEqual(
                before,
                meta.execute(
                    "SELECT (SELECT count(*) FROM slices),(SELECT count(*) FROM dashboards)"
                ).fetchone(),
            )
            await asyncio.to_thread(
                subprocess.run,
                ["node", "apps/web/scripts/draft.mjs", "--capture"],
                input=json.dumps(tiles).encode(),
                check=True,
                timeout=45,
                env={"PATH": os.environ["PATH"], "HOME": os.environ["HOME"]},
            )
            print("PASS K28 browser, both data paths and authenticated viewer", *denials)
            with connect("kestrel_warehouse") as admin:
                admin.execute(
                    "UPDATE sales_source.grants SET revoked_at=clock_timestamp() WHERE principal_id=%s",
                    (INDIA,),
                )
            with httpx.Client(
                base_url=fixture.origin,
                verify=ctx,
                trust_env=False,
                headers={"Authorization": "Bearer " + tokens[INDIA], "Content-Type": "application/json"},
            ) as owner:
                for kind in ("bar", "table"):
                    response = owner.post("/api/v1/chart/data", content=query(fixture.dataset, kind))
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.json()["result"][0]["data"], [])
            print("PASS K28 withdrawal returns no rows")
