"""Do not interpret a connective, preposition or aggregate as a category."""

from copy import deepcopy
from unittest import TestCase

from apps.interactive.planning import validated_plan
from apps.interactive.query import Clarify, compile_query
from tests.contract.test_obligations import candidate, prepare


def labelled(word, query, *, alias=False, prior=None):
    return prepare(
        query,
        member=[
            {"name": "Registered" if alias else word, "value": "X09", "aliases": [word] if alias else []}
        ],
        prior=prior,
    )


SUM = ("c5", "sum")
TOP = ("c9", "max")
ROWS = ("t1", "count")
EAST = ("c3", "eq", "East")


def compile_case(ctx, frag, measures, filters=(), **kwargs):
    raw = candidate(
        ctx, filters=filters, measures=[{"ref": k, "aggregate": op} for k, op in measures], **kwargs
    )
    verified = validated_plan(raw, ctx, frag)
    return verified[2], compile_query(*verified).query


class OperatorNames(TestCase):
    def test_syntax_cannot_supply_unrequested_members(self):
        for literal, query, offered, filters, groups in [
            ("IN", "Sum duration in East", [SUM], [EAST], []),
            ("From", "Sum duration from East", [SUM], [EAST], []),
            ("and", "Sum hours and maximum score", [SUM, TOP], [], []),
            ("plus", "Count claims plus sum duration", [ROWS, SUM], [], []),
            ("Total", "Total hours by department", [SUM], [], ["c3"]),
            ("BY", "Sum duration by division", [SUM], [], ["c3"]),
            ("Number", "Number of claims", [ROWS], [], []),
            ("Count", "Count claims", [ROWS], [], []),
            ("Please", "Count claims please", [ROWS], [], []),
            ("Only", "Sum hours in East only", [SUM], [EAST], []),
            ("AND", "कुल घंटे और अधिकतम score", [SUM, TOP], [], []),
            ("और", "कुल घंटे और अधिकतम score", [SUM, TOP], [], []),
        ]:
            for alias in (True, False):
                with self.subTest(name=literal, question=query, alias=alias):
                    ctx, frag = labelled(literal, query, alias=alias)
                    self.assertFalse(any(value.column == "c7" for value in ctx.values))
                    _, out = compile_case(ctx, frag, offered, filters, groups=groups)
                    self.assertNotIn("X09", out.args.values())

    def test_operator_can_still_be_named_explicitly(self):
        for literal in ("IN", "Total", "OR", "AND", "Plus", "By"):
            for alias in (True, False):
                for pattern in (
                    'Sum hours where agency = "{}"',
                    'Sum hours in agency "{}"',
                    'Sum duration where partner is "{}"',
                ):
                    with self.subTest(name=literal, alias=alias, pattern=pattern):
                        ctx, frag = labelled(literal, pattern.format(literal), alias=alias)
                        word = "Registered" if alias else literal
                        _, out = compile_case(ctx, frag, [SUM], [("c7", "eq", word)])
                        self.assertIn("X09", out.args.values())
                        self.assertNotIn("X09", out.sql)
                        for filters in ([], [("c7", "ne", word)]):
                            with self.assertRaises(Clarify):
                                compile_case(ctx, frag, [SUM], filters)

    def test_carrying_the_value_is_not_evidence_of_another_predicate(self):
        base, frag = labelled("IN", 'Sum duration for agency "IN"')
        plan, _ = compile_case(base, frag, [SUM], [("c7", "eq", "IN")])
        saved = {"state": frag.checkpoint(plan)}
        keep = deepcopy(saved)
        ctx, now = labelled("IN", "New analysis. Sum duration in East", prior=saved)
        self.assertTrue(any(v.column == "c7" and v.label == "IN" for v in ctx.values))
        _, out = compile_case(ctx, now, [SUM], [EAST])
        self.assertNotIn("X09", out.args.values())
        with self.assertRaises(Clarify):
            compile_case(ctx, now, [SUM], [EAST, ("c7", "eq", "IN")])
        self.assertEqual(keep, saved)

    def test_operator_named_value_does_not_capture_preposition_in_follow_up(self):
        base, fragment = labelled("IN", 'Sum duration for agency "IN"')
        accepted, _ = compile_case(base, fragment, [SUM], [("c7", "eq", "IN")])
        saved = {"state": fragment.checkpoint(accepted)}

        # The lower-case preposition shares the old approved value's spelling.
        # Only the explicit division operand is added; the prior agency filter
        # remains independently bound in the accepted checkpoint.
        ctx, current = labelled("IN", "Only East in the division", prior=saved)
        raw = candidate(ctx, filters=[EAST], measure=SUM, follow_up=True)
        _, _, follow_up = validated_plan(raw, ctx, current)
        query = compile_query(ctx, current, follow_up).query
        self.assertEqual(
            {(item.column, item.op, ctx.refs()[item.value].label) for item in follow_up.filters},
            {("c7", "eq", "IN"), ("c3", "eq", "East")},
        )
        self.assertIn('t1."agency"', query.sql)
        self.assertIn('t1."division"', query.sql)

    def test_revoked_member_is_not_restored_from_an_accepted_checkpoint(self):
        base, fragment = labelled("IN", 'Count claims for agency "IN"')
        accepted, _ = compile_case(base, fragment, [ROWS], [("c7", "eq", "IN")])
        saved = {"state": fragment.checkpoint(accepted)}

        with self.assertRaisesRegex(PermissionError, "stale_or_unavailable"):
            prepare(
                "Only East",
                member=[{"name": "New member", "value": "N1", "aliases": []}],
                prior=saved,
            )

    def test_explicit_or_does_not_disable_other_boolean_guards(self):
        for text in (
            'Sum duration for agency "OR" or East',
            'Sum duration or maximum score where agency is "OR"',
        ):
            ctx, frag = labelled("OR", text)
            with self.assertRaises(Clarify):
                compile_case(ctx, frag, [SUM], [("c7", "eq", "OR")])

    def test_prose_and_unresolved_selections_are_not_operands(self):
        for word, question in [
            ("On", "Count claims on the status board"),
            ("IN", "Count claims in IN"),
            ("IN", "Count claims for agency in East"),
            ("IN", "Count claims where partner is in East"),
            ("Only", "Count claims where partner is only East"),
            ("Not", "Count claims where partner is not East"),
            ("Total", "Count claims for Total"),
            ("Year", "Count claims for Year"),
            ("OR", "Count claims where agency is OR East"),
            ("or", "Count claims where agency is or"),
            ("AND", "Count claims for partner and"),
            ("Top", "Count claims at Top with East"),
            ("Total", "Count claims excluding East and Total"),
        ]:
            with self.subTest(label=word, query=question):
                ctx, frag = labelled(word, question)
                east = [EAST] if "East" in question else []
                options = [[], east]
                if any(v.column == "c7" for v in ctx.values):
                    options.extend(
                        [
                            [("c7", "eq", word)],
                            [("c7", "eq", word), *east],
                            [("c7", "ne", word), *((k, "ne", v) for k, _, v in east)],
                        ]
                    )
                for variant in options:
                    with self.subTest(filters=variant), self.assertRaises(Clarify):
                        compile_case(ctx, frag, [ROWS], variant)

    def test_disambiguate_two_uses_of_one_word(self):
        for word, q in [
            ("IN", 'Sum hours in East for agency "IN"'),
            ("IN", "Sum hours in East where agency = IN"),
            ("IN", "Sum hours where agency equals IN and division is East"),
            ("AND", 'Sum hours for agency "AND" and East'),
            ("Total", 'Total hours for agency "Total" in East'),
            ("में", 'कुल घंटे agency "में" और East में'),
        ]:
            with self.subTest(word=word, q=q):
                ctx, frag = labelled(word, q)
                _, out = compile_case(ctx, frag, [SUM], [("c7", "eq", word), EAST])
                self.assertIn("X09", out.args.values())
                self.assertIn("East", out.args.values())
                with self.assertRaises(Clarify):
                    compile_case(ctx, frag, [SUM], [EAST])

    def test_fuzzy_operator_and_unquoted_postings(self):
        from apps.interactive.catalogue import member_hints

        for word in ("Total", "Sum", "Count", "IN", "By", "OR", "AND", "में", "और", "Top", "Median"):
            with self.subTest(word=word):
                self.assertIn(word.casefold(), member_hints(f'Count claims where agency is "{word}"'))
                self.assertNotIn(word.casefold(), member_hints(f"{word} hours"))
        ctx, _ = labelled("Totla", "Count claims with total hours")
        self.assertFalse(any(v.column == "c7" for v in ctx.values))
