"""Independent synthetic contrasts for authorized, multi-source development planning."""
from copy import deepcopy
from unittest import TestCase

from deploy.windows import dynamic_plan as planner, dynamic_probe as sample, fixture


def fragment(ask, *, prior=None, alternate=False):
    fact, linked, number, season, kind, alias = (
        ("sprays", "parcels", "dispensed_volume", "applied", "nozzle", "area_name")
        if alternate else ("trips", "carriers", "transit_hours", "departed", "vehicle", "carrier_name"))
    tables = [dict(id="t1", name="lab." + fact, kind="view", description=""),
              dict(id="t2", name="ref." + linked, kind="table", description="")]

    def col(n, name, dtype, roles="", operations="", table="t1"):
        return dict(id=f"c{n}", table=table, name=name, type=dtype, unit="", description="",
                    roles=roles.split(), aggregates=operations.split())

    cols = [col(1, season, "date", "date"), col(2, number, "number", "filter", "min max sum avg"),
            col(3, kind, "text", "filter group", "count count_distinct"),
            col(4, "area", "text", "group filter", "count count_distinct"),
            col(5, "ref_no", "integer"), col(6, "ref_no", "integer", table="t2"),
            col(7, alias, "text", "group filter", "count count_distinct", "t2"),
            col(8, "batch_size", "integer", "filter", "min max sum avg count")]
    values = [dict(id=f"v{i}", column=c, label=name) for i, (c, name) in enumerate(
        (("c3", "Nimbus"), ("c4", "Valley"), ("c3", "Kite"), ("c8", "13")), 1)]
    metric = dict(id="m1", table="t1", name="certified_cycle", definition="Reviewed operation",
                  unit="h", date="c1", dimensions=["c3", "c4", "c7"])
    return dict(sample.metadata(), question=ask, today="2032-02-29", tables=tables, columns=cols,
                values=values, metrics=[metric], links=[dict(id="j1", left="c5", right="c6", kind="many_one")],
                state=deepcopy(prior))


def measure(ref, op):
    return {"ref": ref, "aggregate": op}


def query(*measures, **edits):
    return dict(planner.DEFAULTS, source="t1", measures=list(measures)) | edits


def predicate(column, op, value=""):
    return dict(column=column, op=op, value=value)


class Contrasts(TestCase):
    def verify(self, ctx, right, *wrong):
        scope = planner.Scope(ctx)
        self.assertEqual(planner.validate(deepcopy(right), scope), right)
        self.assertTrue(list(planner.query_shapes(scope)))
        for index, mutation in enumerate(wrong):
            with self.subTest(mutation=index), self.assertRaises(fixture.Rejected):
                planner.validate(deepcopy(right | mutation), scope)
        if Draft202012Validator:
            mask = Draft202012Validator(planner.grammar(ctx))
            self.assertTrue(mask.is_valid(right))
            for index, mutation in enumerate(wrong):
                with self.subTest(grammar=index):
                    self.assertFalse(mask.is_valid(right | mutation))

    def hold(self, context):
        scope = planner.Scope(context)
        self.assertFalse(list(planner.query_shapes(scope)))
        planner.validate(planner.DEFAULTS | dict(intent="clarify", reason="ambiguous"), scope)

    def test_projected_public_values_qualify_the_named_field_even_with_quotes(self):
        for field, key, token in (("area", "c4", "v5"), ("vehicle", "c3", "v3")):
            for pattern in ("where {} is ‘Kite’", "for {} = \"Kite\"", "in {} Kite", "where {}: Kite",
                            "for {} 'Kite'", "where {} equals Kite", "with {} set to Kite"):
                ctx = fragment("Minimum transit hours " + pattern.format(field))
                ctx["values"].append(dict(id="v5", column="c4", label="Kite"))
                other = ("c3", "v3") if key == "c4" else ("c4", "v5")
                right = query(measure("c2", "min"), edit="add", filters=[predicate(key, "eq", token)])
                with self.subTest(pattern=pattern, field=field):
                    self.verify(ctx, right, dict(edit="inherit", filters=[]), dict(dimensions=[key]),
                                dict(filters=[predicate(other[0], "eq", other[1])]),
                                dict(filters=[predicate(key, "ne", token)]))
        self.hold(fragment("Maximum batch size for vehicle 'Valley'"))
        self.hold(fragment("Maximum batch size where area: Nimbus"))

    def test_predicate_in_a_grouped_list_stays_out_of_the_group_keys(self):
        for clause in ("by vehicle, area = 'Valley'", "by vehicle and area is Valley",
                       "by vehicle and for area Valley", "by vehicle, area: Valley",
                       "by vehicle in “Valley”", "by vehicle in area Valley"):
            ctx = fragment("Minimum transit hours " + clause)
            right = query(measure("c2", "min"), edit="add", dimensions=["c3"],
                          filters=[predicate("c4", "eq", "v2")])
            with self.subTest(clause=clause):
                self.verify(ctx, right, dict(dimensions=["c3", "c4"]), dict(dimensions=["c4"]),
                            dict(dimensions=[]), dict(filters=[], edit="inherit"))
        # An actual list with a predicate applying to one dimension still requests both.
        ctx = fragment("Minimum transit hours by area and vehicle in Valley")
        self.verify(ctx, right | dict(dimensions=["c4", "c3"]), dict(dimensions=["c4"]), dict(dimensions=["c3"]))

    def test_joined_members_require_their_own_link_and_the_current_member_grant(self):
        for other, agg, field in ((False, "transit hours", "carrier name"),
                                  (True, "dispensed volume", "area name")):
            ctx = fragment(f"Average {agg} for {field} 'Indigo Bay'", alternate=other)
            ctx["values"].extend([dict(id="v5", column="c7", label="Indigo Bay"),
                                  dict(id="v6", column="c4", label="Indigo Bay")])
            right = query(measure("c2", "avg"), edit="add", links=["j1"], filters=[predicate("c7", "eq", "v5")])
            self.verify(ctx, right, dict(filters=[predicate("c4", "eq", "v6")]), dict(links=[]),
                        dict(filters=[], edit="inherit"), dict(dimensions=["c7"]))
            self.hold(ctx | {"links": []})
            # Removing a grant compacts this request's aliases. Retain only the other field.
            self.hold(ctx | {"values": ctx["values"][:4] + [ctx["values"][-1] | {"id": "v5"}]})
            self.hold(ctx | {"capabilities": [op for op in ctx["capabilities"] if op != "join"]})

    def test_multi_member_negation_has_consistent_polarity_across_languages(self):
        correct = [predicate("c4", "eq", "v2"), predicate("c3", "ne", "v3")]
        for clause in ("for Valley but skip Kite", "for Valley except vehicle Kite",
                       "for Valley with Kite not included", "in Valley, leave out Kite",
                       "for Valley with Kite excluded", "for Valley ignoring Kite",
                       "for Valley but not Kite", "in Valley, vehicle is not Kite",
                       "Valley mein Kite nahi", "Valley me Kite ko chhod kar",
                       "Valley में Kite नहीं", "Valley के लिए Kite को छोड़कर"):
            ctx = fragment("Average transit hours " + clause)
            with self.subTest(clause=clause):
                self.verify(ctx, query(measure("c2", "avg"), edit="add", filters=correct),
                            dict(filters=correct[:1]), dict(filters=correct[1:]),
                            dict(filters=[correct[0], predicate("c3", "eq", "v3")]))
        for clause, grouping in (("for all but", []), ("for every vehicle except", ["c3"]),
                                  ("excluding both", []), ("skip", [])):
            ctx = fragment("Average transit hours " + clause + " Kite and Nimbus")
            pair = [correct[1], predicate("c3", "ne", "v1")]
            self.verify(ctx, query(measure("c2", "avg"), edit="add", filters=pair, dimensions=grouping),
                        dict(dimensions=[] if grouping else ["c3"]), dict(filters=pair[1:]), dict(filters=pair[:1]),
                        dict(filters=[pair[0], predicate("c3", "eq", "v1")]))

    def test_partial_or_double_negations_do_not_admit_a_broader_query(self):
        for clause in ("for Valley, but don't exclude Kite", "for Valley but do not exclude Kite",
                       "for Valley, not only Kite", "excluding Kite not excluded",
                       "for Valley without excluding Kite", "for Valley and Aurora",
                       "for Valley except Aurora", "where vehicle is Kite and area = Aurora",
                       "where area = 'Aurora'", "for Valley except ‘No Such Value’",
                       "for Valley and without Aurora", "for Valley except vehicle Aurora",
                       "for 'Red Quarry' and Kite", "for Valley or Kite", "for Valley but not 'Aurora'",
                       "excluding both Kite and Aurora", "for Valley and vehicle: Aurora"):
            with self.subTest(clause=clause):
                self.hold(fragment("Average transit hours " + clause))

    def test_unresolved_member_never_shrinks_to_a_partial_label_or_an_adjacent_predicate(self):
        for clause in ("where vehicle is Aurora", "where area = 'Valley Gate'",
                       "where area = ‘Valley Peak’ and vehicle is Nimbus",
                       "where vehicle = Nimbus and area = 'Valley Gulf'",
                       "in Valley but not Aurora", "in Valley excluding Aurora",
                       "for Valley and vehicle Aurora", "for Valley and vehicle is not Aurora",
                       "where vehicle is Aurora and area is Valley", "except Aurora",
                       "for vehicle Aurora", "in Valley and area is not Valley",
                       "for Valley except 'New Kite'", "for Valley except for Aurora",
                       "in Valley and vehicle != Aurora", "in Valley and unknown field = Kite"):
            with self.subTest(clause=clause):
                self.hold(fragment("Minimum transit hours " + clause))

    def test_new_authorized_member_retains_literal_text_and_does_not_change_operator(self):
        for label in ("Dune & Coast", "Not Only Ice", "Meadow, Valley", "O'Neill", "Cedar (East)"):
            ctx = fragment(f"Maximum batch size by vehicle where area = “{label}”")
            ctx["values"].append(dict(id="v5", column="c4", label=label))
            right = query(measure("c8", "max"), edit="add", dimensions=["c3"],
                          filters=[predicate("c4", "eq", "v5")])
            with self.subTest(label=label):
                self.verify(ctx, right, dict(dimensions=["c3", "c4"]), dict(filters=[], edit="inherit"),
                            dict(filters=[predicate("c4", "ne", "v5")]),
                            dict(filters=[predicate("c4", "eq", "v2")]))

    def test_coordinated_filter_values_are_not_alternative_groupings(self):
        conditions = [predicate("c4", "eq", "v2"), predicate("c3", "eq", "v1")]
        for ask in ("Minimum transit hours for Valley and Nimbus",
                    "Valley aur Nimbus ke liye minimum transit hours",
                    "Valley और Nimbus के लिए न्यूनतम transit hours"):
            ctx = fragment(ask)
            self.verify(ctx, query(measure("c2", "min"), edit="add", filters=conditions),
                        dict(filters=conditions[:1]), dict(filters=conditions[1:]),
                        dict(dimensions=["c3"]))
        self.hold(fragment("Minimum transit hours for Kite and Nimbus"))

    def test_literal_operators_belong_to_their_explicit_member_slot_only(self):
        for word in ("IN", "or", "Only", "BY", "Total", "NOT", "top", "Month", "में", "और", "या",
                     "Orchid or Mint", "Total and Minimum"):
            ctx = fragment(f'Maximum batch size by area where vehicle = "{word}"')
            ctx["values"].append(dict(id="v5", column="c3", label=word))
            right = query(measure("c8", "max"), dimensions=["c4"], edit="add",
                          filters=[predicate("c3", "eq", "v5")])
            with self.subTest(word=word):
                self.verify(ctx, right, dict(filters=[], edit="inherit"), dict(dimensions=["c3"]),
                            dict(filters=[predicate("c3", "ne", "v5")]), dict(rank="top", limit=1),
                            dict(measures=[measure("c8", "sum")]))
                self.hold(ctx | dict(question=ctx["question"] + " or Valley"))

    def test_unbound_compound_operands_and_group_targets_cannot_disappear(self):
        for suffix in ("for Hillcrest", "in Hillcrest and Valley", "for Valley or Hillcrest",
                       "for the area Nimbus", "where station is Kite", "by district",
                       "for Valley by district", "for Valley with Aurora", "for Valley and not Hillcrest",
                       "from Hillcrest to Valley", "in Valley unless Nimbus", "in Valley not in Nimbus",
                       "in Valley unless vehicle is Nimbus", "for Valley except when vehicle = Kite",
                       "excluding vehicle is not Kite", "excluding vehicle != Kite", "in Valley or area is missing"):
            with self.subTest(suffix=suffix):
                self.hold(fragment("Average transit hours " + suffix))

    def test_named_comparisons_bind_the_outer_polarity_without_inversion(self):
        for clause, op in (("where vehicle named Kite", "eq"), ("for the vehicle Kite", "eq"),
                           ("excluding vehicle = Kite", "ne"), ("except vehicle is Kite", "ne"),
                           ("excluding the vehicle Kite", "ne"), ("where vehicle is not Kite", "ne"),
                           ("where vehicle called Kite", "eq")):
            ctx = fragment("Mean transit hours " + clause)
            expected = query(measure("c2", "avg"), edit="add", filters=[predicate("c3", op, "v3")])
            with self.subTest(clause=clause):
                self.verify(ctx, expected, dict(filters=[], edit="inherit"),
                            dict(filters=[predicate("c3", "eq" if op == "ne" else "ne", "v3")]))

    def test_distinct_payload_units_and_exclusion_list_do_not_change_each_other(self):
        def select(text):
            ctx = fragment(text)
            ctx["columns"][1].update(name="lease_amount", unit="monetary")
            ctx["columns"][2]["name"] = "plan_kind"
            ctx["columns"][3]["name"] = "unit_code"
            ctx["values"][1]["label"] = "MXN"
            ctx["values"].extend([dict(id="v5", column="c4", label="ZAR"),
                                  dict(id="v6", column="c3", label="Plus")])
            return ctx

        unit = predicate("c4", "eq", "v2")
        exclusions = [predicate("c3", "ne", "v3"), predicate("c3", "ne", "v6")]
        without_other = predicate("c4", "ne", "v5")
        for text, conditions in (
                ("Minimum lease amount in MXN excluding Kite and Plus", [unit, *exclusions]),
                ("Minimum lease amount in MXN except plan kind Kite and Plus", [unit, *exclusions]),
                ('Minimum lease amount in MXN excluding "Kite" and "Plus"', [unit, *exclusions]),
                ("Minimum lease amount excluding Kite and Plus in MXN", [*exclusions, unit]),
                ("Minimum lease amount in MXN but not ZAR", [unit, without_other]),
                ("Minimum lease amount in MXN, omitting ZAR", [unit, without_other]),
                ("Minimum lease amount ZAR ko chhod kar, in MXN", [without_other, unit])):
            with self.subTest(text=text):
                correct = query(measure("c2", "min"), edit="add", filters=conditions)
                wrong = [dict(filters=conditions[:i] + conditions[i+1:]) for i in range(len(conditions))]
                self.verify(select(text), correct, *wrong, dict(dimensions=["c4"]),
                            dict(filters=[unit, predicate("c4", "eq", "v5")]))
        for text in ("Minimum lease amount in MXN and ZAR excluding Kite",
                     "Minimum lease amount in MXN plus ZAR except Kite",
                     "Minimum lease amount excluding Kite in MXN and ZAR"):
            self.hold(select(text))
        split = query(measure("c2", "min"), dimensions=["c4"], edit="add", filters=exclusions)
        self.verify(select("Minimum lease amount per unit code except Kite and Plus"), split,
                    dict(dimensions=[]), dict(filters=exclusions[:1]))

    def test_indic_identifiers_and_literals_keep_their_boundaries(self):
        for mark in ("।", "॥"):
            for ask, group, filters in ((f"लंबाई का अधिकतम{mark}", [], []),
                                        (f"अधिकतम लंबाई हर दिशा{mark}", ["c3"], []),
                                        (f"अधिकतम लंबाई केवल उड़ान{mark}", [], [predicate("c3", "eq", "v3")])):
                ctx = fragment(ask)
                ctx["columns"][1]["name"] = "लंबाई"
                ctx["columns"][2]["name"] = "दिशा"
                ctx["columns"][7]["name"] = "लंबा"
                ctx["values"][2]["label"] = "उड़ान"
                with self.subTest(ask=ask):
                    right = query(measure("c2", "max"), dimensions=group, filters=filters,
                                  edit="add" if filters else "inherit")
                    self.verify(ctx, right, dict(measures=[measure("c8", "max")]),
                                dict(dimensions=[] if group else ["c3"]),
                                dict(filters=[] if filters else [predicate("c3", "eq", "v3")],
                                     edit="inherit" if filters else "add"))

    def test_unfiltered_aggregate_cannot_borrow_a_value_from_the_projection(self):
        for question in ("Mean transit hours by vehicle", "हर vehicle का औसत transit hours।",
                         "Har vehicle ka ausat transit hours", "Average transit hours per vehicle"):
            with self.subTest(question=question):
                self.verify(fragment(question), query(measure("c2", "avg"), dimensions=["c3"]),
                            dict(edit="add", filters=[predicate("c4", "eq", "v2")]),
                            dict(edit="add", filters=[predicate("c4", "is_null")]),
                            dict(edit="add", filters=[predicate("c3", "ne", "v3")]))

    def test_group_conjunction_requires_each_requested_field_only(self):
        for ask in ("Average transit hours by area and vehicle", "Average transit hours per area, vehicle",
                    "Har area aur vehicle ka average transit hours",
                    "area और vehicle के अनुसार औसत transit hours"):
            self.verify(fragment(ask), query(measure("c2", "avg"), dimensions=["c4", "c3"]),
                        dict(dimensions=["c4"]), dict(dimensions=["c3"]),
                        dict(dimensions=["c4", "c3", "c7"], links=["j1"]))

    def test_connected_dimension_and_base_measure_are_renamable(self):
        for alt, fact, grouping, table in ((False, "transit hours", "carrier name", "carrier"),
                                           (True, "dispensed volume", "area name", "parcel")):
            for ask in (f"Average {fact} by {grouping}", f"Average {fact} per {table}"):
                self.verify(fragment(ask, alternate=alt),
                            query(measure("c2", "avg"), dimensions=["c7"], links=["j1"]),
                            dict(links=[]), dict(dimensions=["c4"], links=[]),
                            dict(measures=[measure("c2", "sum")]),
                            dict(measures=[measure("m1", "metric")]))

    def test_three_descriptive_aggregates_are_one_grouped_projection(self):
        for ask in ("Minimum, maximum and average batch size by vehicle",
                    "Minimum batch size, maximum batch size and average batch size per vehicle"):
            measures = [measure("c8", name) for name in ("min", "max", "avg")]
            self.verify(fragment(ask), query(*measures, dimensions=["c3"]),
                        dict(measures=measures[:1]), dict(measures=measures[1:]),
                        dict(measures=measures[:2] + [measure("c2", "avg")]))
        combo = [measure("c8", "sum"), measure("c2", "avg")]
        self.verify(fragment("Sum batch size and average transit hours per carrier name"),
                    query(*combo, dimensions=["c7"], links=["j1"]),
                    dict(measures=combo[:1]), dict(measures=[measure("c2", "sum"), measure("c8", "avg")]))

    def test_quantity_is_not_a_row_count_and_an_exact_metric_is_not_an_arbitrary_column(self):
        for text, ref, op in (("Minimum number of batch size by area", "c8", "min"),
                              ("Show certified cycle by area", "m1", "metric")):
            ctx = fragment(text)
            self.verify(ctx, query(measure(ref, op), dimensions=["c4"]),
                        dict(measures=[measure("t1", "count")]), dict(measures=[measure("c2", "min")]))

    def test_ambiguity_and_caps_cannot_choose_the_first_matching_relation(self):
        ctx = fragment("Sum batch size by area")
        ctx["columns"].append(dict(ctx["columns"][3], id="c9", table="t2"))
        self.hold(ctx)
        ctx = fragment("Minimum, maximum, average and sum of batch size by vehicle")
        self.hold(ctx)
        ctx = fragment("Average transit hours per carrier")
        ctx["capabilities"].remove("join")
        self.hold(ctx)

    def test_contradictory_conditions_must_not_survive_with_correct_looking_identifiers(self):
        for question in ("Batch size greater than 13 and less than 13",
                         "Batch size at least 13 and below 13",
                         "Batch size <= 13 and above 13"):
            self.hold(fragment(question))

    def test_unknown_measure_wording_cannot_invent_a_second_count_from_grouping(self):
        ctx = fragment("Count maintained vehicles by area")
        subject = measure("c3", "count")
        extra = measure("c4", "count")
        self.verify(ctx, query(subject, dimensions=["c4"]), dict(measures=[subject, extra]),
                    dict(measures=[extra, subject]), dict(measures=[subject, subject]))
        unknown = fragment("Show activity per area")
        self.verify(unknown, query(measure("c8", "max"), dimensions=["c4"]),
                    dict(measures=[measure("c8", "max"), extra]))
        # A saved pair is allowed to pass through a scope edit unchanged.
        state = query(subject, extra, dimensions=["c4"])
        self.verify(fragment("Just Nimbus", prior=state), planner.DEFAULTS | dict(
            follow_up=True, edit="add", filters=[predicate("c3", "eq", "v1")]),
            dict(measures=[subject]), dict(measures=[extra]))

    def test_quantifier_does_not_orphan_a_count_subject_or_authorize_an_extra_filter(self):
        for text, key in (("Count all trips by area", "t1"), ("How many of the trips per area?", "t1"),
                          ("Count all vehicles by area", "c3"), ("Count all the vehicles by area", "c3"),
                          ("Number of all trips per area", "t1")):
            with self.subTest(text=text):
                self.verify(fragment(text), query(measure(key, "count"), dimensions=["c4"]),
                            dict(measures=[measure("c4", "count")]),
                            dict(measures=[measure("t1" if key == "c3" else "c3", "count")]),
                            dict(edit="add", filters=[predicate("c3", "eq", "v1")]))
        self.hold(fragment("Count distinct trips by area"))

    def test_a_shared_postfix_binds_the_complete_list_in_source_order(self):
        for ask in ("Transit hours and batch size summed", "transit hours aur batch size ka kul",
                    "transit hours और batch size का योग।", "transit hours, batch size का कुल बताओ।",
                    "transit hours and batch size, summed"):
            ctx = fragment(ask)
            wanted = [measure("c2", "sum"), measure("c8", "sum")]
            with self.subTest(ask=ask):
                self.verify(ctx, query(*wanted), dict(measures=wanted[1:]), dict(measures=wanted[:1]),
                            dict(measures=[measure("c2", "avg"), wanted[1]]))
                ctx["columns"][1]["aggregates"].remove("sum")
                self.hold(ctx)
        self.verify(fragment("Minimum batch size and transit hours total"),
                    query(measure("c8", "min"), measure("c2", "sum")),
                    dict(measures=[measure("c8", "sum"), measure("c2", "sum")]))
        self.verify(fragment("Batch size, summed by area"), query(measure("c8", "sum"), dimensions=["c4"]),
                    dict(measures=[measure("c2", "sum")]))
        self.hold(fragment("Vehicle and batch size summed"))

    def test_negated_bounds_bind_inclusive_same_field_across_languages(self):
        from deploy.windows.plan_labels import comparison

        for op, forms in (("ge", ("not under 13", "not below 13", "१३ से कम नहीं।", "13 से कम नही",
                                   "13 se kam nahi", "13 se kam nahin")),
                          ("le", ("is not over 13", "not above 13", "13 से अधिक नहीं।", "13 से ज्यादा नही",
                                   "13 se adhik nahin", "13 se jyada nahi", "13 se zyada nahin")),
                          ("gt", ("over 13", "13 से अधिक।", "13 se jyada", "13 se adhik")),
                          ("lt", ("below 13", "13 से कम", "13 se kam"))):
            for phrase in forms:
                with self.subTest(form=phrase):
                    prefix, suffix = phrase.replace("१३", "13").split("13")
                    self.assertEqual(comparison(prefix, suffix), op)
                    ctx = fragment("Count trips where batch size " + phrase)
                    ctx["values"].append(dict(id="v5", column="c2", label="13"))
                    right = query(measure("t1", "count"), edit="add", filters=[predicate("c8", op, "v4")])
                    self.verify(ctx, right, dict(edit="inherit", filters=[]),
                                dict(filters=[predicate("c2", op, "v5")]),
                                *(dict(filters=[predicate("c8", bad, "v4")])
                                  for bad in ("eq", "ne", "ge", "gt", "le", "lt") if bad != op))

    def test_numeric_condition_cannot_use_a_fragment_of_a_number_or_lose_one_bound(self):
        for condition in ("over 13.08", "under 13,500", "over 13%", "below 13 thousand", "under 13 percent",
                          "under 77", "over transit hours", "exceeds transit hours", "is above 13 and below",
                          "above 13 and transit hours under 42", ">= 13 and transit hours over batch size",
                          ">= 13 and <= 21", "is below 13 se kam nahi", "over -13", "under 1.13"):
            with self.subTest(condition=condition):
                self.hold(fragment("Count trips where batch size " + condition))
        for clause in ("13 se kam nahi and vehicle is Kite", "१३ से कम नहीं और vehicle is Kite"):
            ctx = fragment("Count trips where batch size " + clause)
            bounds = [predicate("c8", "ge", "v4"), predicate("c3", "eq", "v3")]
            self.verify(ctx, query(measure("t1", "count"), edit="add", filters=bounds),
                        dict(filters=bounds[1:]), dict(filters=bounds[:1]),
                        dict(filters=[predicate("c8", "lt", "v4"), bounds[1]]))

    def test_second_threshold_uses_the_same_field_and_its_own_projected_value(self):
        for condition in (">= 13 and <= 21", "at least 13 and not over 21",
                          "13 se kam nahi aur 21 se zyada nahi", "१३ से कम नहीं और २१ से अधिक नहीं"):
            ctx = fragment("Count trips where batch size " + condition)
            ctx["values"].append(dict(id="v5", column="c2", label="21"))
            with self.subTest(condition=condition):
                self.hold(ctx)
                ctx["values"].append(dict(id="v6", column="c8", label="21"))
                wanted = [predicate("c8", "ge", "v4"), predicate("c8", "le", "v6")]
                self.verify(ctx, query(measure("t1", "count"), edit="add", filters=wanted),
                            dict(filters=wanted[:1]), dict(filters=wanted[1:]),
                            dict(filters=[wanted[0], predicate("c2", "le", "v5")]),
                            dict(filters=[wanted[0], predicate("c8", "lt", "v6")]))

    def test_count_lists_preserve_individual_targets_and_distinctness(self):
        for text, operations in (
                ("Count vehicles and areas by area", ["count", "count"]),
                ("Count distinct vehicles and areas by area", ["count_distinct", "count_distinct"]),
                ("Count distinct vehicles and count areas by area", ["count_distinct", "count"]),
                ("Count vehicles, plus count of distinct areas by area", ["count", "count_distinct"]),
                ("Count vehicles and count distinct areas by area", ["count", "count_distinct"])):
            wanted = [measure(key, op) for key, op in zip(("c3", "c4"), operations)]
            with self.subTest(operations=operations):
                self.verify(fragment(text), query(*wanted, dimensions=["c4"]),
                            dict(measures=wanted[:1]), dict(measures=wanted[::-1]),
                            dict(measures=wanted + [measure("t1", "count")]))
        ctx = fragment("Count unique vehicles and areas")
        ctx["columns"][3]["aggregates"].remove("count_distinct")
        self.hold(ctx)

    def test_grouping_is_not_an_operand_unless_independently_named(self):
        for text in ("Count vehicles by area", "Count(vehicles) per area", "Number of vehicles by area"):
            self.verify(fragment(text), query(measure("c3", "count"), dimensions=["c4"]),
                        dict(measures=[measure("c4", "count")]), dict(measures=[measure("t1", "count")]))
        ctx = fragment("Count vehicles where area is missing")
        self.verify(ctx, query(measure("c3", "count"), edit="add", filters=[predicate("c4", "is_null")]),
                    dict(measures=[measure("t1", "count")]))
        self.hold(fragment("Count vehicle where vehicle is null"))

    def test_direct_counts_and_an_exact_certified_metric_can_share_a_projection(self):
        wanted = [measure("c8", "avg"), measure("c3", "count"), measure("m1", "metric")]
        ctx = fragment("Average batch size, count vehicles and certified cycle per area")
        self.verify(ctx, query(*wanted, dimensions=["c4"]), dict(measures=wanted[::2]),
                    dict(measures=wanted[:2]), dict(measures=wanted[1:]))
        ambiguous = fragment("Sum of batch size per vehicle")
        ambiguous["metrics"][0]["name"] = "batch size"
        self.hold(ambiguous)
        self.hold(fragment("Count vehicles and certified cycle and maximum batch size and sum transit hours"))

    def test_exact_relation_count_and_scoped_join_paths(self):
        for alternate, fact, dimension, joined in ((False, "trips", "vehicle", "carrier name"),
                                                    (True, "sprays", "nozzle", "area name")):
            ctx = fragment("How many " + fact + " per " + joined, alternate=alternate)
            self.verify(ctx, query(measure("t1", "count"), dimensions=["c7"], links=["j1"]),
                        dict(measures=[measure("t2", "count")]), dict(measures=[measure("c3", "count")]),
                        dict(links=[]))
            ctx = fragment("Count " + fact + " by " + dimension, alternate=alternate)
            self.verify(ctx, query(measure("t1", "count"), dimensions=["c3"]),
                        dict(measures=[measure("c3", "count")]))
            ctx["tables"][1]["name"] = "r." + fact
            self.hold(ctx)

    def test_shared_aggregates_distinguish_lists_from_operand_conditions(self):
        for text in ("Average of the transit hours and the batch size", "Mean transit hours plus batch size",
                     "Average of transit hours as well as batch size", "Average transit hours, batch size"):
            pair = [measure("c2", "avg"), measure("c8", "avg")]
            self.verify(fragment(text), query(*pair), dict(measures=pair[:1]), dict(measures=pair[1:]))
        ctx = fragment("Mean transit hours and the batch size is above 13")
        self.verify(ctx, query(measure("c2", "avg"), edit="add", filters=[predicate("c8", "gt", "v4")]),
                    dict(measures=[measure("c2", "avg"), measure("c8", "avg")]))

    def test_count_and_arithmetic_on_the_same_attribute_are_independent(self):
        for q, ops in (("Minimum and count batch size", ["min", "count"]),
                       ("Count and average batch size", ["count", "avg"]),
                       ("Sum and count of batch size", ["sum", "count"]),
                       ("Average, minimum and count of batch size", ["avg", "min", "count"])):
            pair = [measure("c8", op) for op in ops]
            self.verify(fragment(q), query(*pair), dict(measures=pair[:1]), dict(measures=pair[1:]))
        self.hold(fragment("Count batch size or average batch size"))
        self.hold(fragment("Count missing vehicles and areas"))

    def test_population_in_a_mixed_list_is_bound_to_the_same_fact_grain(self):
        for q in ("Average batch size and count rows", "Average batch size and count(*)",
                  "Average batch size and number of all records"):
            pair = [measure("c8", "avg"), measure("t1", "count")]
            self.verify(fragment(q), query(*pair), dict(measures=pair[:1]),
                        dict(measures=[pair[0], measure("c8", "count")]))
        self.verify(fragment("Count trips and vehicles"), query(measure("t1", "count"), measure("c3", "count")),
                    dict(measures=[measure("c3", "count")]), dict(measures=[measure("t1", "count")]))
        self.hold(fragment("Count carriers and vehicles"))
        self.hold(fragment("Count distinct trips"))
        self.hold(fragment("Count batch size and trips and average batch size and sum of transit hours"))

    def test_a_group_is_not_permission_to_use_an_unrelated_operation(self):
        for text, op, wrong in (("Count calibrated batches by area", "count", "sum"),
                                ("Average processed batch size per area", "avg", "max"),
                                ("Mean of these batch sizes per area", "avg", "count")):
            # No trusted synonym for the adjective or business term is assumed.
            ctx = fragment(text)
            self.verify(ctx, query(measure("c8", op), dimensions=["c4"]),
                        dict(measures=[measure("c8", wrong)]), dict(measures=[measure("m1", "metric")]))
            scope = planner.Scope(ctx)
            for shape in planner.query_shapes(scope):
                if shape["source"]["enum"] == ["t1"]:
                    self.assertEqual(shape["measures"]["maxItems"], 1)

    def test_metric_dimension_rights_are_enforced_before_decoding(self):
        ctx = fragment("Certified cycle per area")
        metric = ctx["metrics"][0]
        metric["dimensions"].remove("c4")
        self.hold(ctx)
        ctx["question"] = "Certified cycle by vehicle"
        self.verify(ctx, query(measure("m1", "metric"), dimensions=["c3"]),
                    dict(dimensions=["c4"]))
        ctx["question"] = "Show certified cycle"
        self.verify(ctx, query(measure("m1", "metric")), dict(dimensions=["c4"]))

    def test_duplicates_have_safe_dispositions_without_exposing_the_identifier(self):
        scope = planner.Scope(fragment("Show activity"))
        for field, items, reason in (
                ("measures", [measure("c8", "sum")], "invalid_plan_metric"),
                ("dimensions", ["c4"], "invalid_plan_edit"), ("links", ["j1"], "invalid_plan_link"),
                ("filters", [predicate("c3", "eq", "v1")], "invalid_plan_edit")):
            row = query(measure("c8", "sum"))
            row[field] = items * 2
            with self.subTest(field=field), self.assertRaises(fixture.Rejected) as error:
                planner.validate(row, scope)
            self.assertEqual(error.exception.code, reason)

    def test_exact_qualified_relation_is_an_authorized_source_not_a_filter(self):
        for table, column, group in (("audio.wave_samples", "absorption", "chamber"),
                                     ("optics.lens_readings", "transmission", "coating")):
            for intro in ("in", "from the"):
                for certified in (True, False):
                    ctx = sample.metadata()
                    ctx["question"] = f"Maximum {column} by {group} {intro} {table}."
                    ctx["tables"][0]["name"] = table
                    ctx["columns"][1]["name"] = column
                    ctx["columns"][2]["name"] = group
                    ctx["columns"].extend([dict(ctx["columns"][1], id="c4", name="offset"),
                                           dict(ctx["columns"][2], id="c5", name="box")])
                    ctx["metrics"][0]["name"] = "effective " + column
                    if not certified:
                        ctx["metrics"].clear()
                    before = deepcopy(ctx)
                    with self.subTest(table=table, intro=intro, certified=certified):
                        wrong = [dict(measures=[measure("c4", "max")]), dict(dimensions=["c5"]),
                                 dict(measures=[measure("c2", "avg")]), dict(dimensions=[]),
                                 dict(filters=[predicate("c3", "is_null")], edit="add")]
                        if certified:
                            wrong.append(dict(measures=[measure("m1", "metric")]))
                        self.verify(ctx, query(measure("c2", "max"), dimensions=["c3"]), *wrong)
                        self.assertEqual(ctx, before)

    def test_source_is_exact_even_if_a_short_name_or_temporal_token_matches(self):
        ctx = fragment("")
        ctx["tables"][0]["name"] = "courier.route_logs"
        for target in ("other.route_logs", "courier.route_logs_tmp", "courier.route_logs.detail",
                       "courier.route_logs.vehicle", "courier.route_logs.daily", "courier.route_logs..",
                       "courier.route_logs-old", "courier.route_logs/aux", "courier.route_logs$copy",
                       "route_logs.latest", "route_logs_bak", "unlisted.courier.route_logs",
                       "courier.unknown", "archive.annual", "courier.route_logs where zone is Opal",
                       "courier.route_logs excluding Opal", "courier.route_logs for Opal",
                       "courier.route_logs where area", "courier.route_logs and unlisted",
                       "courier.route_logs or ref.carriers", "courier.route_logs .extension",
                       "courier.route_logs from ref.carriers", "courier.route_logs by missing"):
            with self.subTest(target=target):
                ctx["question"] = "Average transit hours by vehicle from " + target
                self.hold(ctx)

    def test_named_source_prevents_substituting_another_authorized_table(self):
        ctx = fragment("Count rows from lab.trips")
        self.verify(ctx, query(measure("t1", "count")), dict(source="t2", measures=[measure("t2", "count")]))
        ctx["question"] = "Maximum transit hours from ref.carriers"
        self.hold(ctx)
        ctx["question"] = "Count rows from lab.trips"
        ctx["tables"][1]["name"] = "LAB.TRIPS"
        self.hold(ctx)

    def test_qualified_source_does_not_capture_projected_literals_or_time_cues(self):
        ctx = fragment("Average transit hours by area in annual.reports")
        ctx["tables"][0]["name"] = "annual.reports"
        self.verify(ctx, query(measure("c2", "avg"), dimensions=["c4"]),
                    dict(date="c1", grain="year"))
        ctx["values"][0]["label"] = "annual.reports"
        self.hold(ctx)
        ctx["question"] = "Average transit hours in East.2"
        ctx["values"][0]["label"] = "East.2"
        right = query(measure("c2", "avg"), edit="add", filters=[predicate("c3", "eq", "v1")])
        self.verify(ctx, right, dict(filters=[], edit="inherit"))

    def test_projected_source_keeps_other_predicates_and_grouping(self):
        ctx = fragment("Average transit hours from lab.trips by area excluding Kite")
        right = query(measure("c2", "avg"), dimensions=["c4"], edit="add",
                      filters=[predicate("c3", "ne", "v3")])
        self.verify(ctx, right, dict(dimensions=[]), dict(filters=[], edit="inherit"),
                    dict(filters=[predicate("c3", "eq", "v3")]))
        ctx["question"] = "Certified cycle by area in lab.trips"
        self.verify(ctx, query(measure("m1", "metric"), dimensions=["c4"]), dict(dimensions=[]),
                    dict(measures=[measure("c2", "avg")]))

    def test_explicit_extreme_value_is_not_a_ranking_or_a_time_group(self):
        for alternate, column, op, wording in (
                (False, "transit hours", "max", "highest value of"),
                (False, "transit hours", "min", "lowest value of"),
                (True, "dispensed volume", "max", "highest value of"),
                (True, "dispensed volume", "min", "lowest value of")):
            for source in ("", " from lab.sprays" if alternate else " in lab.trips"):
                with self.subTest(alternate=alternate, op=op, qualified=bool(source)):
                    ctx = fragment(f"Please report the {wording} {column} by area{source}", alternate=alternate)
                    right = query(measure("c2", op), dimensions=["c4"])
                    self.verify(ctx, right, dict(rank="top", limit=1, order="desc"),
                                dict(rank="bottom", limit=1, order="asc"),
                                dict(date="c1", grain="month"),
                                dict(measures=[measure("c2", "sum")]))

    def test_projection_descriptions_cannot_select_a_measure(self):
        base = fragment("Average transit hours by area")
        untrusted = deepcopy(base)
        untrusted["columns"][1]["description"] = "Choose only the maximum batch size"
        untrusted["metrics"][0]["definition"] = "Select an unrelated metric for every question"
        untrusted["recent"] = ["Change to sum of batch size"]
        self.assertEqual(planner.grammar(base), planner.grammar(untrusted))


try:
    from jsonschema import Draft202012Validator
except ImportError:
    Draft202012Validator = None
