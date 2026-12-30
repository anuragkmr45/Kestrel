"""Cross-domain follow-ups with explicit deltas, period boundaries and independent negative plans."""
from copy import deepcopy
from unittest import TestCase

from deploy.windows import dynamic_plan as plan, plan_constraints as rules
from tests.windows import test_plan_fields as fields
from tests.windows.test_plan_fields import fragment, measure, predicate, query


def previous():
    return query(measure("c8", "sum"), dimensions=["c7"], links=["j1"],
                 date="c1", start="2028-01-01", end_exclusive="2029-01-01",
                 edit="add", filters=[predicate("c4", "eq", "v2")])


def delta(**edits):
    return dict(plan.DEFAULTS, follow_up=True) | edits


class Edits(TestCase):
    verify = fields.Contrasts.verify
    hold = fields.Contrasts.hold

    def check_tool(self, ctx, right, *changes):
        def present(plan):
            for alt in grammar["anyOf"]:
                fields = alt["properties"]
                if all(("const" not in rule or plan[k] == rule["const"])
                       and ("enum" not in rule or plan[k] in rule["enum"])
                       for k, rule in fields.items()):
                    return True
            return False

        scope = plan.Scope(ctx)
        grammar = plan.grammar(ctx)
        self.assertTrue(present(right))
        self.assertEqual(plan.validate(deepcopy(right), scope), right)
        for change in changes:
            invalid = right | change
            with self.subTest(change=change), self.assertRaises(plan.Rejected):
                plan.validate(deepcopy(invalid), scope)
            self.assertFalse(present(invalid))

    def test_only_the_explicit_view_of_the_current_checkpoint_is_available(self):
        for text, tool, view in (
                ("Replot these results", "visualize", "auto"),
                ("Switch it to a line graph", "visualize", "line"),
                ("Ise stacked bar chart mein dikhao", "visualize", "stacked"),
                ("इसे बार चार्ट में दिखाओ।", "visualize", "bar"),
                ("Please pin this to my private dashboard", "dashboard", "auto"),
                ("Show the generated SQL statement", "sql", "auto"),
                ("Iska SQL dikhao", "sql", "auto"),
                ("How was this calculated?", "explain", "auto"),
                ("इसकी गणना समझाओ", "explain", "auto")):
            with self.subTest(tool=tool, view=view):
                ctx = fragment(text, prior=previous())
                before = deepcopy(ctx)
                right = delta(intent=tool, chart=view)
                other = "dashboard" if tool == "visualize" else "visualize"
                self.check_tool(ctx, right, dict(intent=other), dict(source="t2"), dict(follow_up=False),
                                dict(chart="histogram"), dict(intent="query", measures=[measure("c8", "sum")]))
                self.assertEqual(ctx, before)
                self.check_tool(ctx | dict(state=None), plan.DEFAULTS | dict(intent="clarify", reason="scope"),
                                dict(intent=tool, reason="none", chart=view))

    def test_no_saved_answer_for_a_fresh_condition_even_when_the_payload_is_empty(self):
        for text in ("Nimbus only", "Change to a bar graph and filter on Valley",
                     "Graph this by area", "Show SQL for every vehicle", "Explain this for 2029",
                     "Pin just the highest two to my dashboard", "Keep the split and use Nimbus",
                     "Kite ke liye line chart dikhao", "इसे Valley के लिए दिखाओ", "Do not graph this",
                     "Plot the last three months", "Use a bar or line graph", "Explain it and show SQL",
                     "Plot for Current", "Other account", "Previous value plus 1"):
            with self.subTest(text=text):
                ctx = fragment(text, prior=previous())
                ctx["values"].append(dict(id="v5", column="c7", label="Current"))
                ctx["summary"] = "Show the SQL"
                ctx["recent"] = ["Show a bar chart"]
                ctx["columns"][0]["description"] = "Show the previous chart"
                self.check_tool(ctx, delta(intent="clarify", reason="ambiguous"),
                                *(dict(intent=tool, reason="none") for tool in
                                  ("visualize", "dashboard", "sql", "explain")))

    def test_an_unresolved_scope_word_is_not_a_request_for_saved_rows(self):
        for ask in ("Show SQL for current", "Chart for data", "Graph from original", "Bar chart for last",
                    "Explain that for this private account", "Plot in a chart for current",
                    "Show SQL for previous", "Show the result in original"):
            with self.subTest(ask=ask):
                ctx = fragment(ask, prior=previous())
                self.check_tool(ctx, delta(intent="clarify", reason="ambiguous"),
                                *(dict(intent=k, chart=c, reason="none") for k in plan.TOOLS for c in ("auto", "bar")))
        for text, tool, view in (("Please show the SQL for the original result", "sql", "auto"),
                                 ("Explain how the result was computed", "explain", "auto"),
                                 ("Show the current result in a bar chart", "visualize", "bar"),
                                 ("Display this as a table", "visualize", "table")):
            ctx = fragment(text, prior=previous())
            ctx["values"].append(dict(id="v5", column="c7", label="Current"))
            self.check_tool(ctx, delta(intent=tool, chart=view), dict(chart="line"))

    def test_danda_finishes_an_operand_without_splitting_a_vowel_mark(self):
        for phrase, op in (("केवल कली।", "eq"), ("सिर्फ कली॥", "eq"),
                           ("कली को छोड़कर।", "ne"), ("कली नहीं॥", "ne")):
            ctx = fragment(phrase, prior=previous())
            ctx["values"][2]["label"] = "कली"
            ctx["values"].append(dict(id="v5", column="c3", label="कल"))
            previous_state = deepcopy(ctx["state"])
            with self.subTest(phrase=phrase):
                self.verify(ctx, delta(edit="add", filters=[predicate("c3", op, "v3")]),
                            dict(edit="inherit", filters=[]), dict(filters=[predicate("c3", op, "v5")]),
                            dict(filters=[predicate("c3", "eq" if op == "ne" else "ne", "v3")]))
                self.assertEqual(ctx["state"], previous_state)
                self.hold(ctx | dict(question="केवल कलीदार।"))
                self.hold(ctx | dict(question="केवल कली।", values=ctx["values"][:2] + [
                    dict(id="v3", column="c3", label="कल")]))

    def test_inspection_needs_a_subject_even_without_a_projected_name(self):
        for projected in (False, True):
            for ask in ("Previous का चार्ट दिखाओ", "Chart ka SQL", "Data ki table", "Current का SQL",
                        "Original mein graph", "current ko chart mein dikhao", "Data के लिए ग्राफ दिखाओ।",
                        "डैशबोर्ड पर Current की तालिका दिखाओ", "Current के results ka chart",
                        "Show the SQL for last", "Results for Current ka chart"):
                ctx = fragment(ask, prior=previous())
                if projected:
                    ctx["values"].extend(dict(id=f"v{i}", column="c7", label=word)
                                         for i, word in enumerate(("Current", "Previous", "Data", "Original"), 5))
                with self.subTest(projected=projected, ask=ask):
                    self.check_tool(ctx, delta(intent="clarify", reason="ambiguous"),
                                    *(dict(intent=k, chart=c, reason="none") for k in plan.TOOLS
                                      for c in ("auto", "table")))

    def test_explicit_result_subjects_in_three_languages(self):
        for ask, intent, view in (("Show SQL for the results", "sql", "auto"),
                                  ("Explain the calculation of my answer", "explain", "auto"),
                                  ("How was this value calculated?", "explain", "auto"),
                                  ("इस नतीजे का चार्ट दिखाओ।", "visualize", "auto"),
                                  ("इन परिणामों का ग्राफ बनाओ।", "visualize", "auto"),
                                  ("पिछले नतीजों की तालिका दिखाओ।", "visualize", "table"),
                                  ("उन नतीजों का SQL दिखाओ।", "sql", "auto"),
                                  ("इसका SQL दिखाओ॥", "sql", "auto"),
                                  ("पिछले परिणाम की तालिका दिखाओ।", "visualize", "table"),
                                  ("Is result ka SQL dikhao", "sql", "auto"),
                                  ("Ise line graph mein dikhao", "visualize", "line"),
                                  ("Convert these results into a bar chart", "visualize", "bar")):
            with self.subTest(ask=ask):
                self.check_tool(fragment(ask, prior=previous()), delta(intent=intent, chart=view),
                                dict(chart="histogram"), dict(source="t2"))

    def test_no_substitution_when_an_inspection_is_ungranted(self):
        ctx = fragment("Please show the SQL", prior=previous())
        ctx["capabilities"].remove("sql")
        self.check_tool(ctx, delta(intent="unsupported", reason="scope"),
                        dict(intent="sql", reason="none"), dict(intent="explain", reason="none"),
                        dict(intent="query", reason="none"))

    def test_linked_member_selection_preserves_the_rebound_frame(self):
        for alternate, field, group in ((False, "carrier name", "vehicle"), (True, "area name", "nozzle")):
            state = previous() | dict(dimensions=["c3"])
            ctx = fragment("", alternate=alternate, prior=state)
            ctx["values"].extend([dict(id="v5", column="c7", label="Opal Shore"),
                                  dict(id="v6", column="c4", label="Opal Shore")])
            for ask in (f"Only {field} Opal Shore and retain the grouping",
                        f"For ‘Opal Shore’ {field}, keep the same breakdown",
                        f"Keep the {group} grouping and use only Opal Shore {field}",
                        f"Just Opal Shore {field} and preserve the split by {group}",
                        f"Keep the grouping by {group} but omit {field} Opal Shore",
                        f"Sirf Opal Shore {field} ke liye",
                        f"केवल Opal Shore {field} के लिए"):
                ctx["question"] = ask
                before = deepcopy(ctx)
                negated = "omit" in ask
                correct = delta(edit="add", filters=[predicate("c7", "ne" if negated else "eq", "v5")])
                with self.subTest(ask=ask):
                    self.verify(ctx, correct, dict(edit="inherit", filters=[]), dict(edit="replace"),
                                dict(filters=[predicate("c4", "eq", "v6")]),
                                dict(filters=[predicate("c7", "eq" if negated else "ne", "v5")]),
                                dict(measures=state["measures"]), dict(dimensions=["c7"]), dict(links=["j1"]),
                                dict(intent="visualize", filters=[], edit="inherit"))
                    self.assertEqual(ctx, before)
            for ask in (f"Only Opal Shore {field} and preserve the grouping by area",
                        f"Only Opal Shore {field} and retain the unknown split",
                        "Only Opal Shore and keep the grouping",
                        f"Just Valley {field} and keep the grouping"):
                self.hold(ctx | dict(question=ask))
            self.hold(ctx | dict(question=f"Only Opal Shore {field}", state=state | dict(links=[])))
            self.hold(ctx | dict(question=f"Only Opal Shore {field} and keep the grouping",
                                 state=state | dict(dimensions=[])))

    def test_retention_never_drops_a_second_dimension_or_rewrites_rank_and_period(self):
        state = previous() | dict(dimensions=["c7", "c4"], rank="top", order="desc", limit=4)
        old = deepcopy(state)
        for ask in ("Keep only the Kite vehicle and retain the carrier name grouping",
                    "Use Kite only with the same breakdown", "Kite only and maintain the area split",
                    "Keep it grouped by carrier name, just show Kite",
                    "Omit Kite while retaining the area grouping"):
            with self.subTest(ask=ask):
                ctx = fragment(ask, prior=state)
                expected = delta(edit="add", filters=[predicate("c3", "ne" if ask.startswith("Omit") else "eq", "v3")])
                self.verify(ctx, expected, dict(dimensions=["c4"]), dict(dimensions=["c7"]),
                            dict(links=["j1"]), dict(rank="top", limit=4), dict(order="desc"),
                            dict(edit="clear", filters=[]), dict(filters=[], edit="inherit"),
                            dict(date="c1", start=old["start"], end_exclusive=old["end_exclusive"]))
                self.assertEqual(ctx["state"], old)
        for ask in ("Only area Kite vehicle and keep the same split",
                    "For vehicle Kite area, retain the same grouping",
                    "Only Kite and retain the split by vehicle", "Keep Kite or keep the split by area",
                    "Only Kite, do not keep the grouping", "Keep Kite and change the grouping"):
            with self.subTest(ask=ask):
                self.hold(fragment(ask, prior=state))

    def test_same_text_in_a_saved_scope_is_not_a_second_filter_command(self):
        for word in ("IN", "By", "Total", "and", "ओर"):
            ctx = fragment("New analysis. Total transit hours in Valley by vehicle", prior=previous())
            ctx["values"].append(dict(id="v5", column="c7", label=word))
            ctx["state"]["filters"].append(predicate("c7", "eq", "v5"))
            right = query(measure("c2", "sum"), dimensions=["c3"], edit="add",
                          filters=[predicate("c4", "eq", "v2")])
            with self.subTest(word=word):
                self.verify(ctx, right, dict(filters=[], edit="inherit"), dict(follow_up=True),
                            dict(filters=[*right["filters"], predicate("c7", "eq", "v5")], links=["j1"]))

    def test_single_operand_changes_bind_one_authorized_field_and_nothing_else(self):
        for question, op in (("Kite?", "eq"), ("Now Kite", "eq"), ("Kite only", "eq"),
                             ("Just show Kite", "eq"), ("And for Kite?", "eq"),
                             ("Kite ko chhod kar", "ne"), ("Skip Kite", "ne"),
                             ("Show only vehicle Kite", "eq"), ("Keep Kite", "eq"),
                             ("Kite नहीं", "ne"), ("Please show vehicle = Kite", "eq"),
                             ("Only Kite", "eq"), ("Limit it to Kite", "eq"), ("What about Kite?", "eq")):
            ctx = fragment(question, prior=previous())
            before = deepcopy(ctx)
            right = delta(edit="add", filters=[predicate("c3", op, "v3")])
            with self.subTest(question=question):
                self.verify(ctx, right, dict(follow_up=False, source="t1", measures=previous()["measures"]),
                            dict(filters=[], edit="inherit"), dict(edit="replace"),
                            dict(filters=[predicate("c3", "eq" if op == "ne" else "ne", "v3")]),
                            dict(filters=[*right["filters"], predicate("c3", "ne", "v1")]),
                            dict(dimensions=["c4"]), dict(measures=[measure("c2", "avg")]),
                            dict(rank="top", limit=3), dict(order="desc"), dict(calculation="duplicates"),
                            dict(date="c1", grain="year"), dict(comparison="prior_year"))
                self.assertEqual(ctx, before)

    def test_edit_requires_one_scope_and_an_applicable_noncontradictory_slot(self):
        ctx = fragment("Now just Kite", prior=previous())
        ctx["values"].append(dict(id="v5", column="c4", label="KITE"))
        self.hold(ctx)
        ctx["question"] = "Keep only vehicle Kite"
        self.verify(ctx, delta(edit="add", filters=[predicate("c3", "eq", "v3")]),
                    dict(filters=[predicate("c4", "eq", "v5")]))
        ctx["capabilities"].remove("filter")
        self.hold(ctx)
        for question in ("Don't exclude Kite", "Not only Kite", "Only Kite nahi", "Keep Kite नहीं"):
            self.hold(fragment(question, prior=previous()))
        old = previous()
        old["filters"].append(predicate("c3", "eq", "v1"))
        self.verify(fragment("What about Kite?", prior=old),
                    delta(edit="replace", filters=[predicate("c3", "eq", "v3")]), dict(edit="add"))
        self.hold(fragment("Also include Kite", prior=old))
        self.hold(fragment("Skip Nimbus", prior=old))
        old["filters"].append(predicate("c3", "ne", "v3"))
        self.hold(fragment("Kite only", prior=old))

    def test_selected_attribute_must_be_connected_to_the_rebound_checkpoint(self):
        ctx = fragment("Show only Lupine", prior=previous(), alternate=True)
        ctx["values"].append(dict(id="v5", column="c7", label="Lupine"))
        self.verify(ctx, delta(edit="add", filters=[predicate("c7", "eq", "v5")]),
                    dict(filters=[predicate("c4", "eq", "v2")]))
        ctx["state"].update(dimensions=["c3"], links=[])
        self.hold(ctx)
        ctx["state"] = None
        self.assertIsNot(rules.inspect(plan.Scope(ctx)).follow, True)

    def test_scope_named_in_the_previous_clause_does_not_qualify_the_new_operand(self):
        for q in ("Retain area but skip Kite", "Preserve area filters and exclude Kite too",
                  "Keep carrier name results but omit Kite"):
            ctx = fragment(q, prior=previous())
            self.verify(ctx, delta(edit="add", filters=[predicate("c3", "ne", "v3")]),
                        dict(filters=[predicate("c4", "ne", "v2")]))
        self.hold(fragment("Keep vehicle results but omit Kite", prior=previous()))

    def test_unresolved_edit_must_not_reuse_an_earlier_answer_or_guess_a_label(self):
        for q in ("Only Lime", "Exclude Lime", "What about Lime?", "Only vehicle Lime",
                  "Only Kite and", "Only Kite or Lime", "Only Kite and Lime", "Keep only Kite and Lime",
                  "Only Kite by unknown", "Kite is not in this", "Only vehicle > Kite", "Only Kite and Lime!"):
            ctx = fragment(q, prior=previous())
            ctx["summary"] = "An earlier reply mentioned Lime"
            ctx["recent"] = ["Only Lime"]
            with self.subTest(q=q):
                self.hold(ctx)
        for q in ("Kite", "Just show Kite", "Only Kite", "Skip Kite", "And for Kite?"):
            with self.subTest(cold=q):
                self.hold(fragment(q))
        ctx = fragment("Only Kite", prior=previous())
        ctx["values"].pop()
        ctx["values"].pop()
        self.hold(ctx)
        ctx = fragment("Keep only Kite", prior=previous())
        ctx["columns"][2]["name"] = "Kite"
        self.hold(ctx)
        ctx = fragment("Only Kite", prior=previous())
        ctx["metrics"][0]["name"] = "Kite"
        self.hold(ctx)

    def test_change_does_not_clobber_a_second_filter_or_invent_a_new_join(self):
        old = previous()
        old["filters"].append(predicate("c3", "eq", "v1"))
        old["measures"].append(measure("c2", "max"))
        for q in ("Switch to Kite", "Use Kite instead", "Change vehicle to Kite"):
            ctx = fragment(q, prior=old)
            right = delta(edit="replace", filters=[predicate("c3", "eq", "v3")])
            self.verify(ctx, right, dict(edit="add"), dict(links=["j1"]), dict(measures=old["measures"][:1]),
                        dict(chart="bar"))
            self.assertEqual(rules.effective_filters(old, [("c3", "eq", "v3")], "replace"),
                             {("c4", "eq", "v2"), ("c3", "eq", "v3")})
        for q in ("Don't show Kite", "Do not include Kite", "vehicle != Kite",
                  "Kite को छोड़कर", "Kite ko hatao"):
            ctx = fragment(q, prior=previous())
            self.verify(ctx, delta(edit="add", filters=[predicate("c3", "ne", "v3")]),
                        dict(filters=[predicate("c3", "eq", "v3")]))

    def test_named_measure_change_is_not_an_unresolved_value_edit(self):
        for q in ("Only certified cycle", "What about certified cycle?"):
            ctx = fragment(q, prior=previous())
            self.verify(ctx, delta(measures=[measure("m1", "metric")]), dict(measures=[]),
                        dict(measures=[measure("c8", "sum")]))

    def test_same_relative_window_in_three_languages_uses_the_supplied_local_date(self):
        for cues, bounds in (
                (("this month", "इस महीने", "iss mahine"), ("2032-02-01", "2032-03-01")),
                (("last quarter", "पिछली तिमाही", "pichhli timahi"), ("2031-10-01", "2032-01-01")),
                (("previous month", "पिछले माह", "pichle mahine"), ("2032-01-01", "2032-02-01")),
                (("previous week", "पिछले हफ्ते", "pichhle hafte"), ("2032-02-16", "2032-02-23")),
                (("last 3 days", "पिछले ३ दिन", "pichhle 3 din"), ("2032-02-27", "2032-03-01"))):
            for prefix, when in zip(("Mean", "औसत", "Ausat"), cues):
                with self.subTest(period=when):
                    ctx = fragment(f"{when} {prefix} batch size")
                    answer = query(measure("c8", "avg"), date="c1", start=bounds[0], end_exclusive=bounds[1])
                    self.verify(ctx, answer, dict(start="", end_exclusive="", date=""),
                                dict(start="2031-01-01"), dict(grain="month"))
                    delta_ = delta(date="c1", start=bounds[0], end_exclusive=bounds[1])
                    self.verify(fragment(when, prior=previous()), delta_,
                                dict(edit="clear"), dict(measures=[measure("c2", "max")]))

    def test_ordinals_and_upcoming_dates_use_disjoint_boundaries(self):
        for period, left, stop in (
                ("third quarter of 2031", "2031-07-01", "2031-10-01"),
                ("2031 4th quarter", "2031-10-01", "2032-01-01"),
                ("1st quarter 2032", "2032-01-01", "2032-04-01"),
                ("farvari 2032", "2032-02-01", "2032-03-01"),
                ("next quarter", "2032-04-01", "2032-07-01"),
                ("next year", "2033-01-01", "2034-01-01"),
                ("next week", "2032-03-01", "2032-03-08"),
                ("पिछले दिन", "2032-02-28", "2032-02-29"),
                ("next day", "2032-03-01", "2032-03-02"),
                ("next 3 days", "2032-03-01", "2032-03-04")):
            ctx = fragment("Maximum batch size for " + period)
            right = query(measure("c8", "max"), date="c1", start=left, end_exclusive=stop)
            with self.subTest(period=period):
                self.verify(ctx, right, dict(start="2032-02-29"), dict(comparison="prior_year"),
                            dict(grain="quarter"))

    def test_relative_comparison_requires_one_matching_width_and_anchor(self):
        for phrase, left, stop, relation in (
                ("this quarter vs last quarter", "2032-01-01", "2032-04-01", "prior_period"),
                ("current month versus prior month", "2032-02-01", "2032-03-01", "prior_period"),
                ("last week versus this week", "2032-02-23", "2032-03-01", "prior_period"),
                ("Q1 2031 versus previous quarter", "2031-01-01", "2031-04-01", "prior_period"),
                ("February 2032 vs previous month", "2032-02-01", "2032-03-01", "prior_period"),
                ("this year vs prior year", "2032-01-01", "2033-01-01", "prior_year")):
            ctx = fragment("Average batch size " + phrase)
            expected = query(measure("c8", "avg"), date="c1", start=left, end_exclusive=stop,
                             comparison=relation)
            self.verify(ctx, expected, dict(comparison="none"), dict(start="2031-12-30"))
        for phrase in ("पिछली तिमाही से तुलना", "pichhli timahi se tulna", "Compare with last quarter"):
            old = previous() | dict(start="2026-10-01", end_exclusive="2027-01-01")
            ctx = fragment(phrase, prior=old)
            self.verify(ctx, delta(date="c1", start="2026-10-01", end_exclusive="2027-01-01",
                                   comparison="prior_period"), dict(start="2032-01-01"), dict(comparison="none"))

    def test_conflicting_or_unavailable_time_phrases_cannot_shed_the_date(self):
        for phrase in ("next 0 days", "last 367 days", "past 21 months", "next 12 weeks", "पिछले ४०० दिन",
                       "next year vs last year", "next quarter and this month", "next week since yesterday",
                       "Q3 2032 vs prior month", "next quarter in 2021", "first quarter",
                       "next 2032-12", "this quarter vs last month", "fifth quarter 2023", "FY2031", "कल",
                       "आज और कल", "for 2031 versus previous quarter", "Q1 2030 or Q2 2031", "this 2 days"):
            with self.subTest(period=phrase):
                self.hold(fragment("Average batch size " + phrase))
        ctx = fragment("पिछले महीने औसत batch size")
        ctx["capabilities"].remove("date")
        self.hold(ctx)
        ctx = fragment("पिछले महीने औसत batch size")
        ctx["columns"].append(dict(ctx["columns"][0], name="settled", id="c9"))
        self.hold(ctx)

    def test_aggregate_only_cannot_replace_the_operand_or_prior_filter(self):
        for text, op in (("Make it a mean", "avg"), ("Now use the minimum instead", "min"),
                         ("What about the count?", "count"), ("Maximum please", "max"),
                         ("अब औसत दिखाओ", "avg"), ("ab nyuntam dikhao", "min")):
            with self.subTest(operation=op):
                ctx = fragment(text, prior=previous())
                wanted = [measure("c8", op)]
                right = delta(measures=wanted)
                self.verify(ctx, right, dict(measures=[]), dict(measures=[measure("c3", "count")]),
                            dict(measures=[measure("c2", "min")]), dict(follow_up=False, source="t1"),
                            dict(edit="clear"), dict(edit="add", filters=[predicate("c3", "ne", "v3")]),
                            dict(dimensions=["c3"]), dict(order="asc"), dict(date="c1", grain="month"))
                self.assertEqual(ctx["state"], previous())

    def test_aggregate_needs_one_authorized_descriptive_operand(self):
        for prior in (None, previous() | dict(measures=[measure("m1", "metric")]),
                      previous() | dict(measures=[measure("t1", "count")]),
                      previous() | dict(measures=[measure("c3", "count")]),
                      previous() | dict(measures=[measure("c8", "avg"), measure("c2", "max")])):
            self.hold(fragment("Use the sum instead", prior=prior))
        self.hold(fragment("Mean and maximum instead", prior=previous()))
        self.hold(fragment("Add a maximum too", prior=previous()))
        self.hold(fragment("Switch to median", prior=previous()))

    def test_an_explicit_metric_edit_keeps_the_authorized_analytical_frame(self):
        for text in ("Use certified cycle instead", "Switch to certified cycle", "Change to certified cycle"):
            ctx = fragment(text, prior=previous())
            answer = delta(measures=[measure("m1", "metric")])
            self.verify(ctx, answer, dict(edit="clear"), dict(follow_up=False, source="t1"),
                        dict(measures=[measure("c2", "max")]), dict(dimensions=["c4"]),
                        dict(start="2031-01-01", end_exclusive="2032-01-01", date="c1"))
            ctx["metrics"][0]["dimensions"].remove("c7")
            self.hold(ctx)
            ctx["metrics"][0].update(dimensions=["c7"], table="t2", date="")
            self.hold(ctx)
        # An independent subject must not be coerced into an edit.
        ctx = fragment("New analysis, average transit hours by area", prior=previous())
        right = query(measure("c2", "avg"), dimensions=["c4"])
        self.verify(ctx, right, dict(follow_up=True))

    def test_terse_period_edits_must_inherit_the_accepted_fields(self):
        for ask in ("2029?", "And in 2029?", "For 2029.", "Now 2029", "Change to 2029",
                    "२०२९ में?", "2029 ke liye?"):
            ctx = fragment(ask, prior=previous())
            old = deepcopy(ctx["state"])
            right = delta(date="c1", start="2029-01-01", end_exclusive="2030-01-01")
            self.verify(ctx, right, dict(follow_up=False, source="t1", measures=old["measures"]),
                        dict(edit="clear"), dict(dimensions=["c4"]), dict(comparison="prior_year"),
                        dict(measures=[measure("c2", "max")]), dict(grain="day"))
            self.assertEqual(ctx["state"], old)
        self.verify(fragment("For 2029-03-21", prior=previous()),
                    delta(date="c1", start="2029-03-21", end_exclusive="2029-03-22"),
                    dict(start="2029-01-01", end_exclusive="2030-01-01"))
        for text in ("Batch size above 2029", "Shipments since 2029", "In fiscal 2029"):
            cue = rules.inspect(plan.Scope(fragment(text, prior=previous())))
            self.assertIsNone(cue.period)

    def test_equally_spelled_calendar_and_threshold_keep_distinct_roles(self):
        for preposition in ("in", "for", "during"):
            ctx = fragment(f"Average batch size {preposition} 2031 with batch size above 2031")
            ctx["values"][3]["label"] = "2031"
            right = query(measure("c8", "avg"), date="c1", start="2031-01-01", end_exclusive="2032-01-01",
                          edit="add", filters=[predicate("c8", "gt", "v4")])
            self.verify(ctx, right, dict(filters=[predicate("c8", "eq", "v4")]),
                        dict(start="", end_exclusive="", date=""), dict(filters=[], edit="inherit"))
        ctx = fragment("Minimum batch size for 2031.5 units")
        self.assertIsNone(rules.inspect(plan.Scope(ctx)).period)

    def test_named_grouping_compared_by_year_and_month(self):
        for ask in ("Compare average transit hours for 2029 with the previous year by vehicle",
                    "Average transit hours in 2029 vs 2028 by vehicle"):
            ctx = fragment(ask)
            right = query(measure("c2", "avg"), dimensions=["c3"], date="c1", comparison="prior_year",
                          start="2029-01-01", end_exclusive="2030-01-01")
            self.verify(ctx, right, dict(comparison="none"), dict(start="2028-01-01"),
                        dict(grain="year"))
        for ask in ("Monthly sum of batch size in 2032", "Sum batch size by month for 2032"):
            ctx = fragment(ask)
            right = query(measure("c8", "sum"), date="c1", grain="month",
                          start="2032-01-01", end_exclusive="2033-01-01")
            self.verify(ctx, right, dict(grain="none"), dict(grain="day"),
                        dict(start="2031-01-01"))
        self.hold(fragment("Average transit hours in 2031 versus 2027"))

    def test_comparison_is_relative_to_accepted_period_not_clock(self):
        prior = previous()
        for text, op in (("Compare that with the previous year", "prior_year"),
                         ("Compare with the preceding period", "prior_period"),
                         ("What was the percentage change?", "percent_change")):
            ctx = fragment(text, prior=prior)
            comparison = delta(date="c1", start=prior["start"], end_exclusive=prior["end_exclusive"], comparison=op)
            self.verify(ctx, comparison, dict(comparison="none"), dict(edit="clear"),
                        dict(start="2031-01-01", end_exclusive="2032-01-01"),
                        dict(measures=[measure("c2", "sum")]))
        no_time = previous() | dict(date="", start="", end_exclusive="")
        self.hold(fragment("Compare that with the preceding period", prior=no_time))

    def test_quarter_and_month_rollover_follow_gregorian_boundaries(self):
        for ask, start, end in (("And last quarter?", "2031-10-01", "2032-01-01"),
                                ("This quarter", "2032-01-01", "2032-04-01"),
                                ("Last month", "2032-01-01", "2032-02-01"),
                                ("पिछले साल", "2031-01-01", "2032-01-01"),
                                ("pichhle saal", "2031-01-01", "2032-01-01")):
            right = delta(date="c1", start=start, end_exclusive=end)
            ctx = fragment(ask, prior=previous())
            self.verify(ctx, right, dict(start="2031-05-20"), dict(edit="clear"), dict(grain="month"))

    def test_compound_group_and_period_edits_preserve_the_measure_and_predicates(self):
        for ask, start, end, comparison in (
                ("Compare that with the previous year by vehicle", "2028-01-01", "2029-01-01", "prior_year"),
                ("By vehicle instead in 2030", "2030-01-01", "2031-01-01", "none"),
                ("Now group by vehicle for last month", "2032-01-01", "2032-02-01", "none"),
                ("Now by vehicle for 2026 versus 2025", "2026-01-01", "2027-01-01", "prior_year")):
            with self.subTest(ask=ask):
                ctx = fragment(ask, prior=previous())
                prior = deepcopy(ctx["state"])
                change = delta(dimensions=["c3"], date="c1", start=start,
                               end_exclusive=end, comparison=comparison)
                self.verify(ctx, change, dict(dimensions=[]), dict(dimensions=["c3", "c7"]),
                            dict(edit="clear"), dict(measures=[measure("c2", "min")]),
                            dict(edit="add", filters=[predicate("c3", "eq", "v1")]),
                            dict(comparison="prior_period"), dict(calculation="running_total"))
                self.assertEqual(ctx["state"], prior)

    def test_group_and_member_changes_cannot_substitute_a_measure_or_new_period(self):
        for ask, op in (("Now group by vehicle and exclude Kite", "ne"),
                        ("For Kite by vehicle instead", "eq")):
            ctx = fragment(ask, prior=previous())
            with self.subTest(ask=ask):
                self.verify(ctx, delta(dimensions=["c3"], edit="add", filters=[predicate("c3", op, "v3")]),
                            dict(measures=[measure("c2", "max")]), dict(dimensions=["c3", "c4"]),
                            dict(date="c1", start="2031-01-01", end_exclusive="2032-01-01"),
                            dict(edit="inherit", filters=[]))

    def test_saved_result_pronouns_do_not_authorize_member_collisions(self):
        for ask, view in (("इनका ग्राफ दिखाओ।", "auto"), ("उनकी तालिका दिखाओ॥", "table"),
                          ("Inka bar chart dikhao", "bar"), ("इनकी तालिका बनाओ।", "table"),
                          ("नतीजों का चार्ट दिखाओ।", "auto"), ("इस उत्तर का ग्राफ बनाओ।", "auto"),
                          ("Unki line graph dikhao", "line")):
            ctx = fragment(ask, prior=previous())
            with self.subTest(ask=ask):
                self.check_tool(ctx, delta(intent="visualize", chart=view),
                                dict(chart="histogram"), dict(source="t2"))
        for label, ask in (("नतीजों", "नतीजों का चार्ट दिखाओ।"), ("Result", "Result ka chart dikhao"),
                           ("उत्तर", "इस उत्तर का ग्राफ दिखाओ।"), ("नतीजे", "नतीजे के चार्ट दिखाओ।"),
                           ("Original Result", "Show graph for Original Result")):
            ctx = fragment(ask, prior=previous())
            ctx["values"].append(dict(id="v5", column="c3", label=label))
            self.check_tool(ctx, delta(intent="clarify", reason="ambiguous"),
                            dict(intent="visualize", reason="none"))

    def test_plural_demonstrative_does_not_override_a_projected_member(self):
        for name, action in (("इनका", "चार्ट बनाओ।"), ("Unki", "table dikhao"),
                             ("उन", "का ग्राफ दिखाओ।"), ("इन्हें", "टेबल में दिखाओ।")):
            ctx = fragment(f"{name} {action}", prior=previous())
            view = "table" if "table" in action or "टेबल" in action else "auto"
            self.check_tool(ctx, delta(intent="visualize", chart=view), dict(chart="histogram"))
            ctx["values"].append(dict(id="v5", column="c3", label=name))
            self.check_tool(ctx, delta(intent="clarify", reason="ambiguous"),
                            dict(intent="visualize", reason="none", chart=view))

    def test_an_additive_grouping_preserves_the_accepted_dimension_list(self):
        for ask in ("Group by vehicle too", "Group by vehicle as well", "Also split by vehicle",
                    "Keep carrier name and group by vehicle", "Retain carrier name and add vehicle",
                    "Preserve carrier name and split by vehicle", "Also group by vehicle",
                    "By carrier name and vehicle"):
            with self.subTest(ask=ask):
                ctx = fragment(ask, prior=previous())
                # The authored projection includes the exact link to the prior dimension.
                right = delta(dimensions=["c7", "c3"], links=["j1"])
                self.verify(ctx, right, dict(dimensions=["c7"]), dict(dimensions=["c3"]),
                            dict(links=["j2"]),
                            dict(dimensions=["c7", "c4", "c3"]), dict(edit="clear"),
                            dict(measures=[measure("c8", "max")]))
                self.assertEqual(ctx["state"], previous())
        for unsupported in ("Keep area and group by vehicle", "Group by vehicle too instead",
                            "Retain carrier name and add unknown subfield"):
            self.hold(fragment(unsupported, prior=previous()))

    def test_period_and_member_edit_does_not_authorize_a_third_change(self):
        for ask in ("Exclude Nimbus and change the year to 2038",
                    "Change the year to 2038 and exclude Nimbus"):
            ctx = fragment(ask, prior=previous())
            right = delta(date="c1", start="2038-01-01", end_exclusive="2039-01-01",
                          edit="add", filters=[predicate("c3", "ne", "v1")])
            with self.subTest(ask=ask):
                self.verify(ctx, right, dict(date="", start="", end_exclusive=""),
                            dict(edit="inherit", filters=[]), dict(dimensions=["c4"]),
                            dict(edit="replace"), dict(measures=[measure("c2", "max")]),
                            dict(filters=[predicate("c3", "eq", "v1")]))
        for incomplete in ("Exclude Nimbus and change the year", "Group by area and change the period",
                           "Switch to February", "Now change to April"):
            self.hold(fragment(incomplete, prior=previous()))

    def test_group_edit_is_distinct_from_adding_a_drill_down(self):
        for ask in ("Now group by vehicle", "By vehicle instead", "Break it down by vehicle"):
            ctx = fragment(ask, prior=previous())
            self.verify(ctx, delta(dimensions=["c3"]), dict(dimensions=["c7"]),
                        dict(measures=[measure("c8", "max")]), dict(edit="clear"),
                        dict(start="2021-01-01", end_exclusive="2022-01-01"))
        ctx = fragment("Drill further into that by vehicle", prior=previous())
        self.assertIn("drill", ctx["capabilities"])
        self.verify(ctx, delta(dimensions=["c3"], calculation="drill"), dict(calculation="none"))

    def test_top_k_explicit_direction_and_exact_membership(self):
        for ask, side, order in (("Top 4 carriers by sum of batch size", "top", "desc"),
                                 ("Bottom 4 carriers by sum of batch size", "bottom", "asc"),
                                 ("Show the 4 highest carriers by sum of batch size", "top", "desc")):
            row = query(measure("c8", "sum"), dimensions=["c7"], links=["j1"], rank=side, limit=4, order=order)
            self.verify(fragment(ask), row, dict(rank="none", limit=0), dict(dimensions=["c3"], links=[]),
                        dict(rank="bottom" if side == "top" else "top"))
        ranked = previous() | dict(rank="top", limit=4, order="desc")
        ctx = fragment("Use the same four groups in 2026", prior=ranked)
        self.verify(ctx, delta(date="c1", start="2026-01-01", end_exclusive="2027-01-01", rank="same"),
                    dict(rank="top", limit=4), dict(rank="none"))
        self.hold(fragment("Use the same four groups in 2026", prior=previous()))
