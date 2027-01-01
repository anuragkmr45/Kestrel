"""Verify that missing, empty and absent references never silently change a count."""

from unittest import TestCase

from apps.interactive.planning import validated_plan
from apps.interactive.query import Clarify
from tests.contract.test_measures_and_values import check_many
from tests.contract.test_obligations import candidate, prepare, run_query, validate

ROWS = "t1", "count"
ABSENT = [("c7", "is_null", "")]
PRESENT = [("c7", "not_null", "")]
EMPTY = [("c7", "eq", "Empty text")]
FILLED = [("c7", "ne", "Empty text")]


class PresenceTests(TestCase):
    def check_presence(self, phrase, expected):
        question = "Count claims " + phrase
        run_query(question, measure=ROWS, filters=expected)
        for other in ([], ABSENT, PRESENT, [("c3", "is_null", "")], [("c3", "not_null", "")]):
            if other != expected:
                with self.subTest(phrase=phrase, other=other), self.assertRaises(Clarify):
                    validate(question, measure=ROWS, filters=other)

    def test_explicit_presence_and_inverted_meanings(self):
        for phrase, filters in (
            ("where agency has no value", ABSENT),
            ("where agency has a value", PRESENT),
            ("where agency has not been recorded", ABSENT),
            ("where agency is not recorded", ABSENT),
            ("excluding non-null agency", ABSENT),
            ("without missing agency", PRESENT),
            ("where agency is not non-null", ABSENT),
            ("where agency missing nahi hai", PRESENT),
            ("where agency null nahin hai", PRESENT),
            ("जहां agency गायब नहीं है", PRESENT),
            ("जहां agency उपलब्ध नहीं है", ABSENT),
            ("जहां agency दर्ज नहीं है", ABSENT),
            ("where agency is not populated", ABSENT),
        ):
            with self.subTest(phrase=phrase):
                self.check_presence(phrase, filters)

    def test_unknown_presence_or_entity_does_not_authorize_all_rows(self):
        for tail in (
            "with no audit",
            "with no match for agency",
            "that lack agency",
            "lacking an agency",
            "where agency was not set",
            "with no related agency",
            "with null agency link",
            "with no successful agency match",
            "missing the agency link",
            "with missing agency code",
            "with no matching record for agency",
            "that are not assigned to an agency",
            "with no agency",
            "with a duration",
            "with no duration",
            "with an agency",
            "having no agency",
            "with no corresponding agency",
            "with no known agency",
            "with no assigned agency",
            "for no partner",
            "that do not have an agency",
            "where agency has no assigned value",
            "where agency has no entry",
            "without a matching agency",
            "with missing agency link",
            "with missing agency record",
            "where agency has no match",
            "where agency is a missing reference",
            "where agency is absent or blank",
            "where agency exists",
            "where agency does not exist",
            "where agency is neither null nor blank",
        ):
            for choice in ([], ABSENT, PRESENT):
                with self.subTest(tail=tail, choice=choice), self.assertRaises(Clarify):
                    validate("Count claims " + tail, measure=ROWS, filters=choice)

    def test_empty_strings_require_an_explicit_authorized_value_and_correct_polarity(self):
        for suffix, expected in (
            ("with blank agency", EMPTY),
            ("with non-blank agency", FILLED),
            ("where agency is non-empty", FILLED),
            ("where agency is not blank", FILLED),
            ("where agency khali hai", EMPTY),
            ("where agency khali nahi hai", FILLED),
            ("जहां agency खाली नहीं है", FILLED),
        ):
            text = "Count claims " + suffix
            with self.subTest(suffix=suffix):
                result = run_query(text, measure=ROWS, filters=expected)
                self.assertIn("", result.args.values())
                for alt in ([], ABSENT, PRESENT, EMPTY, FILLED):
                    if alt != expected:
                        with self.assertRaises(Clarify):
                            validate(text, measure=ROWS, filters=alt)
                with self.assertRaises(Clarify):
                    validate(text, member=[], measure=ROWS, filters=ABSENT)

    def test_empty_is_typed_only_on_an_authorized_text_binding(self):
        registered = [{"name": "Vacant", "value": ""}]
        for word in ("empty", "blank", "खाली", "khali"):
            q = "Count claims where agency is " + word
            conditions = [("c7", "eq", "Vacant")]
            with self.subTest(word=word):
                result = run_query(q, member=registered, measure=ROWS, filters=conditions)
                self.assertIn("", result.args.values())
                with self.assertRaises(Clarify):
                    validate(q, member=[], measure=ROWS, filters=ABSENT)
                with self.assertRaises(Clarify):
                    validate(
                        q,
                        member=registered + [{"name": word, "value": "X"}],
                        measure=ROWS,
                        filters=conditions,
                    )

    def test_explicit_non_null_filter_cannot_be_elided_under_grouping(self):
        for operation, label in (("count", ""), ("count_distinct", "distinct ")):
            q = "Count " + label + "agencies by division where agency is not null"
            conditions = {"groups": ["c3"], "conditions": PRESENT}
            self.assertIn("IS NOT NULL", check_many(q, ("c7", operation), **conditions).sql)
            with self.assertRaises(Clarify):
                check_many(q, ("c7", operation), groups=["c3"])
        # The count modifier alone retains groups with zero recorded values.
        stmt = check_many("Count non-null agencies by division", ("c7", "count"), groups=["c3"])
        self.assertNotIn("IS NOT NULL", stmt.sql)
        with self.assertRaises(Clarify):
            check_many("Count agencies where agency is not null", ("c7", "count"))
        check_many("Count agencies where agency is not null", ("c7", "count"), conditions=PRESENT)
        with self.assertRaises(Clarify):
            check_many(
                "Count non-null agencies by division", ("c7", "count"), groups=["c3"], conditions=PRESENT
            )
        check_many("Count claims with a division of East", ROWS, conditions=[("c3", "eq", "East")])
        check_many("Count claims with a score no more than 11", ROWS, conditions=[("c9", "le", "11")])
        check_many("Count claims with a score above 11", ROWS, conditions=[("c9", "gt", "11")])
        check_many(
            "Count claims where agency unknown nahi hai", ROWS, conditions=[("c7", "ne", "Not assigned")]
        )
        with self.assertRaises(Clarify):
            check_many(
                "Count claims where agency unknown nahi hai",
                ROWS,
                conditions=[("c7", "eq", "Not assigned")],
            )

    def test_null_words_inside_a_registered_name_are_not_selections(self):
        ctx, frag = prepare("Sum missing minutes by division")
        frag.columns["c5"]["rules"]["aliases"].append("missing minutes")
        raw = candidate(ctx, measure=("c5", "sum"), groups=["c3"])
        _, _, resolved = validated_plan(raw, ctx, frag)
        self.assertFalse(resolved.filters)
        wrong = candidate(ctx, measure=("c5", "sum"), groups=["c3"], filters=[("c5", "is_null", "")])
        with self.assertRaises(Clarify):
            validated_plan(wrong, ctx, frag)

    def test_presence_request_is_independent_of_a_bound_value(self):
        q = "Count claims where agency has no value and division is East"
        valid = [*ABSENT, ("c3", "eq", "East")]
        check_many(q, ROWS, conditions=valid)
        for wrong in (valid[:1], valid[1:], [*PRESENT, valid[1]]):
            with self.assertRaises(Clarify):
                check_many(q, ROWS, conditions=wrong)

    def test_member_postpositions_and_negated_actions_preserve_polarity(self):
        for fragment in (
            "East के बिना",
            "East ke bina",
            "East के अलावा",
            "East ke alawa",
            "East ko mat shamil karo",
            "East को शामिल मत करो",
            "East को मत लेना",
            "East को नहीं रखना",
            "East nahin lena",
            "East ko rakho nahi",
            "East ko mat gino",
            "East को न गिनें",
            "East ko bahar rakho",
            "East ko chhod do",
            "East को हटा दें",
            "East nahi chahiye",
            "East ko shamil na karo",
            "division East नहीं है",
            "East ko include nahi karna",
        ):
            text = "Count claims " + fragment
            with self.subTest(fragment=fragment):
                check_many(text, ROWS, conditions=[("c3", "ne", "East")])
                for bad in [[], [("c3", "eq", "East")]]:
                    with self.assertRaises(Clarify):
                        check_many(text, ROWS, conditions=bad)
        for phrase in (
            "East ko exclude mat karo",
            "East को मत हटाओ",
            "East ko mat hatana",
            "East को शामिल मत करना और नहीं हटाना",
            "East ko include mat karo aur hatao",
        ):
            for op in ("ne", "eq"):
                with self.subTest(phrase=phrase, op=op), self.assertRaises(Clarify):
                    check_many("Count claims " + phrase, ROWS, conditions=[("c3", op, "East")])

    def test_exclusion_list_ends_at_a_qualified_condition(self):
        for wording, left, right in (
            ("East and exclude Flex", "eq", "ne"),
            ("East, omit Flex", "eq", "ne"),
            ("East aur Flex ko mat lena", "ne", "ne"),
            ("East और Flex को छोड़कर", "ne", "ne"),
            ("East को छोड़कर और Flex भी नहीं", "ne", "ne"),
            ("East ke bina aur tier Flex", "ne", "eq"),
            ("East ke liye aur tier Flex ko chhod kar", "eq", "ne"),
            ("East ko chhodkar aur tier Flex ke liye", "ne", "eq"),
            ("East ko hatao aur Flex ko rakho", "ne", "eq"),
            ("only East and tier Flex ko hatao", "eq", "ne"),
            ("East ko mat lena aur tier Flex bhi nahi", "ne", "ne"),
        ):
            with self.subTest(wording=wording):
                text = "Count claims " + wording
                wanted = [("c3", left, "East"), ("c4", right, "Flex")]
                check_many(text, ROWS, conditions=wanted)
                for first in ("ne", "eq", None):
                    for second in ("ne", "eq", None):
                        if (first, second) == (left, right):
                            continue
                        proposal = [
                            (key, op, label)
                            for key, op, label in (("c3", first, "East"), ("c4", second, "Flex"))
                            if op
                        ]
                        with self.assertRaises(Clarify):
                            check_many(text, ROWS, conditions=proposal)
        check_many(
            "Count claims East aur West ke bina",
            ROWS,
            conditions=[("c3", "ne", "East"), ("c3", "ne", "West")],
        )
        for wording in (
            "East ke bina aur Atlantis",
            "East ko mat lena aur tier",
            "East ke bina aur tier Atlantis",
            "East ko chhodkar aur Saffron ko hatao",
            "East को शामिल मत करना और नहीं हटाना",
            "East ko bilkul mat rakho",
            "East ko nahi hatana",
            "East को नहीं हटाना",
            "East ko chhodna nahi",
        ):
            for op in ("eq", "ne"):
                with self.subTest(wording=wording, op=op), self.assertRaises(Clarify):
                    check_many("Count claims " + wording, ROWS, conditions=[("c3", op, "East")])

    def test_contradictory_postpositions_cannot_establish_a_new_selection(self):
        for phrase in ("East नहीं बल्कि West", "East के अलावा West भी", "East ke bina West"):
            for bad in (
                [],
                [("c3", "ne", "East"), ("c3", "eq", "West")],
                [("c3", "eq", "East"), ("c3", "ne", "West")],
                [("c3", "ne", "East"), ("c3", "ne", "West")],
            ):
                with self.subTest(phrase=phrase, bad=bad), self.assertRaises(Clarify):
                    check_many("Count claims " + phrase, ROWS, conditions=bad)

    def test_rank_elsewhere_does_not_authorize_an_unresolved_presence_clause(self):
        for suffix in ("where agency has no match", "where agency has no assigned value"):
            with self.subTest(suffix=suffix), self.assertRaises(Clarify):
                run_query(
                    "Which division has the highest total duration " + suffix,
                    measure=("c5", "sum"),
                    groups=["c3"],
                    rank="top",
                    limit=1,
                )

    def test_no_postposed_action_can_drop_an_unseen_member(self):
        for text in (
            "Atlantis ke bina",
            "Atlantis ko mat lena.",
            "Atlantis ko mat shamil karo",
            "Atlantis को छोड़कर",
            "Atlantis ke alava",
        ):
            with self.subTest(text=text), self.assertRaises(Clarify):
                check_many("Count claims " + text, ROWS)
