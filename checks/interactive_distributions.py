"""E07/E17. Check compiled plans and deliberately wrong alternatives on private QA data.

Run only in the interactive check project's publisher transaction. The outer
transaction always rolls back. The reader is k_executor with an explicit grant.
Application read-only enforcement is checked separately in the browser exercise.
"""

import os
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from apps import migrate
from apps.interactive import query
from apps.interactive.catalogue import snapshot
from apps.interactive.context import project
from apps.interactive.install import profile, sync
from apps.interactive.planning import validated_plan
from apps.interactive.wire import Proposal
from warehouse.compiler import Budget
from warehouse.sales import Measurements


def require(ok):
    if not ok:
        raise AssertionError("independent distribution check")


def setup(c):
    c.execute("""
    CREATE SCHEMA dispatch;
    CREATE TABLE dispatch.bills (
        seq integer PRIMARY KEY, amount numeric, currency text NOT NULL, booked date NOT NULL,
        unit_name text, agent text, private_note text
    );
    CREATE TABLE dispatch.lines (
        seq integer PRIMARY KEY, bill integer REFERENCES dispatch.bills(seq), weight numeric,
        alt integer REFERENCES dispatch.bills(seq)
    );
    GRANT USAGE ON SCHEMA dispatch TO k_executor;
    GRANT SELECT(seq,amount,currency,booked,unit_name,agent) ON dispatch.bills TO k_executor;
    GRANT SELECT(seq,bill,weight,alt) ON dispatch.lines TO k_executor;
    INSERT INTO insight.domain(namespace,label,classification)
        VALUES('dispatch'::regnamespace,'Dispatch','synthetic');
    INSERT INTO insight.field VALUES
        ('dispatch.bills'::regclass,2,'{"aggregates":["sum","min","avg","count","count_distinct"],"currency":"currency"}'),
        ('dispatch.bills'::regclass,3,'{"roles":["group","filter"],"values":["CAD","NZD"]}'),
        ('dispatch.bills'::regclass,4,'{"roles":["date","group","filter"]}'),
        ('dispatch.bills'::regclass,5,'{"roles":["group","filter"],"values":["Elm","Oak","Pine"]}'),
        ('dispatch.bills'::regclass,6,'{"roles":["group","filter"],"aggregates":["count","count_distinct"],
          "members":[{"name":"Empty text","value":"","aliases":["empty","blank"]},{"name":"Unknown","value":"~","aliases":["placeholder"]},{"name":"Kira","value":"K"}]}'),
        ('dispatch.lines'::regclass,2,'{"roles":["filter"],"aggregates":["count"]}'),
        ('dispatch.lines'::regclass,3,'{"unit":"kg","aggregates":["sum","count"]}');
    INSERT INTO insight.relationship VALUES
        ('dispatch.bills'::regclass,1,'dispatch.lines'::regclass,2,true);
    INSERT INTO dispatch.bills VALUES
        (1,40,'CAD','2044-01-01','Oak','K'),
        (2,40,'CAD','2044-12-31','Elm','K'),
        (3,180,'NZD','2045-01-01','Pine',NULL),
        (4,NULL,'CAD','2043-12-31','Oak',''),
        (5,20,'CAD','2044-02-29','Pine','~');
    INSERT INTO dispatch.lines VALUES
        (1,1,3,2),(2,1,2,2),(3,2,1,3),(4,3,7,4),(5,NULL,11,NULL);
    """)
    sync(c)
    c.execute("""SELECT set_config('kestrel.tenant_id',tenant::text,true),
                      set_config('kestrel.principal_id',principal::text,true),
                      set_config('kestrel.scope_ref',scope,true) FROM insight.subject""")
    c.execute("SET LOCAL ROLE k_executor")


def pick(alias, ctx):
    if alias in ("bills", "lines"):
        return next(t.id for t in ctx.tables if t.name == "dispatch." + alias)
    return next(c.id for c in ctx.columns if c.name == alias)


def compile_case(
    c,
    question,
    measure,
    agg,
    *,
    sources=("bills",),
    groups=(),
    conditions=(),
    edge="",
    limit=0,
    direction="top",
    dates=None,
    comparison="none",
    calculation="none",
):
    ctx, fragment = project(c, snapshot(c), question=question, today="2045-03-14")
    require(all(item.name != "private_note" for item in ctx.columns))
    ids = lambda name: pick(name, ctx)
    aliases = [ids(n) for n in sources]
    links = [j.id for j in ctx.links if ctx.refs()[j.left].name == edge] if edge else []
    if edge:
        require(len(links) == 1)
    filters = []
    for name, op, value in conditions:
        col = ids(name)
        ref = next(v.id for v in ctx.values if (v.column, v.label) == (col, value)) if value else ""
        filters.append({"column": col, "op": op, "value": ref})
    raw = Proposal.model_validate(
        {
            "intent": "query",
            "source": aliases[0],
            "measures": [{"ref": ids(measure), "aggregate": agg}],
            "dimensions": list(map(ids, groups)),
            "links": links,
            "date": ids("booked") if dates else "",
            "grain": "none",
            "start": dates[0] if dates else "",
            "end_exclusive": dates[1] if dates else "",
            "edit": "add" if filters else "inherit",
            "filters": filters,
            "rank": direction if limit else "none",
            "limit": limit,
            "order": "auto",
            "comparison": comparison,
            "calculation": calculation,
            "chart": "auto",
            "follow_up": False,
            "reason": "none",
        }
    )
    return query.compile_query(*validated_plan(raw, ctx, fragment)).query


def verify_presence():
    """Distinguish column counts from groups eliminated by a WHERE condition."""
    require(
        profile() == "local_test" and os.environ["KESTREL_INTERACTIVE"].startswith("kestrel-live-check-")
    )
    governor = SimpleNamespace(budget=Budget(), stats=Measurements())
    cases = [
        ("where agent has no value", "is_null", "", "agent IS NULL"),
        ("where agent has a value", "not_null", "", "agent IS NOT NULL"),
        ("where agent has not been recorded", "is_null", "", "agent IS NULL"),
        ("where agent is not recorded", "is_null", "", "agent IS NULL"),
        ("excluding non-null agent", "is_null", "", "agent IS NULL"),
        ("where agent गायब नहीं है", "not_null", "", "agent IS NOT NULL"),
        ("where agent उपलब्ध नहीं है", "is_null", "", "agent IS NULL"),
        ("where agent null nahin hai", "not_null", "", "agent IS NOT NULL"),
        ("with non-blank agent", "ne", "Empty text", "length(agent)>0"),
        ("where agent is non-empty", "ne", "Empty text", "length(agent)>0"),
        ("where agent khali hai", "eq", "Empty text", "length(agent)=0"),
        ("where agent खाली नहीं है", "ne", "Empty text", "length(agent)>0"),
        ("where agent is unknown", "eq", "Unknown", "agent='~'"),
        ("where agent unknown nahi hai", "ne", "Unknown", "agent IS NOT NULL AND agent<>'~'"),
    ]
    tests = held = 0
    with migrate.admin("warehouse", migrate.WAREHOUSE) as c:
        before = c.execute("SELECT revision FROM insight.epoch WHERE NOT dirty").fetchone()
        with c.transaction(force_rollback=True):
            c.execute("SET LOCAL ROLE k_warehouse_owner")
            c.execute("SET LOCAL search_path=pg_catalog")
            c.execute("SET LOCAL statement_timeout='4s'")
            c.execute("SET LOCAL lock_timeout='2s'")
            setup(c)

            def compare(q, ref, op, statement, **kwargs):
                compiled = compile_case(c, q, ref, op, **kwargs)
                query.inspect(c, compiled, governor, datetime.now(UTC) + timedelta(seconds=3))
                result = c.execute(compiled.sql, compiled.args).fetchmany(101)
                expected = c.execute(statement).fetchmany(101)
                require(result == expected and len(result) < 101)
                return result

            def reject(q, ref, op, **kwargs):
                try:
                    compile_case(c, q, ref, op, **kwargs)
                except query.Clarify:
                    return
                raise AssertionError("unverified missing condition")

            for dist, sql in (
                ("mixed", None),
                ("empty-group", "UPDATE dispatch.bills SET agent=NULL WHERE unit_name='Pine'"),
                ("empty", "DELETE FROM dispatch.lines; DELETE FROM dispatch.bills"),
            ):
                if sql:
                    c.execute("SET LOCAL ROLE k_warehouse_owner")
                    c.execute(sql)
                    c.execute("SET LOCAL ROLE k_executor")
                require(c.execute("SELECT current_user").fetchone() == ("k_executor",))
                for i, (suffix, op, value, condition) in enumerate(cases, 1):
                    q = "Count rows in dispatch.bills " + suffix
                    try:
                        compare(
                            q,
                            "bills",
                            "count",
                            "SELECT count(1) FROM dispatch.bills WHERE " + condition,
                            conditions=[("agent", op, value)],
                        )
                        tests += 1
                        for alt in (
                            [],
                            [
                                (
                                    "agent",
                                    {
                                        "is_null": "not_null",
                                        "not_null": "is_null",
                                        "eq": "ne",
                                        "ne": "eq",
                                    }[op],
                                    value,
                                )
                            ],
                        ):
                            reject(q, "bills", "count", conditions=alt)
                            held += 1
                    except Exception as exc:
                        raise AssertionError(f"{dist} case {i}") from exc
                for agg, verb, fn in (
                    ("count", "", "count(agent)"),
                    ("count_distinct", "distinct ", "count(distinct agent)"),
                ):
                    q = "Count " + verb + "agents by unit_name in dispatch.bills where agent is not null"
                    filtered = compare(
                        q,
                        "agent",
                        agg,
                        "SELECT unit_name,"
                        + fn
                        + " FROM dispatch.bills WHERE agent IS NOT NULL GROUP BY unit_name ORDER BY unit_name",
                        groups=["unit_name"],
                        conditions=[("agent", "not_null", "")],
                    )
                    tests += 1
                    reject(q, "agent", agg, groups=["unit_name"])
                    held += 1
                    if dist == "empty-group":
                        alternative = c.execute(
                            "SELECT unit_name,"
                            + fn
                            + " FROM dispatch.bills GROUP BY unit_name ORDER BY unit_name"
                        ).fetchmany(101)
                        require(filtered != alternative and ("Pine", 0) in alternative)
                q = "Count non-null agents by unit_name in dispatch.bills"
                direct = compare(
                    q,
                    "agent",
                    "count",
                    "SELECT unit_name,count(*) FILTER(WHERE agent IS NOT NULL) FROM dispatch.bills GROUP BY unit_name ORDER BY unit_name",
                    groups=["unit_name"],
                )
                tests += 1
                if dist == "empty-group":
                    require(("Pine", 0) in direct)
                reject(q, "agent", "count", groups=["unit_name"], conditions=[("agent", "not_null", "")])
                held += 1
                for phrase in (
                    "with no agent",
                    "with no match for agent",
                    "that lack agent",
                    "with no dispatcher",
                    "with null agent link",
                    "with an agent",
                    "with missing agent record",
                    "where agent has no match",
                    "with no known agent",
                    "that do not have an agent",
                    "where agent has no entry",
                ):
                    reject("Count rows in dispatch.bills " + phrase, "bills", "count")
                    held += 1
        require(
            before
            and c.execute("SELECT revision FROM insight.epoch WHERE NOT dirty").fetchone() == before
        )
        require(c.execute("SELECT to_regnamespace('dispatch')").fetchone() == (None,))
    require(tests == 51 and held == 126)
    print(
        "PASS",
        tests,
        "independent SQL references,",
        held,
        "held, two grouped count discriminators, rollback",
    )


# Each reference is independently authored. Never use a model or the compiler to create expected rows.
CASES = [
    (
        "Minimum amount in CAD from dispatch.bills",
        "amount",
        "min",
        "SELECT min(amount) FROM dispatch.bills WHERE currency='CAD'",
        {"conditions": [("currency", "eq", "CAD")]},
    ),
    (
        "Sum amount by currency in dispatch.bills",
        "amount",
        "sum",
        "SELECT currency,sum(amount) FROM dispatch.bills GROUP BY currency ORDER BY currency",
        {"groups": ["currency"]},
    ),
    ("Count rows in dispatch.bills", "bills", "count", "SELECT count(1) FROM dispatch.bills", {}),
    (
        "Count non-null agent values in dispatch.bills",
        "agent",
        "count",
        "SELECT count(*) FROM dispatch.bills WHERE agent IS NOT NULL",
        {},
    ),
    (
        "Count distinct agent values in dispatch.bills",
        "agent",
        "count_distinct",
        "SELECT count(*) FROM (SELECT agent FROM dispatch.bills WHERE agent IS NOT NULL GROUP BY agent) AS people",
        {},
    ),
    (
        "Count rows in dispatch.bills with missing agent",
        "bills",
        "count",
        "SELECT count(*) FROM dispatch.bills WHERE agent IS NULL",
        {"conditions": [("agent", "is_null", "")]},
    ),
    (
        "Count rows in dispatch.bills with blank agent",
        "bills",
        "count",
        "SELECT count(*) FROM dispatch.bills WHERE length(agent)=0",
        {"conditions": [("agent", "eq", "Empty text")]},
    ),
    (
        "Count rows in dispatch.bills for agent placeholder",
        "bills",
        "count",
        "SELECT count(1) FROM dispatch.bills WHERE agent='~'",
        {"conditions": [("agent", "eq", "Unknown")]},
    ),
    (
        "Count rows in dispatch.bills excluding agent Kira",
        "bills",
        "count",
        "SELECT count(1) FROM dispatch.bills WHERE agent IS NOT NULL AND NOT agent='K'",
        {"conditions": [("agent", "ne", "Kira")]},
    ),
    (
        "Top 2 unit_name by sum of amount in CAD from dispatch.bills",
        "amount",
        "sum",
        "SELECT unit_name,sum(amount) AS total FROM dispatch.bills WHERE currency='CAD' GROUP BY unit_name ORDER BY total DESC NULLS LAST,unit_name FETCH FIRST 2 ROWS ONLY",
        {"groups": ["unit_name"], "conditions": [("currency", "eq", "CAD")], "limit": 2},
    ),
    (
        "Sum amount in CAD for 2044 from dispatch.bills",
        "amount",
        "sum",
        "SELECT sum(amount) FROM dispatch.bills WHERE currency='CAD' AND extract(year FROM booked)=2044",
        {"conditions": [("currency", "eq", "CAD")], "dates": ("2044-01-01", "2045-01-01")},
    ),
    (
        "Count rows in dispatch.bills on 29 February 2044",
        "bills",
        "count",
        "SELECT count(*) FROM dispatch.bills WHERE booked=make_date(2044,2,29)",
        {"dates": ("2044-02-29", "2044-03-01")},
    ),
    (
        "Count rows in dispatch.bills from 2044-01-01 through 2044-02-29",
        "bills",
        "count",
        "SELECT count(*) FROM dispatch.bills WHERE booked BETWEEN make_date(2044,1,1) AND make_date(2044,2,29)",
        {"dates": ("2044-01-01", "2044-03-01")},
    ),
    (
        "Count rows in dispatch.bills last quarter",
        "bills",
        "count",
        "SELECT count(*) FROM dispatch.bills WHERE (extract(year FROM booked), extract(quarter FROM booked))=(2044,4)",
        {"dates": ("2044-10-01", "2045-01-01")},
    ),
    (
        "Compare row counts in dispatch.bills for 2044 versus 2043",
        "bills",
        "count",
        """SELECT newer,older,round(100*(newer-older)::numeric/nullif(older,0),6)
           FROM (SELECT count(CASE WHEN extract(year FROM booked)=2044 THEN 1 END) AS newer,
                        count(CASE WHEN extract(year FROM booked)=2043 THEN 1 END) AS older
                 FROM dispatch.bills) x""",
        {"dates": ("2044-01-01", "2045-01-01"), "comparison": "prior_year"},
    ),
    (
        "Count rows in dispatch.lines where bill is missing",
        "lines",
        "count",
        "SELECT count(*) FROM dispatch.lines l WHERE NOT EXISTS (SELECT FROM dispatch.bills b WHERE b.seq=l.bill)",
        {"sources": ["lines"], "conditions": [("bill", "is_null", "")]},
    ),
    (
        "Sum weight from dispatch.lines by unit_name from dispatch.bills using bill",
        "weight",
        "sum",
        "SELECT (SELECT unit_name FROM dispatch.bills b WHERE b.seq=l.bill),sum(weight) FROM dispatch.lines l GROUP BY 1 ORDER BY 1",
        {"sources": ["lines", "bills"], "groups": ["unit_name"], "edge": "bill"},
    ),
    (
        "Sum weight from dispatch.lines by unit_name from dispatch.bills using alt",
        "weight",
        "sum",
        "SELECT b.unit_name,sum(l.weight) FROM dispatch.bills b RIGHT JOIN dispatch.lines l ON l.alt=b.seq GROUP BY b.unit_name ORDER BY b.unit_name",
        {"sources": ["lines", "bills"], "groups": ["unit_name"], "edge": "alt"},
    ),
]


def ranked_changes(c, governor):
    """Vary signed amounts independently of their rank, sign, period coverage and currency."""
    populations = {
        "original": [
            (1000, 1040),
            (100, 180),
            (35, 115),
            (0, 60),
            (400, 300),
            (50, 10),
            (30, 30),
            (None, 3000),
        ],
        "only_gains": [(-14, -7), (60, 75), (-6, -3), (0, 80), (9, 9), (None, 4000)],
        "only_losses": [(-10, -16), (70, 49), (-5, -8), (0, -70), (5, 5), (None, -8000)],
        "no_direction": [(8, 8), (-9, -9), (0, 0), (None, 999), (-800, None), (None, None)],
        "close_rates": [(100000000, 110000000), (99999999, 109999999), (100, -5), (-20, -21)],
    }
    count = wrong = 0
    for name, rows in populations.items():
        with c.transaction(force_rollback=True):
            c.execute("SET LOCAL ROLE k_warehouse_owner")
            with c.cursor() as cur:
                cur.executemany(
                    """INSERT INTO dispatch.bills(seq,unit_name,currency,booked,amount)
                    VALUES(%s,%s,'CAD',make_date(%s,8,1),%s)""",
                    [
                        (i * 10 + j, f"Site {i}", 2050 + j, value)
                        for i, pair in enumerate(rows, 1)
                        for j, value in enumerate(pair)
                    ],
                )
            # Distinguish an absent baseline from a zero and guard against unit mixing.
            c.execute("""INSERT INTO dispatch.bills(seq,unit_name,currency,booked,amount)
                VALUES (200,'Late','CAD','2051-01-01',9000),(201,'Absent','CAD','2050-12-31',3000),
                       (202,'Other','NZD','2050-08-01',5),(203,'Other','NZD','2051-08-01',9000)""")
            c.execute("SET LOCAL ROLE k_executor")
            passed, controls = check_ranked_change(c, governor, name)
            count += passed
            wrong += controls
    return count, wrong


def check_ranked_change(c, governor, name):
    reference = """WITH amounts AS (
              SELECT unit_name,
                SUM(CASE WHEN extract(year FROM booked)=2050 THEN amount END) AS old,
                SUM(CASE WHEN extract(year FROM booked)=2051 THEN amount END) AS new
              FROM dispatch.bills WHERE currency='CAD' GROUP BY unit_name
         ), changes AS (
           SELECT *,new-old AS diff, (new-old)*100/nullif(abs(old),0) AS ratio FROM amounts)
         SELECT unit_name,new,old,round(ratio,6) FROM changes """
    for phrase, rank, mode, calculation, tail in (
        (
            "Which unit name had the biggest increase",
            "top",
            "prior_year",
            "growth",
            "WHERE diff=(SELECT max(diff) FROM changes WHERE diff>0) ORDER BY unit_name",
        ),
        (
            "Which unit name had the smallest increase",
            "bottom",
            "prior_year",
            "growth",
            "WHERE diff=(SELECT min(diff) FROM changes WHERE diff>0) ORDER BY unit_name",
        ),
        (
            "Which unit name had the largest percentage increase",
            "top",
            "percent_change",
            "growth",
            "WHERE ratio=(SELECT max(ratio) FROM changes WHERE ratio>0) ORDER BY unit_name",
        ),
        (
            "Which unit name had the largest decline",
            "top",
            "prior_year",
            "decline",
            "WHERE diff=(SELECT min(diff) FROM changes WHERE diff<0) ORDER BY unit_name",
        ),
        (
            "Which unit name had the largest percentage decrease",
            "top",
            "percent_change",
            "decline",
            "WHERE ratio=(SELECT min(ratio) FROM changes WHERE ratio<0) ORDER BY unit_name",
        ),
        (
            "Show top one unit name by increase",
            "top",
            "prior_year",
            "growth",
            "WHERE diff>0 ORDER BY diff DESC,unit_name LIMIT 1",
        ),
    ):
        text = phrase + " in sum of amount in CAD between 2050 and 2051 from dispatch.bills"
        compiled = compile_case(
            c,
            text,
            "amount",
            "sum",
            groups=["unit_name"],
            conditions=[("currency", "eq", "CAD")],
            limit=1,
            direction=rank,
            dates=("2051-01-01", "2052-01-01"),
            comparison=mode,
            calculation=calculation,
        )
        query.inspect(c, compiled, governor, datetime.now(UTC) + timedelta(seconds=3))
        found = c.execute(compiled.sql, compiled.args).fetchmany(101)
        expected = c.execute(reference + tail).fetchmany(101)
        require(found == expected and len(found) <= compiled.row_cap)
        if (
            name == "no_direction"
            or (name == "only_losses" and calculation == "growth")
            or (name == "only_gains" and calculation == "decline")
        ):
            require(not found)
    wrong = 0
    if name == "original":
        maxima = c.execute(
            reference + "WHERE diff=(SELECT max(diff) FROM changes WHERE diff>0)"
        ).fetchall()
        require(len(maxima) == 2)
        for bad in ("WHERE diff>0 ORDER BY new DESC LIMIT 1", "WHERE diff>0 ORDER BY diff DESC LIMIT 1"):
            require(c.execute(reference + bad).fetchall() != maxima)
            wrong += 1
    if name in ("only_gains", "only_losses"):
        positive = name == "only_gains"
        direction = ">" if positive else "<"
        opposite = "min" if positive else "max"
        best = "max" if positive else "min"
        # Wrong direction, signed denominator and ordering by amount are distinct errors.
        require(c.execute(reference + f"WHERE diff=(SELECT {opposite}(diff) FROM changes)").fetchall())
        correct = c.execute(
            reference
            + f"WHERE ratio=(SELECT {best}(ratio) FROM changes WHERE ratio{direction}0) ORDER BY unit_name"
        ).fetchall()
        require(len(correct) == 2)
        for bad in (
            f"WHERE diff/nullif(old,0)=(SELECT {best}(diff/nullif(old,0)) FROM changes WHERE diff{direction}0) ORDER BY unit_name",
            f"WHERE diff=(SELECT {best}(diff) FROM changes WHERE diff{direction}0) ORDER BY unit_name",
        ):
            require(c.execute(reference + bad).fetchall() != correct)
            wrong += 1
        wrong += 1
    if name == "no_direction":
        for bad in ("WHERE new>coalesce(old,0)", "WHERE coalesce(new,0)<old", "WHERE diff>=0"):
            require(c.execute(reference + bad).fetchall())
            wrong += 1
    if name == "close_rates":
        # Ranking must not compare rounded display percentages.
        require(
            len(
                c.execute(
                    reference
                    + "WHERE round(ratio,6)=(SELECT max(round(ratio,6)) FROM changes WHERE ratio>0)"
                ).fetchall()
            )
            == 2
        )
        require(
            len(
                c.execute(
                    reference + "WHERE ratio=(SELECT max(ratio) FROM changes WHERE ratio>0)"
                ).fetchall()
            )
            == 1
        )
        wrong += 1
    return 6, wrong


def verify():
    require(
        profile() == "local_test" and os.environ["KESTREL_INTERACTIVE"].startswith("kestrel-live-check-")
    )
    governor = SimpleNamespace(budget=Budget(), stats=Measurements())
    count = wrong = 0
    with migrate.admin("warehouse", migrate.WAREHOUSE) as c:
        original = c.execute("SELECT revision FROM insight.epoch WHERE NOT dirty").fetchone()
        with c.transaction(force_rollback=True):
            c.execute("SET LOCAL ROLE k_warehouse_owner")
            c.execute("SET LOCAL search_path=pg_catalog")
            c.execute("SET LOCAL statement_timeout='4s'")
            c.execute("SET LOCAL lock_timeout='2s'")
            setup(c)
            count, wrong = ranked_changes(c, governor)
            for prefix, change in [
                ("ties", None),
                (
                    "skew",
                    "UPDATE dispatch.bills SET amount=amount*seq,agent=CASE WHEN seq=3 THEN NULL ELSE 'K' END",
                ),
                ("currency", "UPDATE dispatch.bills SET amount=1 WHERE currency='NZD'"),
                ("zero", "UPDATE dispatch.bills SET amount=0 WHERE currency='CAD'"),
                ("empty", "DELETE FROM dispatch.lines; DELETE FROM dispatch.bills"),
            ]:
                if change:
                    c.execute("SET LOCAL ROLE k_warehouse_owner")
                    c.execute(change)
                    c.execute("SET LOCAL ROLE k_executor")
                require(c.execute("SELECT current_user").fetchone() == ("k_executor",))
                for number, (q, ref, op, statement, extra) in enumerate(CASES, 1):
                    try:
                        compiled = compile_case(c, q, ref, op, **extra)
                        query.inspect(c, compiled, governor, datetime.now(UTC) + timedelta(seconds=3))
                        found = c.execute(compiled.sql, compiled.args).fetchmany(101)
                        target = c.execute(statement).fetchmany(101)
                        require(found == target and len(target) <= 100)
                    except Exception as exc:
                        raise AssertionError(f"distribution {prefix} position {number}") from exc
                    count += 1
                if prefix in ("currency", "zero"):
                    minimum = c.execute(CASES[0][3]).fetchone()
                    broader = c.execute("SELECT min(amount) FROM dispatch.bills").fetchone()
                    require((minimum == broader) == (prefix == "zero"))
                    wrong += int(minimum != broader)
                if prefix == "ties":
                    require(c.execute(CASES[-1][3]).fetchall() != c.execute(CASES[-2][3]).fetchall())
                    wrong += 1
                    for wording in (CASES[-1][0], CASES[-1][0].rsplit(" using", 1)[0]):
                        try:
                            compile_case(c, wording, "weight", "sum", **CASES[-2][4])
                        except query.Clarify as exc:
                            require(str(exc) == "path")
                        else:
                            raise AssertionError("unverified parallel relationship")
                    for word, alternate in (
                        (
                            "through",
                            "SELECT count(*) FROM dispatch.bills WHERE booked >= make_date(2044,1,1) AND booked < make_date(2044,2,29)",
                        ),
                        (
                            "last quarter",
                            "SELECT count(*) FROM dispatch.bills WHERE extract(year FROM booked)=2044",
                        ),
                        ("bill is missing", "SELECT count(bill) FROM dispatch.lines WHERE bill IS NULL"),
                    ):
                        (reference,) = [sql for q, _, _, sql, _ in CASES if word in q]
                        require(c.execute(reference).fetchone() != c.execute(alternate).fetchone())
                        wrong += 1
                    oracle = c.execute(
                        "SELECT sum(amount) FROM dispatch.bills WHERE currency='CAD'"
                    ).fetchone()
                    for mutated in (
                        "SELECT sum(DISTINCT amount) FROM dispatch.bills WHERE currency='CAD'",
                        "SELECT sum(amount) FROM dispatch.bills JOIN dispatch.lines ON bill=bills.seq WHERE currency='CAD'",
                        "SELECT sum(amount) FROM dispatch.bills",
                    ):
                        require(c.execute(mutated).fetchone() != oracle)
                        wrong += 1
                    require(
                        c.execute(
                            "SELECT count(agent) FROM dispatch.bills WHERE agent IS NULL"
                        ).fetchone()
                        != c.execute(
                            "SELECT count(*) FROM dispatch.bills WHERE agent IS NULL"
                        ).fetchone()
                    )
                    wrong += 1
            for text, fields in [
                ("Sum amount from dispatch.bills", {}),
                (
                    "Sum amount in CAD from dispatch.bills by weight from dispatch.lines",
                    {
                        "conditions": [("currency", "eq", "CAD")],
                        "groups": ["weight"],
                        "edge": "bill",
                        "sources": ["bills", "lines"],
                    },
                ),
            ]:
                try:
                    compile_case(c, text, "amount", "sum", **fields)
                except ValueError:
                    pass
                else:
                    raise AssertionError("mixed unit or reverse aggregate")
            stale = snapshot(c)
            c.execute("SET LOCAL ROLE k_warehouse_owner")
            c.execute("REVOKE SELECT(amount) ON dispatch.bills FROM k_executor")
            c.execute("ALTER TABLE dispatch.bills RENAME COLUMN unit_name TO lab")
            sync(c)
            c.execute("SET LOCAL ROLE k_executor")
            try:
                snapshot(c, stale)
            except PermissionError:
                pass
            else:
                raise AssertionError("stale projection")
            require(
                c.execute("""SELECT count(*) FROM insight.document WHERE relation='dispatch.bills'::regclass
                      AND label IN ('unit_name','amount','private_note')""").fetchone()
                == (0,)
            )
        require(
            original
            and original == c.execute("SELECT revision FROM insight.epoch WHERE NOT dirty").fetchone()
        )
        require(c.execute("SELECT to_regnamespace('dispatch')").fetchone() == (None,))
    print(
        "PASS",
        count,
        "independent comparisons and",
        wrong,
        "wrong alternatives, RLS scope, drift, rollback",
    )


if __name__ == "__main__":
    verify()
    verify_presence()
