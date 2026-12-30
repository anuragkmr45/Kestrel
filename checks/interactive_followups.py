"""Independent PostgreSQL references for checkpoint changes and conditional measures.

Only the isolated QA database is used. All inputs here are synthetic development
controls, never a model response or live accuracy measurement.
"""

import os
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from apps import migrate
from apps.interactive import query
from apps.interactive.catalogue import snapshot
from apps.interactive.context import project
from apps.interactive.install import profile, sync
from apps.interactive.planning import present, validated_plan
from apps.interactive.wire import Proposal
from warehouse.compiler import Budget
from warehouse.sales import Measurements


def require(ok):
    if not ok:
        raise AssertionError("checkpoint reference")


class Analyst:
    def __init__(self, db):
        self.db = db
        self.governor = SimpleNamespace(budget=Budget(), stats=Measurements())
        self.saved = None
        self.checks = 0
        self.held = 0

    def turn(
        self,
        text,
        source,
        expected,
        *,
        measure="",
        agg="sum",
        group=(),
        conditions=(),
        joined=False,
        period=None,
        edit=None,
        follow=False,
        ranking=0,
        date_column="",
        focus=None,
        negative=False,
    ):
        previous = deepcopy(self.saved)
        policy = snapshot(self.db)
        ctx, fragment = project(
            self.db, policy, question=text, today="2031-04-05", saved=self.saved, focus=focus
        )
        refs = ctx.refs()
        names = {x.name: x.id for x in [*ctx.tables, *ctx.columns, *ctx.metrics]}
        base = names[source]

        def ref(label):
            if label == source:
                return base
            matches = [
                item.id
                for item in [*ctx.columns, *ctx.metrics]
                if item.table == base and item.name == label
            ]
            return matches[0] if matches else names[label]

        def bound(col, value):
            return next(v.id for v in ctx.values if v.label == value and v.column == ref(col))

        link = [edge.id for edge in ctx.links if refs[edge.left].table == base] if joined else []
        filters = [
            {"column": ref(col), "op": op, "value": bound(col, value)} for col, op, value in conditions
        ]
        data = {
            "intent": "query",
            "source": base,
            "measures": [{"ref": ref(measure), "aggregate": agg}] if measure else [],
            "dimensions": [ref(g) for g in group],
            "links": link,
            "date": ref(date_column) if date_column else "",
            "grain": "none",
            "start": period[0] if period else "",
            "end_exclusive": period[1] if period else "",
            "filters": filters,
            "edit": edit or ("add" if filters else "inherit"),
            "order": "auto",
            "comparison": "none",
            "chart": "auto",
            "calculation": "none",
            "rank": "top" if ranking else "none",
            "limit": ranking,
            "reason": "none",
            "follow_up": follow,
        }
        try:
            checked, fragment, p = validated_plan(Proposal.model_validate(data), ctx, fragment)
            out = query.compile_query(checked, fragment, p)
        except query.Clarify:
            require(negative and previous == self.saved)
            self.held += 1
            return
        require(not negative and expected and previous == self.saved)
        require(self.db.execute("SELECT current_user").fetchone() == ("k_executor",))
        compiled = out.query
        query.inspect(self.db, compiled, self.governor, datetime.now(UTC) + timedelta(seconds=3))
        actual = self.db.execute(compiled.sql, compiled.args).fetchmany(101)
        target = self.db.execute(expected).fetchmany(101)
        require(actual == target and len(target) <= compiled.row_cap)
        result = query.Checked(
            out,
            [[query.scalar(x, t) for x, t in zip(row, out.types, strict=True)] for row in actual],
            0,
            False,
        )
        response = present(checked, fragment, p, result)
        require(
            response.phase == "answered"
            and previous == self.saved
            and snapshot(self.db, policy) == policy
        )
        self.saved = response.result
        self.checks += 1


def verify_qualified():
    """A selected source must agree with every named relation and the exact operand."""
    require(
        profile() == "local_test" and os.environ["KESTREL_INTERACTIVE"].startswith("kestrel-live-check-")
    )
    with migrate.admin("warehouse", migrate.WAREHOUSE) as db, db.transaction(force_rollback=True):
        db.execute("SET LOCAL ROLE k_warehouse_owner")
        db.execute("SET LOCAL search_path=pg_catalog")
        db.execute("SET LOCAL lock_timeout='2s'")
        db.execute("SET LOCAL statement_timeout='4s'")
        db.execute("""
            CREATE SCHEMA cycling;
            CREATE TABLE cycling.outings (
                outing_id integer PRIMARY KEY, trail text NOT NULL, ridden_on date NOT NULL,
                pedal_turns integer, distance_covered integer, hidden_note text
            );
            GRANT USAGE ON SCHEMA cycling TO k_executor;
            GRANT SELECT(outing_id,trail,ridden_on,pedal_turns,distance_covered) ON cycling.outings TO k_executor;
            INSERT INTO insight.domain(namespace,label,classification) VALUES ('cycling'::regnamespace,'Cycling','synthetic');
            INSERT INTO insight.field VALUES
             ('cycling.outings'::regclass,2,'{"roles":["group","filter"],"values":["Bluff","Slope","Marsh"]}'),
             ('cycling.outings'::regclass,3,'{"roles":["group","date","filter"],"aggregates":["count","min","max"]}'),
             ('cycling.outings'::regclass,4,'{"roles":["filter"],"unit":"turns","aggregates":["count","sum","avg","max","min"]}'),
             ('cycling.outings'::regclass,5,'{"roles":["filter"],"unit":"metres","aggregates":["count","sum","avg","max","min"]}');
            INSERT INTO insight.metric VALUES
             ('cycling.outings'::regclass,'route_progress',1,true,'{
                "description":"Total distance recorded on outings.","grain":"outing",
                "requires":["distance_covered","ridden_on"],"unit":"metres","operation":"sum",
                "field":"distance_covered","date":"ridden_on","dimensions":["trail","ridden_on"],
                "timezone":"UTC","calendar":"gregorian"}');
            INSERT INTO cycling.outings VALUES
             (1,'Bluff','2030-04-03',18,29),(2,'Slope','2030-05-01',21,41),
             (3,'Bluff','2030-05-04',40,77),(4,'Marsh','2031-01-14',11,NULL),
             (5,'Slope','2031-02-16',61,80),(6,'Marsh','2031-02-19',10,9);
        """)
        sync(db)
        db.execute("""SELECT set_config('kestrel.tenant_id',tenant::text,true),
                      set_config('kestrel.principal_id',principal::text,true),
                      set_config('kestrel.scope_ref',scope,true) FROM insight.subject""")
        db.execute("SET LOCAL ROLE k_executor")
        source = "cycling.outings"
        oid = db.execute("SELECT 'cycling.outings'::regclass::oid").fetchone()[0]
        sql = "SELECT trail,max(distance_covered) FROM cycling.outings {where} GROUP BY trail ORDER BY trail"
        known = sql.format(where="")
        require(db.execute(known).fetchall() != db.execute(known.replace("max(", "sum(")).fetchall())
        passed = held = 0
        for marker in ("in", "from"):
            a = Analyst(db)
            question = f"Report maximum distance covered by trail {marker} {source}."
            ctx, _ = project(db, snapshot(db), question=question, today="2031-04-05", focus=oid)
            require(
                [t.name for t in ctx.tables] == [source]
                and len(ctx.metrics) == 1
                and len(ctx.columns) == 5
            )
            require(all(c.name != "hidden_note" for c in ctx.columns))
            for change in (
                {"measure": "route_progress", "agg": "metric", "group": ["trail"]},
                {"measure": "distance_covered", "agg": "sum", "group": ["trail"]},
                {"measure": "distance_covered", "agg": "max", "group": []},
            ):
                a.turn(question, source, None, **change, focus=oid, negative=True)
            for variant in (
                "diving.outings",
                "cycling.outings_extra",
                "cycling.outings.hidden_note",
                "cycling.outings.trail.unknown",
                "cycling.outings for Atlantis",
            ):
                a.turn(
                    question.replace(source, variant),
                    source,
                    None,
                    measure="distance_covered",
                    agg="max",
                    group=["trail"],
                    focus=oid,
                    negative=True,
                )
            a.turn(
                question,
                source,
                known,
                measure="distance_covered",
                agg="max",
                group=["trail"],
                focus=oid,
            )
            for filters in ([], [("trail", "ne", "Slope")]):
                a.turn(
                    "Limit this to Slope.", source, None, conditions=filters, follow=True, negative=True
                )
            a.turn(
                "Limit this to Slope.",
                source,
                sql.format(where="WHERE trail='Slope'"),
                conditions=[("trail", "eq", "Slope")],
                follow=True,
            )
            passed += a.checks
            held += a.held
        require(passed == 4 and held == 20)
        print("PASS", passed, "qualified-source reference queries and", held, "holds")


def verify_exclusions():
    """Check postposed exclusions alone, in lists and against a saved grouping."""
    require(
        profile() == "local_test" and os.environ["KESTREL_INTERACTIVE"].startswith("kestrel-live-check-")
    )
    with migrate.admin("warehouse", migrate.WAREHOUSE) as db, db.transaction(force_rollback=True):
        db.execute("SET LOCAL ROLE k_warehouse_owner")
        db.execute("SET LOCAL search_path=pg_catalog")
        db.execute("SET LOCAL lock_timeout='2s'")
        db.execute("SET LOCAL statement_timeout='4s'")
        db.execute("""SELECT set_config('kestrel.tenant_id',tenant::text,true),
                      set_config('kestrel.principal_id',principal::text,true),
                      set_config('kestrel.scope_ref',scope,true) FROM insight.subject""")
        db.execute("SET LOCAL ROLE k_executor")
        source = "logistics.movements"
        base = "SELECT sku,sum(units) FROM logistics.movements {where} GROUP BY sku ORDER BY sku"
        no_valve = base.format(where="WHERE sku <> 'Valve'")
        no_valve_panel = base.format(where="WHERE sku NOT IN ('Valve','Panel')")
        accepted = base.format(where="WHERE sku <> 'Valve' AND condition='Accepted'")
        require(
            len(
                {
                    tuple(db.execute(q).fetchall())
                    for q in (base.format(where=""), no_valve, no_valve_panel, accepted)
                }
            )
            == 4
        )
        filtered = ("sku", "ne", "Valve")
        panel = ("sku", "ne", "Panel")
        allowed = ("condition", "eq", "Accepted")
        checked = held = 0
        for i, (clause, filters, statement) in enumerate(
            [
                ("excluding Valve", [filtered], no_valve),
                ("Valve के बिना", [filtered], no_valve),
                ("Valve ko mat shamil karo", [filtered], no_valve),
                ("Valve को हटा दें", [filtered], no_valve),
                ("Valve aur Panel ke bina", [filtered, panel], no_valve_panel),
                ("Valve और Panel को छोड़कर", [filtered, panel], no_valve_panel),
                ("Valve ko chhodkar aur condition Accepted ke liye", [filtered, allowed], accepted),
                ("condition Accepted ke liye aur Valve ko hatao", [filtered, allowed], accepted),
            ]
        ):
            a = Analyst(db)
            question = "Sum units by sku in logistics.movements " + clause
            args = {"measure": "units", "group": ["sku"]}
            try:
                a.turn(question, source, None, conditions=filters[:-1], negative=True, **args)
                a.turn(
                    question,
                    source,
                    None,
                    conditions=[("sku", "eq", "Valve"), *filters[1:]],
                    negative=True,
                    **args,
                )
                a.turn(question, source, statement, conditions=filters, **args)
                checked += a.checks
                held += a.held
            except Exception as exc:
                raise AssertionError(f"clause {i}") from exc
        a = Analyst(db)
        a.turn(
            "Sum units by sku in logistics.movements",
            source,
            base.format(where=""),
            measure="units",
            group=["sku"],
        )
        previous = deepcopy(a.saved)
        for i, edit in enumerate(("Valve के बिना", "Valve ko mat lena", "Valve को शामिल मत करो")):
            a.saved = deepcopy(previous)
            try:
                for invalid in ([], [("sku", "eq", "Valve")]):
                    a.turn(edit, source, None, conditions=invalid, follow=True, negative=True)
                a.turn(edit, source, no_valve, conditions=[filtered], follow=True)
            except Exception as exc:
                raise AssertionError(f"edit {i}") from exc
        checked += a.checks
        held += a.held
        require(checked == 12 and held == 22)
        print("PASS", checked, "multilingual reference queries and", held, "holds")


def verify():
    require(
        profile() == "local_test" and os.environ["KESTREL_INTERACTIVE"].startswith("kestrel-live-check-")
    )
    with migrate.admin("warehouse", migrate.WAREHOUSE) as db, db.transaction(force_rollback=True):
        db.execute("SET LOCAL ROLE k_warehouse_owner")
        db.execute("SET LOCAL search_path=pg_catalog")
        db.execute("SET LOCAL statement_timeout='4s'")
        db.execute("SET LOCAL lock_timeout='2s'")
        db.execute("""SELECT set_config('kestrel.tenant_id',tenant::text,true),
                 set_config('kestrel.principal_id',principal::text,true),
                 set_config('kestrel.scope_ref',scope,true) FROM insight.subject""")
        db.execute("SET LOCAL ROLE k_executor")
        a = Analyst(db)
        inventory = "logistics.movements"
        initial = """SELECT sku,sum(units) FROM logistics.movements
                    WHERE sku<>'Panel' AND extract(year FROM posted)=2024 GROUP BY sku ORDER BY sku"""
        a.turn(
            "Sum quantity per item during 2024 except Panel",
            inventory,
            initial,
            measure="units",
            group=["sku"],
            conditions=[("sku", "ne", "Panel")],
            period=("2024-01-01", "2025-01-01"),
            date_column="posted",
        )
        a.turn(
            "Shift that window one year forward",
            inventory,
            None,
            follow=True,
            period=("2024-01-01", "2025-01-01"),
            negative=True,
        )
        a.turn(
            "Shift that window one year forward",
            inventory,
            initial.replace("2024", "2025"),
            follow=True,
            period=("2025-01-01", "2026-01-01"),
        )
        a.turn(
            "Which item was second highest by total quantity?",
            inventory,
            None,
            ranking=1,
            follow=True,
            negative=True,
        )
        a.turn(
            "Go back four quarters",
            inventory,
            initial,
            period=("2024-01-01", "2025-01-01"),
            measure="units",
            date_column="posted",
        )
        a.turn(
            "And during 2025?",
            inventory,
            initial.replace("2024", "2025"),
            measure="units",
            period=("2025-01-01", "2026-01-01"),
            date_column="posted",
        )
        a.turn(
            "And during 2026?",
            inventory,
            None,
            measure="units",
            period=("2025-01-01", "2026-01-01"),
            date_column="posted",
            negative=True,
        )
        a.turn(
            "Now regroup by warehouse instead",
            inventory,
            """SELECT d.hub,sum(m.units) FROM logistics.movements m JOIN logistics.depots d USING(depot_id)
                 WHERE m.sku<>'Panel' AND extract(year FROM m.posted)=2025 GROUP BY d.hub ORDER BY d.hub""",
            group=["hub"],
            measure="units",
            joined=True,
        )
        a.turn("Show that by agency instead", inventory, None, group=["sku"], follow=True, negative=True)
        a.turn(
            "Use the mean instead",
            inventory,
            """SELECT d.hub,avg(m.units) FROM logistics.movements m JOIN logistics.depots d USING(depot_id)
                 WHERE m.sku<>'Panel' AND extract(year FROM m.posted)=2025 GROUP BY d.hub ORDER BY d.hub""",
            measure="units",
            agg="avg",
        )
        a.turn(
            "Only Harbor",
            inventory,
            """SELECT d.hub,avg(m.units) FROM logistics.movements m JOIN logistics.depots d USING(depot_id)
                 WHERE m.sku<>'Panel' AND extract(year FROM m.posted)=2025 AND d.hub='Harbor' GROUP BY d.hub""",
            joined=True,
            conditions=[("hub", "eq", "Harbor")],
            follow=True,
        )
        a.turn(
            "Remove the warehouse filter and show all warehouses for 2026",
            inventory,
            """SELECT d.hub,avg(m.units) FROM logistics.movements m JOIN logistics.depots d USING(depot_id)
                 WHERE m.sku<>'Panel' AND extract(year FROM m.posted)=2026 GROUP BY d.hub ORDER BY d.hub""",
            follow=True,
            edit="clear",
            period=("2026-01-01", "2027-01-01"),
        )
        a.turn(
            "Keep the top one",
            inventory,
            """SELECT d.hub,avg(m.units) AS n FROM logistics.movements m JOIN logistics.depots d USING(depot_id)
                 WHERE m.sku<>'Panel' AND extract(year FROM m.posted)=2026 GROUP BY d.hub ORDER BY n DESC,d.hub LIMIT 1""",
            follow=True,
            ranking=1,
        )
        a.turn(
            "Use all available dates",
            inventory,
            """SELECT d.hub,avg(m.units) AS n FROM logistics.movements m JOIN logistics.depots d USING(depot_id)
                 WHERE m.sku<>'Panel' GROUP BY d.hub ORDER BY n DESC,d.hub LIMIT 1""",
            follow=True,
        )
        # An explicitly named new domain cannot see the exclusions or ranking.
        orders = "purchasing.orders"
        a.turn(
            "Mean lead days from purchasing.orders by market",
            orders,
            """SELECT v.market,avg(o.lead_days) FROM purchasing.orders o JOIN purchasing.vendors v USING(vendor_key)
                 GROUP BY v.market ORDER BY v.market""",
            measure="lead_days",
            agg="avg",
            joined=True,
            group=["market"],
        )
        a.turn(
            "Mean lead days for each market",
            orders,
            None,
            measure="delivery_time",
            agg="metric",
            group=["market"],
            joined=True,
            negative=True,
        )
        a.turn(
            "Delivery time from purchasing.orders by market",
            orders,
            """SELECT v.market,avg(o.lead_days) FROM purchasing.orders o JOIN purchasing.vendors v USING(vendor_key)
                 WHERE o.fulfilled GROUP BY v.market ORDER BY v.market""",
            group=["market"],
            joined=True,
            measure="delivery_time",
            agg="metric",
        )
        a.turn(
            "Group by supplier instead",
            orders,
            """SELECT v.supplier,avg(o.lead_days) FROM purchasing.orders o JOIN purchasing.vendors v USING(vendor_key)
                 WHERE o.fulfilled GROUP BY v.supplier ORDER BY v.supplier""",
            group=["supplier"],
            joined=True,
            follow=True,
        )
        a.turn(
            "Only Japan",
            orders,
            """SELECT v.supplier,avg(o.lead_days) FROM purchasing.orders o JOIN purchasing.vendors v USING(vendor_key)
                 WHERE o.fulfilled AND v.market='Japan' GROUP BY v.supplier ORDER BY v.supplier""",
            conditions=[("market", "eq", "Japan")],
            joined=True,
            follow=True,
        )
        require(a.checks == 14 and a.held == 5)
        print(
            "PASS",
            a.checks,
            "reference queries and",
            a.held,
            "holds, RLS, joins, scope reset, typed history",
        )


if __name__ == "__main__":
    verify()
    verify_qualified()
    verify_exclusions()
