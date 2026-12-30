"""E17 Windows QA. Portable SQL witnesses for independent verification on the Mac.

No PostgreSQL client, business rows, execution adapter or model dependency. SQLite
only evaluates fixed test SELECTs against small in-memory synthetic relations.
The production SQL compiler and PostgreSQL permissions require separate evidence.
"""
from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
import sqlite3
from unittest import TestCase


@dataclass(frozen=True)
class Order:
    number: int
    partner: int
    day: str
    unit: str
    minor: int
    label: str | None
    due: int | None


# Dates have already been resolved into the approved business calendar. Exact
# money uses integer minor units. Partner 2 shares a display name with 1.
PARTNERS = ((1, "Jet", "North"), (2, "Jet", "South"), (3, "Stone", "North"))
ROWS = (
    Order(11, 1, "2040-01-01", "EUR", 970, "received", 0),
    Order(12, 2, "2040-02-29", "EUR", 970, "received", 2),
    Order(13, 2, "2040-05-02", "EUR", 130, "", 2),
    Order(14, 1, "2040-12-31", "EUR", 130, None, None),
    Order(15, 3, "2040-03-10", "EUR", 70, "withdrawn", None),
    Order(16, 3, "2040-04-20", "JPY", 1, "received", 0),
    Order(17, 1, "2039-12-31", "EUR", 10, "received", None),
    Order(18, 2, "2041-01-01", "EUR", 9100, "received", 4),
    Order(19, 3, "2040-08-09", "EUR", 100000, "received", 3),
    Order(20, 3, "2040-06-14", "EUR", 0, "unknown", 0),
)
# Multiple accepted lines belong to one order. There is also an order without lines.
LINES = ((11, 1), (11, 1), (11, 0), (12, 1), (13, 1), (14, 1), (15, 0),
         (16, 1), (17, 1), (18, 1), (19, 1))
VISIBLE = frozenset(r.number for r in ROWS if r.number != 19)
VARIANTS = {
    "mixed": (ROWS, VISIBLE),
    "revoked": (ROWS, VISIBLE - {11, 12}),
    "empty": (ROWS, frozenset()),
    "nonzero": (ROWS, VISIBLE - {20}),
    "zero": (ROWS, frozenset({20})),
    "changed": (tuple(replace(r, minor=r.minor + r.number, due=None)
                      if r.number in (11, 13) else r for r in ROWS), VISIBLE),
    "missing": (tuple(replace(r, label=None, due=None) for r in ROWS), VISIBLE),
}
START, END, UNIT = "2040-01-01", "2041-01-01", "EUR"
WINDOW = """FROM permitted o
WHERE o.day >= ? AND o.day < ? AND o.unit = ?"""
ACCEPTED = " AND EXISTS (SELECT 1 FROM line l WHERE l.oid = o.oid AND l.accepted = 1)"
GROUPED = """SELECT p.partner, SUM(o.minor) AS amount
FROM permitted o JOIN partner p ON p.partner = o.partner
WHERE o.day >= ? AND o.day < ? AND o.unit = ?
GROUP BY p.partner ORDER BY amount DESC, p.partner ASC LIMIT 2"""
COUNTED = ("SELECT COUNT(*), COUNT(due), COUNT(DISTINCT due), COUNT(*) FILTER (WHERE due IS NULL), "
           "COUNT(*) FILTER (WHERE label IS NULL), COUNT(*) FILTER (WHERE label = ''), "
           "COUNT(*) FILTER (WHERE label = 'unknown') " + WINDOW)
# Ordinary inequality excludes NULL. A separate request to retain unknowns must
# have a distinct predicate. An empty string and the approved code are values.
EXCLUDE = "SELECT COUNT(*) " + WINDOW + " AND label <> 'withdrawn'"
RETAIN = "SELECT COUNT(*) " + WINDOW + " AND (label <> 'withdrawn' OR label IS NULL)"
MINIMUM = "SELECT MIN(minor) " + WINDOW
TOTAL = "SELECT SUM(o.minor) " + WINDOW + ACCEPTED
QUERIES = dict(total=TOTAL, counted=COUNTED, known=EXCLUDE, keep_unknown=RETAIN,
               ranking=GROUPED, minimum=MINIMUM)


def reference(rows, visible):
    """Independent oracle. Keep zero totals distinct from missing aggregates."""
    facts = [r for r in rows if r.number in visible and r.day[:4] == "2040" and r.unit == UNIT]
    accepted = {n for n, ok in LINES if ok}
    amounts = [r.minor for r in facts if r.number in accepted]
    populated = [r.due for r in facts if r.due is not None]
    labels = Counter(r.label for r in facts)
    totals = defaultdict(int)
    for r in facts:
        totals[r.partner] += r.minor
    keep = len(facts) - labels["withdrawn"]
    counts = (len(facts), len(populated), len(set(populated)), len(facts) - len(populated),
              labels[None], labels[""], labels["unknown"])
    return dict(total=[(sum(amounts) if amounts else None,)], counted=[counts],
                known=[(keep - labels[None],)], keep_unknown=[(keep,)],
                ranking=sorted(totals.items(), key=lambda kv: (-kv[1], kv[0]))[:2],
                minimum=[(min((r.minor for r in facts), default=None),)])


@contextmanager
def sample(rows, visible, *, renamed=False):
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            CREATE TABLE partner(partner integer PRIMARY KEY, title text, region text);
            CREATE TABLE orders(oid integer PRIMARY KEY, partner integer, day text, unit text,
                                minor integer, label text, due integer);
            CREATE TABLE line(oid integer, accepted integer);
            CREATE TABLE scope(oid integer PRIMARY KEY);
            CREATE VIEW permitted AS SELECT o.* FROM orders o JOIN scope s ON o.oid = s.oid;
        """)
        db.executemany("INSERT INTO partner VALUES (?,?,?)", PARTNERS)
        db.executemany("INSERT INTO orders VALUES (?,?,?,?,?,?,?)",
                       ((r.number, r.partner, r.day, r.unit, r.minor, r.label, r.due) for r in rows))
        db.executemany("INSERT INTO line VALUES (?,?)", LINES)
        db.executemany("INSERT INTO scope VALUES (?)", ((k,) for k in visible))
        if renamed:
            db.execute("ALTER TABLE orders RENAME COLUMN minor TO revised_amount")
        db.commit()
        db.execute("PRAGMA query_only = ON")
        yield db


def run(db, statement):
    return db.execute(statement, (START, END, UNIT)).fetchmany(12)


# Mutations deliberately violate one semantic obligation. They are never
# presented as model responses and never run against application data.
MUTATIONS = {
    "fanout": ("total", "SELECT SUM(o.minor) " + WINDOW.replace("permitted o", "permitted o JOIN line l ON l.oid=o.oid")
               + " AND l.accepted = 1"),
    "distinct_amount": ("total", TOTAL.replace("SUM(o.minor)", "SUM(DISTINCT o.minor)")),
    "end_inclusive": ("total", TOTAL.replace("day < ?", "day <= ?")),
    "mixed_unit": ("minimum", MINIMUM.replace("o.unit = ?", "? IS NOT NULL")),
    "currency_group": ("minimum", MINIMUM.replace("o.unit = ?", "? IS NOT NULL") + " GROUP BY unit"),
    "null_as_row": ("counted", COUNTED.replace("COUNT(due)", "COUNT(*)")),
    "distinct_as_present": ("counted", COUNTED.replace("DISTINCT ", "")),
    "empty_as_null": ("counted", COUNTED.replace("label = ''", "label IS NULL")),
    "placeholder_as_null": ("counted", COUNTED.replace("label = 'unknown'", "label IS NULL")),
    "lost_exclusion": ("known", "SELECT COUNT(*) " + WINDOW),
    "unknown_dropped": ("keep_unknown", EXCLUDE),
    "ties": ("ranking", GROUPED.replace("p.partner ASC", "p.partner DESC")),
    "shared_name": ("ranking", GROUPED.replace("p.partner, SUM", "MIN(p.partner), SUM")
                    .replace("GROUP BY p.partner", "GROUP BY p.title").replace("p.partner ASC", "MIN(p.partner) ASC")),
    "omitted_scope": ("total", TOTAL.replace("permitted", "orders")),
    "empty_as_zero": ("total", TOTAL.replace("SUM(o.minor)", "COALESCE(SUM(o.minor), 0)")),
}


class Distribution(TestCase):
    def test_fixed_queries_match_the_independent_row_oracle(self):
        for name, args in VARIANTS.items():
            expected = reference(*args)
            with sample(*args) as db:
                for case, sql in QUERIES.items():
                    with self.subTest(distribution=name, case=case):
                        self.assertEqual(run(db, sql), expected[case])
                with self.assertRaises(sqlite3.OperationalError):
                    db.execute("UPDATE scope SET oid=oid")

    def test_every_defect_has_a_discriminating_witness(self):
        witnesses = Counter()
        for args in VARIANTS.values():
            expected = reference(*args)
            with sample(*args) as db:
                for defect, (case, sql) in MUTATIONS.items():
                    witnesses[defect] += run(db, sql) != expected[case]
        self.assertEqual([k for k in MUTATIONS if not witnesses[k]], [])

    def test_schema_and_permission_changes_require_rebinding(self):
        # The same plan has different authorized inputs after withdrawal.
        with sample(*VARIANTS["mixed"]) as first, sample(*VARIANTS["revoked"]) as second:
            for query in (TOTAL, COUNTED, GROUPED):
                self.assertNotEqual(run(first, query), run(second, query))
        with sample(*VARIANTS["mixed"], renamed=True) as db:
            with self.assertRaises(sqlite3.OperationalError):
                run(db, MINIMUM)
            self.assertEqual(run(db, MINIMUM.replace("minor", "revised_amount")),
                             reference(*VARIANTS["mixed"])["minimum"])
