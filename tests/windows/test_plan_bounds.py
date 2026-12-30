"""Independent plan contrasts. Overlapping aliases, scoped operands and durable prior filters."""
from copy import deepcopy
from unittest import TestCase

from deploy.windows import dynamic_plan as plan, fixture, plan_constraints as rules
from tests.windows import test_plan_fields as fields
from tests.windows.test_plan_fields import fragment, measure, predicate, query
from tests.windows.test_plan_edits import previous, delta


def overlap(question):
    ctx = fragment(question)
    ctx["values"].extend([dict(id="v5", label="13", column="c2"),
                          dict(id="v6", label="Kite", column="c4")])
    return ctx


class BoundValues(TestCase):
    verify = fields.Contrasts.verify
    hold = fields.Contrasts.hold

    def test_equality_and_threshold_bind_to_the_named_column_instead_of_alias_order(self):
        for field, symbol, col, op, alias, other, alt in (
                ("batch size", ">=", "c8", "ge", "v4", "c2", "v5"),
                ("transit hours", "is below", "c2", "lt", "v5", "c8", "v4"),
                ("batch size", "is at most", "c8", "le", "v4", "c2", "v5")):
            ctx = overlap(f"Minimum transit hours where {field} {symbol} 13")
            correct = query(measure("c2", "min"), edit="add", filters=[predicate(col, op, alias)])
            self.verify(ctx, correct, dict(filters=[predicate(other, op, alt)]),
                        dict(filters=[predicate(col, "eq", alias)]))
        for field, col, alias, other, alt in (("area", "c4", "v6", "c3", "v3"),
                                              ("vehicle", "c3", "v3", "c4", "v6")):
            ctx = overlap(f"Total batch size where {field} is not Kite")
            correct = query(measure("c8", "sum"), edit="add", filters=[predicate(col, "ne", alias)])
            self.verify(ctx, correct, dict(filters=[predicate(other, "ne", alt)]),
                        dict(filters=[predicate(col, "eq", alias)]))

    def test_two_independent_operands_can_share_text(self):
        ctx = overlap("Maximum transit hours where batch size <= 13 and transit hours > 13")
        required = [predicate("c8", "le", "v4"), predicate("c2", "gt", "v5")]
        right = query(measure("c2", "max"), edit="add", filters=required)
        self.verify(ctx, right, dict(filters=required[:1]), dict(filters=required[1:]),
                    dict(filters=[predicate("c2", "le", "v5"), predicate("c8", "gt", "v4")]))

    def test_missing_or_still_ambiguous_binding_cannot_fall_back_to_another_column(self):
        self.hold(overlap("Count rows for Kite"))
        self.hold(overlap("Minimum batch size where area is Nimbus"))
        self.hold(overlap("Average transit hours where vehicle = Valley"))
        ctx = overlap("Average transit hours when area = Kite")
        ctx["values"].append(dict(id="v7", label="Kite", column="c4"))
        self.hold(ctx)
        # A projection without filter authority cannot be narrowed even by an exact value.
        ctx = overlap("Count rows for Nimbus")
        ctx["capabilities"].remove("filter")
        self.hold(ctx)

    def test_add_exclusion_preserves_earlier_exclusion_on_the_same_field(self):
        state = previous()
        state["filters"].append(predicate("c3", "ne", "v1"))
        ctx = fragment("Also exclude Kite", prior=state)
        original = deepcopy(ctx["state"])
        correct = delta(edit="add", filters=[predicate("c3", "ne", "v3")])
        self.verify(ctx, correct, dict(edit="replace"), dict(edit="clear", filters=[]))
        self.assertEqual(ctx["state"], original)
        self.hold(fragment("Also include Nimbus", prior=state))
        self.hold(fragment("Keep the same filters but only include Nimbus", prior=state))

    def test_effective_prior_and_new_constraints_must_be_consistent_and_bounded(self):
        state = previous()
        state["filters"] += [predicate("c3", "eq", "v1")]
        ctx = fragment("Keep the same filters.", prior=state)
        wrong = delta(edit="add", filters=[predicate("c3", "ne", "v1")])
        with self.assertRaisesRegex(fixture.Rejected, "invalid_plan_edit"):
            plan.validate(wrong, plan.Scope(ctx))
        ctx["state"]["filters"] = [predicate("c3", "ne", "v" + str(i)) for i in range(5, 11)]
        ctx["values"].extend(dict(id=f"v{i}", column="c3", label=f"Asset {i}") for i in range(5, 11))
        with self.assertRaisesRegex(fixture.Rejected, "invalid_plan_edit"):
            plan.validate(wrong, plan.Scope(ctx))
        self.assertEqual(plan.validate(delta(), plan.Scope(ctx)), delta())

    def test_explicit_replacement_only_changes_the_named_attribute(self):
        state = previous()
        state["filters"].append(predicate("c3", "eq", "v1"))
        ctx = fragment("Use Kite instead of Nimbus", prior=state)
        new = predicate("c3", "eq", "v3")
        correct = delta(edit="replace", filters=[new])
        self.verify(ctx, correct, dict(edit="add"),
                    dict(filters=[new, predicate("c4", "ne", "v2")]))
        self.assertEqual(ctx["state"], state)

class Counts(TestCase):
    verify = fields.Contrasts.verify
    hold = fields.Contrasts.hold

    def test_descriptive_count_explicit_target_and_table_row_count_are_distinct(self):
        for question, target, op in (("Count(*)", "t1", "count"),
                                     ("Count records by area", "t1", "count"),
                                     ("Count vehicle", "c3", "count"),
                                     ("Count(vehicle)", "c3", "count"),
                                     ("How many distinct vehicle values by area?", "c3", "count_distinct"),
                                     ("Count vehicle when area is Valley", "c3", "count")):
            ctx = fragment(question)
            fields_ = ["c4"] if "by area" in question else []
            restrictions = {"edit": "add", "filters": [predicate("c4", "eq", "v2")]} if "Valley" in question else {}
            right = query(measure(target, op), dimensions=fields_, **restrictions)
            with self.subTest(target=target, aggregate=op):
                wrong = measure("c3" if target == "t1" else "t1", "count")
                self.verify(ctx, right, dict(measures=[wrong]), dict(calculation="nulls"))
        # A non-additive count of a described entity is still a count.
        ctx = fragment("Total number of vehicle values")
        self.verify(ctx, query(measure("c3", "count")), dict(measures=[measure("t1", "count")]))

    def test_missing_and_present_are_scoped_even_with_extra_operands(self):
        for question in ("Count rows where vehicle is missing and area is present",
                         "Count rows with missing vehicle and populated area",
                         "Count records with vehicle not present and area not missing"):
            ctx = fragment(question)
            conditions = [predicate("c3", "is_null"), predicate("c4", "not_null")]
            right = query(measure("t1", "count"), edit="add", filters=conditions)
            self.verify(ctx, right, dict(measures=[measure("c3", "count")]),
                        dict(filters=conditions[:1]), dict(filters=conditions[1:]),
                        dict(filters=[predicate("c3", "not_null"), predicate("c4", "is_null")]))
        ctx = fragment("Count records where vehicle is null and area is Valley")
        conditions = [predicate("c4", "eq", "v2"), predicate("c3", "is_null")]
        right = query(measure("t1", "count"), edit="add", filters=conditions)
        self.verify(ctx, right, dict(filters=conditions[:1]), dict(filters=conditions[1:]))

    def test_empty_and_explicit_unknown_are_values_not_database_nulls(self):
        for label in ("empty", "blank", "Unknown"):
            ctx = fragment(f"Count rows where vehicle is {label}")
            ctx["values"][0]["label"] = label
            right = query(measure("t1", "count"), edit="add", filters=[predicate("c3", "eq", "v1")])
            self.verify(ctx, right, dict(filters=[predicate("c3", "is_null")]),
                        dict(measures=[measure("c3", "count")]))
        self.hold(fragment("Count records where vehicle is blank"))
        self.hold(fragment("Count empty vehicle values"))
        self.hold(fragment("Count rows where vehicle is missing or area is null"))

    def test_an_unknown_or_unauthorized_target_cannot_be_silently_swapped(self):
        for change in ("remove_filter", "remove_capability", "no_distinct", "absent_attribute"):
            ctx = fragment("Count rows where vehicle is missing")
            if change == "remove_filter":
                ctx["columns"][2]["roles"].remove("filter")
                ctx["values"] = []
            elif change == "remove_capability":
                ctx["capabilities"].remove("filter")
            elif change == "no_distinct":
                ctx["question"] = "Count distinct vehicle"
                ctx["columns"][2]["aggregates"].remove("count_distinct")
            else:
                ctx["question"] = "Count rows where voltage is null"
            with self.subTest(control=change):
                self.hold(ctx)

    def test_multiple_null_tests_with_same_target_are_contradictory(self):
        self.hold(fragment("Count rows where vehicle is missing and vehicle is present"))
        # Null conditions on one field do not silently move a direct count to another.
        ctx = fragment("Count vehicle where area is missing")
        right = query(measure("c3", "count"), edit="add", filters=[predicate("c4", "is_null")])
        self.verify(ctx, right, dict(measures=[measure("t1", "count")]),
                    dict(filters=[predicate("c3", "is_null")]))


class DecodingWitness(TestCase):
    def test_original_cases_have_a_reachable_and_equivalent_response(self):
        try:
            from jsonschema import Draft202012Validator
        except ImportError:
            self.skipTest("JSON Schema in the approved offline image")
        from tests.windows import enterprise_cases as original, enterprise_eval as ev

        for row in original.corpus():
            with self.subTest(family=row.family, language=row.language):
                ctx = plan.parse(row.request)
                validator = Draft202012Validator(plan.grammar(ctx))
                expected, prior = row.reference, ctx["state"]
                decoded = dict(expected)
                # v3 omits inherited fields on a delta. Allow only exact repetitions of
                # the accepted state to be omitted. The original reference never changes.
                if not validator.is_valid(decoded) and prior and expected["follow_up"]:
                    for key in ("measures", "dimensions"):
                        if decoded[key] == prior[key]:
                            decoded[key] = []
                            if validator.is_valid(decoded):
                                break
                self.assertTrue(validator.is_valid(decoded))
                plan.validate(decoded, plan.Scope(ctx))
                self.assertTrue(ev.score(row, decoded)["correct"])


class PeriodSemantics(TestCase):
    verify = fields.Contrasts.verify
    hold = fields.Contrasts.hold

    def test_named_subperiods_never_silently_expand_to_a_year(self):
        for qualifier, begin, end in (("Q3 2032", "2032-07-01", "2032-10-01"),
                                      ("2032 quarter 4", "2032-10-01", "2033-01-01"),
                                      ("February 2032", "2032-02-01", "2032-03-01"),
                                      ("2032-02", "2032-02-01", "2032-03-01"),
                                      ("2032-02-29", "2032-02-29", "2032-03-01"),
                                      ("फरवरी २०३२", "2032-02-01", "2032-03-01")):
            ctx = fragment(f"Mean transit hours for {qualifier} by area")
            right = query(measure("c2", "avg"), dimensions=["c4"], date="c1", start=begin, end_exclusive=end)
            self.verify(ctx, right, dict(start="2032-01-01", end_exclusive="2033-01-01"),
                        dict(grain="quarter"), dict(start="", end_exclusive="", date=""))
        for invalid in ("2031-02-29", "quarter 5 of 2032", "2032-13", "2032 in March and April"):
            self.hold(fragment(f"Average batch size for {invalid}"))

    def test_reference_and_rolling_days_use_the_supplied_clock(self):
        for phrase, start, end in (("today", "2032-02-29", "2032-03-01"),
                                   ("yesterday", "2032-02-28", "2032-02-29"),
                                   ("this week", "2032-02-23", "2032-03-01"),
                                   ("last week", "2032-02-16", "2032-02-23"),
                                   ("last 3 days", "2032-02-27", "2032-03-01"),
                                   ("quarter to date", "2032-01-01", "2032-03-01")):
            ctx = fragment("Total batch size " + phrase)
            result = query(measure("c8", "sum"), date="c1", start=start, end_exclusive=end)
            self.verify(ctx, result, dict(end_exclusive="2032-03-02"), dict(grain="day"))

    def test_inclusive_and_exclusive_ends_and_period_comparisons(self):
        for label, start, end, relation in (
                ("from 2032-02-01 through 2032-02-29", "2032-02-01", "2032-03-01", "none"),
                ("from 2032-02-01 to before 2032-02-29", "2032-02-01", "2032-02-29", "none"),
                ("between 2030 and 2032", "2030-01-01", "2033-01-01", "none"),
                ("in Q3 2032 vs Q2 2032", "2032-07-01", "2032-10-01", "prior_period"),
                ("in Feb 2032 vs Feb 2031", "2032-02-01", "2032-03-01", "prior_year")):
            ctx = fragment("Average batch size " + label)
            right = query(measure("c8", "avg"), date="c1", start=start, end_exclusive=end,
                          comparison=relation)
            self.verify(ctx, right, dict(end_exclusive="2033-12-31"),
                        dict(comparison="none" if relation != "none" else "prior_year"))
        self.hold(fragment("Count records from 2032-07-12 through 2031-01-01"))
        self.hold(fragment("Compare average batch size for Q4 2031 versus Q1 2031"))

    def test_relative_comparison_preserves_the_accepted_period(self):
        for unit, since in (("quarter", "2031-10-01"), ("month", "2031-12-01")):
            old = previous() | {"start": since, "end_exclusive": "2032-01-01"}
            ctx = fragment(f"Compare it with the previous {unit}", prior=old)
            right = delta(date="c1", start=since, end_exclusive="2032-01-01", comparison="prior_period")
            self.verify(ctx, right, dict(comparison="prior_year"),
                        dict(start="2032-01-01", end_exclusive="2032-04-01"))

    def test_ambiguous_calendar_field_cannot_be_chosen_by_position(self):
        ctx = fragment("Count rows in 2031")
        ctx["columns"].append(dict(ctx["columns"][0], id="c9", name="received"))
        self.hold(ctx)
        ctx["question"] = "Count rows received in 2031"
        right = query(measure("t1", "count"), date="c9", start="2031-01-01", end_exclusive="2032-01-01")
        self.verify(ctx, right, dict(date="c1"))

    def test_calendar_and_numeric_mentions_remain_separate(self):
        ctx = overlap("Maximum transit hours by vehicle in Q4 2032 above 13")
        self.hold(ctx)
        ctx["question"] = "Minimum batch size in Q4 2032 where batch size is at least 2032"
        ctx["values"][3]["label"] = "2032"
        right = query(measure("c8", "min"), date="c1", start="2032-10-01", end_exclusive="2033-01-01",
                      edit="add", filters=[predicate("c8", "ge", "v4")])
        self.verify(ctx, right, dict(filters=[], edit="inherit"), dict(start="2032-01-01"))


class BindingQuality(TestCase):
    verify = fields.Contrasts.verify
    hold = fields.Contrasts.hold

    def test_numeric_interval_coexists_with_year_and_another_exclusion(self):
        for span in ("between 13 and 42", "from 13 to 42", "from 13 through 42"):
            ctx = overlap("Average transit hours for 2032 where batch size " + span + " excluding Nimbus")
            ctx["values"].extend([dict(id="v7", column="c8", label="42"), dict(id="v8", column="c2", label="42")])
            expected = [predicate("c8", "ge", "v4"), predicate("c8", "le", "v7"), predicate("c3", "ne", "v1")]
            right = query(measure("c2", "avg"), edit="add", filters=expected,
                          date="c1", start="2032-01-01", end_exclusive="2033-01-01")
            self.verify(ctx, right, dict(filters=expected[1:]), dict(filters=expected[:2]),
                        dict(filters=[predicate("c2", "ge", "v5"), *expected[1:]]),
                        dict(filters=[predicate("c8", "gt", "v4"), *expected[1:]]),
                        dict(start="", end_exclusive="", date=""))
        ctx = fragment("Maximum transit hours where batch size between 13 and 42")
        self.hold(ctx)
        ctx["values"].append(dict(id="v5", column="c8", label="42"))
        ctx["question"] = "Maximum transit hours where batch size not between 13 and 42"
        self.hold(ctx)

    def test_inflected_exact_labels_do_not_guess_values_or_override_literal_ones(self):
        ctx = fragment("Top 2 agencies by sum of batch size")
        ctx["tables"][1]["name"] = "d.agency"
        result = query(measure("c8", "sum"), dimensions=["c7"], links=["j1"], rank="top", limit=2, order="desc")
        self.verify(ctx, result, dict(dimensions=["c4"], links=[]), dict(start="2031-01-01",
                    end_exclusive="2032-01-01", date="c1"))
        ctx["question"] = "Minimum transit hours by vehicles"
        right = query(measure("c2", "min"), dimensions=["c3"])
        self.verify(ctx, right, dict(dimensions=["c4"]), dict(dimensions=["c3","c4"]))
        ctx["columns"][3]["name"] = "vehicles"
        self.verify(ctx, right | {"dimensions": ["c4"]}, dict(dimensions=["c3"]))
        self.assertFalse(rules.inspect(plan.Scope(fragment("Mean transit hours for Kites"))).required)

    def test_group_followed_by_operation_is_not_an_additional_measure_or_silent_condition(self):
        for question in ("By vehicle average batch size", "By vehicle, show average batch sizes"):
            ctx = fragment(question)
            right = query(measure("c8", "avg"), dimensions=["c3"])
            self.verify(ctx, right, dict(measures=[measure("c8", "sum")]),
                        dict(measures=[measure("c2", "avg")]), dict(calculation="duplicates"))
        ctx = fragment("Average transit hours and batch size above 13")
        evidence = rules.inspect(plan.Scope(ctx))
        self.assertEqual(evidence.measures, (("c2", "avg"),))
        self.assertEqual(evidence.required, (("c8", "gt", "v4"),))

    def test_ranking_only_followup_changes_no_other_request_attributes(self):
        for question in ("Now limit it to the top 3", "Only the top three", "Show the 3 highest"):
            ctx = fragment(question, prior=previous())
            right = delta(rank="top", limit=3, order="desc")
            self.verify(ctx, right, dict(measures=[measure("c2", "avg")]), dict(edit="clear"),
                        dict(dimensions=["c3"]), dict(rank="bottom", order="asc"),
                        dict(date="c1", start="2031-01-01", end_exclusive="2032-01-01"))
        self.hold(fragment("Top three and bottom two by sum of batch size"))
        self.hold(fragment("Top 0 carriers by batch size"))
        self.hold(fragment("Top 4.5 carriers by batch size"))

    def test_restricted_identifier_and_ungranted_operations_cannot_reappear_in_decoder(self):
        ctx = fragment("Mean transit hours by area")
        ctx["capabilities"].remove("group")
        self.hold(ctx)
        ctx = fragment("Minimum batch size by area")
        ctx["columns"][7]["aggregates"].remove("min")
        self.hold(ctx)
        ctx = fragment("Count rows at each carrier")
        ctx["capabilities"].remove("join")
        # No fact claim here. A standalone count on the dimension itself is still permitted.
        self.assertTrue(all(s["links"] == {"const": []} for s in plan.query_shapes(plan.Scope(ctx))))


class RankedChange(TestCase):
    verify = fields.Contrasts.verify
    hold = fields.Contrasts.hold

    def test_implicit_leader_has_limit_one_and_respects_the_change_operand(self):
        for ask, operation, relation in (
                ("Which carrier had the highest growth in certified cycle in 2032 vs 2031?",
                 "growth", "prior_year"),
                ("Which carrier recorded the biggest percentage decline in certified cycle in 2032 vs 2031?",
                 "decline", "percent_change"),
                ("Which carrier had the greatest percentage increase in certified cycle in 2032 vs 2031?",
                 "growth", "percent_change")):
            ctx = fragment(ask)
            right = query(measure("m1", "metric"), dimensions=["c7"], links=["j1"], comparison=relation,
                          date="c1", start="2032-01-01", end_exclusive="2033-01-01", calculation=operation,
                          rank="top", limit=1, order="desc")
            self.verify(ctx, right, dict(calculation="none"), dict(rank="none", limit=0),
                        dict(limit=2), dict(calculation="decline" if operation == "growth" else "growth"),
                        dict(measures=[measure("c2", "avg")]), dict(comparison="none"))

    def test_threshold_words_are_not_ranks_or_additional_limits(self):
        for words, op in (("at least", "ge"), ("at most", "le")):
            ctx = fragment(f"Top 4 vehicles by sum of batch size where batch size is {words} 13")
            row = query(measure("c8", "sum"), rank="top", order="desc", limit=4, dimensions=["c3"],
                        edit="add", filters=[predicate("c8", op, "v4")])
            self.verify(ctx, row, dict(limit=13), dict(rank="bottom", order="asc"))
            ctx["question"] = f"Maximum transit hours where batch size is {words} 13"
            self.assertIsNone(rules.inspect(plan.Scope(ctx)).ranking)
            ctx["question"] = f"Batch size {words} 13 highest amounts"
            self.assertIsNone(rules.inspect(plan.Scope(ctx)).ranking)

    def test_multilingual_limits_and_implicit_directions(self):
        for ask, side, n in (("Top teen vehicles by average batch size", "top", 3),
                             ("शीर्ष चार vehicle का औसत batch size", "top", 4),
                             ("Bottom दो vehicles by sum of batch size", "bottom", 2),
                             ("Which vehicle has the shortest average transit hours?", "bottom", 1),
                             ("Which vehicle has the most certified cycle?", "top", 1),
                             ("Show the biggest twelve carriers by certified cycle", "top", 12)):
            ctx = fragment(ask)
            evidence = rules.inspect(plan.Scope(ctx))
            self.assertFalse(evidence.blocked)
            self.assertEqual(evidence.ranking, (side, n))
            self.assertTrue(evidence.grouped)
        self.assertIsNone(rules.inspect(plan.Scope(fragment("Maximum transit hours by area"))).ranking)

    def test_remove_the_previous_leader_does_not_rerank_or_clear_history(self):
        prior = previous() | dict(rank="top", order="desc", limit=6)
        ctx = fragment("Exclude the highest from that result", prior=prior)
        right = delta(edit="exclude_first")
        self.verify(ctx, right, dict(edit="clear"), dict(edit="inherit"), dict(rank="top", limit=1),
                    dict(edit="add", filters=[predicate("c3", "ne", "v1")]))
        self.hold(fragment("Exclude the lowest from that result", prior=prior))
        self.hold(fragment("Exclude the top 3 from that result", prior=prior))
        self.hold(fragment("Remove the highest", prior=previous()))

    def test_projection_cannot_suggest_an_unavailable_change_operation(self):
        ctx = fragment("Which carrier saw the largest growth in certified cycle in 2032 vs 2031?")
        ctx["capabilities"].remove("growth")
        self.hold(ctx)
        self.hold(fragment("Which carrier had the largest growth and decline in certified cycle in 2032 vs 2031?"))
        # Removing an unrelated value is a predicate, never exclusion of a ranked row.
        ctx = fragment("Top 3 carriers by mean transit hours excluding Nimbus")
        right = query(measure("c2", "avg"), dimensions=["c7"], links=["j1"], filters=[predicate("c3","ne","v1")],
                      edit="add", rank="top", order="desc", limit=3)
        self.verify(ctx, right, dict(edit="exclude_first", filters=[]), dict(limit=1))


class AmbiguousTime(TestCase):
    verify = fields.Contrasts.verify
    hold = fields.Contrasts.hold

    def test_relative_calendar_evidence_cannot_drop_one_side(self):
        for term in ("today and yesterday", "yesterday and last week", "today and in 2031",
                     "last week or the current month", "year to date and today"):
            self.hold(fragment("Average batch size " + term))

    def test_a_duration_or_domain_label_does_not_select_a_reporting_period(self):
        for label in ("financial exposure", "transit hours"):
            ctx = fragment("Average " + label + " by vehicle")
            ctx["columns"][1]["name"] = label
            self.verify(ctx, query(measure("c2", "avg"), dimensions=["c3"]),
                        dict(date="c1", start="2032-02-01", end_exclusive="2032-03-01"))
        self.hold(fragment("Average batch size for fiscal year 2032"))

    def test_without_prior_membership_there_is_nothing_to_retain(self):
        ctx = fragment("Show the same members", prior=previous())
        self.hold(ctx)
        no_rank = fragment("Keep the same filters", prior=previous())
        with self.assertRaises(fixture.Rejected):
            plan.validate(delta(rank="same"), plan.Scope(no_rank))


class OffsetReview(TestCase):
    verify = fields.Contrasts.verify
    hold = fields.Contrasts.hold

    def test_followup_offsets_move_both_boundaries_relative_to_the_accepted_interval(self):
        # An independent synthetic source, with a date far from the injected clock.
        old = previous() | dict(start="2019-01-01", end_exclusive="2020-01-01")
        old["filters"].append(predicate("c3", "ne", "v1"))
        for shift, start, end in (("Advance by one year", "2020-01-01", "2021-01-01"),
                                  ("Two years ahead", "2021-01-01", "2022-01-01"),
                                  ("Move that period back a quarter", "2018-10-01", "2019-10-01"),
                                  ("A month earlier", "2018-12-01", "2019-12-01"),
                                  ("3 weeks later", "2019-01-22", "2020-01-22"),
                                  ("एक साल आगे", "2020-01-01", "2021-01-01"),
                                  ("do saal pehle", "2017-01-01", "2018-01-01")):
            ctx = fragment(shift, prior=old)
            right = delta(date="c1", start=start, end_exclusive=end)
            with self.subTest(first=start):
                self.verify(ctx, right, dict(start=old["start"], end_exclusive=old["end_exclusive"]),
                            dict(start="2027-07-01"), dict(end_exclusive="2032-02-29"),
                            dict(edit="clear"), dict(filters=[old["filters"][0]], edit="replace"),
                            dict(measures=[measure("c8","max")]), dict(dimensions=["c3"]))
            self.assertEqual(old, ctx["state"])

    def test_offset_without_a_single_unambiguous_anchor_must_clarify(self):
        self.hold(fragment("Two months later"))
        self.hold(fragment("One year later", prior=previous() | dict(start="",end_exclusive="")))
        for evidence in ("Two years back and one month later", "Two months later in 2030", "0 months earlier"):
            self.hold(fragment(evidence, prior=previous()))
        # Clamping both endpoints to the same day would erase the requested interval.
        self.hold(fragment("A month later", prior=previous() | dict(start="2031-01-30",
                                                                  end_exclusive="2031-01-31")))

    def test_ordinal_and_cardinality_are_not_interchangeable(self):
        for wording in ("second highest", "3rd lowest", "fourth-largest", "second place",
                        "ranked second", "fifth best", "दूसरा सबसे अधिक", "doosra highest"):
            with self.subTest(order=wording):
                self.hold(fragment(f"Which vehicle had the {wording} batch size?"))
        ctx = fragment("Which 3 vehicles have the highest average batch size?")
        right = query(measure("c8","avg"), dimensions=["c3"], rank="top", limit=3, order="desc")
        self.verify(ctx, right, dict(limit=1), dict(limit=2))
