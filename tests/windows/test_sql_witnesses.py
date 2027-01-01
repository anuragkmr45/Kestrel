"""E17 Windows QA. Portable SQL witnesses for independent verification on the Mac.

No PostgreSQL client, business rows, execution adapter or model dependency. SQLite
only evaluates fixed test SELECTs against small in-memory synthetic relations.
The production SQL compiler and PostgreSQL permissions require separate evidence.
"""
from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from fractions import Fraction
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

# Independent E17 controls for the signed change ordering used by the planner.
# Prior and current are consecutive calendar months of unequal length.
CHANGE = """
WITH totals AS (
  SELECT partner,
         SUM(minor) FILTER (WHERE day < '2040-02-01') AS prior,
         SUM(minor) FILTER (WHERE day >= '2040-02-01') AS current
  FROM permitted
  WHERE day >= '2040-01-01' AND day < '2040-03-01' AND unit = :currency
  GROUP BY partner
), scores AS (
  SELECT partner, prior, current,
         :sign * (current - prior) /
           CASE WHEN :pct THEN NULLIF(ABS(prior), 0) * 1.0 ELSE 1 END AS score
  FROM totals
)
SELECT partner, prior, current FROM scores
WHERE score > 0 AND score = (SELECT MAX(score) FROM scores)
ORDER BY partner"""

# None denotes no fact for that period. Zero is an observed total.
MONTHS = {
    "loss_recovery": ((-8, -4), (32, 40), (16, 16)),
    "decline": ((-8, -12), (32, 24), (16, 16)),
    "equal_gain": ((16, 20), (8, 12), (4, 1)),
    "zero_and_missing": ((0, 64), (None, 128), (8, 9)),
    "no_current": ((8, None), (0, 0), (4, 4)),
}


def leaders(pairs, sign, pct):
    candidates = []
    for partner, (old, new) in enumerate(pairs, 1):
        if old is None or new is None or (pct and old == 0):
            continue
        score = Fraction(sign * (new - old), abs(old) if pct else 1)
        if score > 0:
            candidates.append((score, (partner, old, new)))
    best = max((s for s, _ in candidates), default=None)
    return [row for s, row in candidates if s == best]


class RankedChange(TestCase):
    def test_signed_rank_changes_preserve_the_requested_period_and_measure(self):
        alternatives = {
            "signed_denominator": CHANGE.replace("ABS(prior)", "prior"),
            "zero_as_one": CHANGE.replace("NULLIF(ABS(prior), 0)", "MAX(ABS(prior), 1)"),
            "filled_missing": CHANGE.replace("current - prior", "current - COALESCE(prior, 0)"),
            "absolute_only": CHANGE.replace("WHEN :pct", "WHEN 0"),
            "largest_current": CHANGE.replace("current - prior", "current"),
            "wrong_direction": CHANGE.replace("current - prior", "prior - current"),
            "no_positive_result": CHANGE.replace("score > 0 AND ", ""),
            "single_winner": CHANGE + " LIMIT 1",
            "currency_removed": CHANGE.replace(" AND unit = :currency", ""),
            "previous_month_extra_day": CHANGE.replace("2040-01-01", "2039-12-31"),
            "lost_leap_day": CHANGE.replace("2040-03-01", "2040-02-29"),
            "included_next_month": CHANGE.replace("day < '2040-03-01'", "day <= '2040-03-01'"),
            "unscoped": CHANGE.replace("FROM permitted", "FROM orders"),
        }
        witnessed = set()
        for name, pairs in MONTHS.items():
            rows = [Order(i * 10 + offset, i, day, UNIT, amount, None, None)
                    for i, pair in enumerate(pairs, 1)
                    for offset, (amount, day) in enumerate(zip(pair, ("2040-01-01", "2040-02-29"), strict=True))
                    if amount is not None]
            rows.extend((Order(81, 1, "2039-12-31", UNIT, 1024, None, None),
                         Order(82, 1, "2040-03-01", UNIT, 2048, None, None),
                         Order(83, 3, "2040-02-25", "CHF", 128, None, None),
                         Order(84, 2, "2040-02-28", UNIT, 8192, None, None)))
            with sample(rows, {row.number for row in rows if row.number != 84}) as db:
                for sign in (1, -1):
                    for pct in (True, False):
                        with self.subTest(distribution=name, sign=sign, percent=pct):
                            params = dict(currency=UNIT, sign=sign, pct=pct)
                            expected = leaders(pairs, sign, pct)
                            self.assertEqual(db.execute(CHANGE, params).fetchmany(4), expected)
                            for defect, sql in alternatives.items():
                                if db.execute(sql, params).fetchmany(4) != expected:
                                    witnessed.add(defect)
        self.assertEqual(set(alternatives) - witnessed, set())
