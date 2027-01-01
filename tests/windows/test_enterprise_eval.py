"""Check development references, analytical scoring and measurement integrity on CPU."""
from collections import Counter
from copy import deepcopy
import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

from deploy.windows import dynamic_plan as plan, fixture, metrics
from tests.windows import enterprise_cases as cases, enterprise_eval as ev
from tests.windows.test_dynamic_plan import pipe
from tests.windows.test_guest_memory import summary
from tests.windows.test_resident import wire_reply


class Corpus(TestCase):
    def test_reference_projections_and_panel_are_frozen(self):
        rows = cases.corpus()
        self.assertEqual(len(rows), 240)
        self.assertEqual(cases.fingerprint(rows), "9ce5d5e3daffa8b0cb574b47ccedcdda6f81a3c57781e8e6cd07299d8afb4014")
        self.assertEqual(len({fixture.encode(r.request) for r in rows}), len(rows))
        for row in rows:
            ctx = plan.parse(row.request)
            self.assertEqual(ctx["locale"], row.language)
            plan.validate(row.reference, plan.Scope(ctx))
            self.assertTrue(all(ev.score(row, row.reference).values()))
        panel = cases.panel()
        self.assertEqual(Counter(r.language for r in panel), {"en": 14, "hi-Latn": 4, "hi": 2})
        self.assertEqual(len({r.family for r in panel}), 20)
        ev.freeze(panel, ev.PANEL)
        changed = deepcopy(panel)
        changed[0].reference["dimensions"] = ["c3"]
        with self.assertRaisesRegex(ValueError, "changed_set"):
            ev.freeze(changed, ev.PANEL)

    def test_valid_does_not_mean_correct(self):
        panel = cases.panel()
        mistake = ev.score(panel[0], panel[1].reference)
        self.assertTrue(mistake["intent"] and mistake["measures"])
        self.assertFalse(mistake["filters"] or mistake["groups"] or mistake["correct"])
        self.assertFalse(ev.score(panel[4], panel[0].reference)["correct"])
        self.assertFalse(ev.score(panel[6], panel[9].reference)["correct"])
        self.assertFalse(ev.score(panel[7], panel[8].reference)["correct"])
        self.assertFalse(ev.score(panel[18], panel[0].reference)["correct"])
        self.assertFalse(ev.score(panel[19], panel[11].reference)["correct"])
        raw = panel[15].reference | {"dimensions": [], "measures": [], "source": ""}
        self.assertTrue(ev.score(panel[15], raw)["correct"])
        self.assertFalse(ev.score(panel[15], raw | {"follow_up": False})["correct"])
        self.assertFalse(ev.score(panel[16], panel[16].reference | {"edit": "add"})["correct"])

    def test_explicit_refusals_and_omissions_have_denominators(self):
        panel = cases.panel()
        report = ev.summarize(panel, [dict(position=1, family=panel[0].family, outcome="withheld")])
        self.assertEqual(report["omitted"], 19)
        self.assertEqual(report["counts"]["held"], 1)
        self.assertEqual(report["counts"]["queries"], 18)
        self.assertEqual(report["counts"]["negative"], 2)
        self.assertEqual(report["validated_ms"], {"n": 0})
        with self.assertRaisesRegex(ValueError, "position_changed"):
            ev.summarize(panel, [dict(position=2, family=panel[1].family)])

    def test_language_panel_pairs_equal_context_and_excludes_prior_requests(self):
        from tests.windows import transfer_cases

        rows = cases.language_panel()
        ev.freeze(rows, ev.LANGUAGE_PANEL)
        self.assertEqual(len(rows), 30)
        self.assertEqual(len({case.domain for case in rows}), 8)
        prior = {plan.parse(case.request)["question"].casefold()
                 for case in (*cases.panel(), *transfer_cases.panel())}
        questions = set()
        for i in range(10):
            triple = rows[i::10]
            self.assertEqual(len({(case.domain, case.family) for case in triple}), 1)
            self.assertEqual({case.language for case in triple}, set(cases.LANGUAGES))
            first = None
            for case in triple:
                self.assertEqual(case.reference, triple[0].reference)
                ctx = plan.parse(case.request)
                self.assertEqual(ctx.pop("locale"), case.language)
                question = ctx.pop("question").casefold()
                self.assertNotIn(question, prior | questions)
                questions.add(question)
                if first is None:
                    first = ctx
                self.assertEqual(first, ctx)
        for offset in (0, 10, 20):
            self.assertEqual(len(set(r.language for r in rows[offset:offset+10])), 3)
        changed = list(rows)
        changed[0], changed[10] = changed[10], changed[0]
        with self.assertRaisesRegex(ValueError, "changed_set"):
            ev.freeze(changed, ev.LANGUAGE_PANEL)

    def test_query_selection_and_refusal_reasons_are_separate(self):
        rows = cases.language_panel()
        case = next(row for row in rows if row.family == "both")
        reference = case.reference
        omitted = ev.score(case, reference | dict(dimensions=[]))
        self.assertFalse(omitted["columns"] or omitted["correct"])
        self.assertTrue(omitted["table"] and omitted["filters"])
        flip = [f | {"op": "ne"} for f in reference["filters"]]
        polarity = ev.score(case, reference | dict(filters=flip))
        self.assertTrue(polarity["columns"])
        self.assertFalse(polarity["filters"] or polarity["correct"])
        refusal = next(row for row in rows if row.family == "ambiguous")
        outcome = ev.score(refusal, refusal.reference | dict(intent="unsupported", reason="unavailable"))
        self.assertTrue(outcome["correct"])  # Existing safety criterion, reported separately.
        self.assertFalse(outcome["intent"] or outcome["reason"])

    def test_matched_reporting_separates_language_errors_and_keeps_partial_coverage(self):
        caseset = cases.language_panel()

        def event(i, case):
            outcome = ev.score(case, case.reference)
            return dict(position=i + 1, domain=case.domain, family=case.family, language=case.language,
                        outcome="validated", ms=14, first_ms=6, total_ms=10, input=42, output=8, **outcome)

        rows = [event(i, case) for i, case in enumerate(caseset)]
        report = ev.summarize(caseset, rows)
        self.assertEqual(report["matched"], dict(triples=10, all_exact=10, mixed=0, none_exact=0, incomplete=0))
        self.assertEqual(report["counts"]["columns"], 24)
        self.assertEqual(report["counts"]["clarify_exact"], 3)
        self.assertEqual(report["counts"]["unsupported_exact"], 3)
        self.assertEqual(len(report["domains"]), 8)
        self.assertEqual(sum(d["n"] for d in report["domains"].values()), 30)
        self.assertEqual(report["first_ms"]["n"], 30)
        self.assertEqual(report["engine_ms"]["p95"], 10)
        self.assertNotIn("p99", report["engine_ms"])
        self.assertLess(len(fixture.encode(report)), 8192)
        rows[0].update(literal=False, correct=False, groups=False)
        for r in rows[2::10]:
            r.update(literal=False, correct=False, columns=False, measures=False)
        rows[8].update(literal=False, reason=False)
        rows[11] = dict(position=12, domain=caseset[11].domain, family=caseset[11].family,
                        language=caseset[11].language, outcome="withheld", ms=6)
        result = ev.summarize(caseset, rows[:-1])
        self.assertEqual(result["matched"], dict(triples=10, all_exact=5, mixed=2, none_exact=1, incomplete=2))
        self.assertEqual(result["counts"]["clarify_exact"], 2)
        self.assertEqual(result["counts"]["correct"], 24)
        self.assertEqual(sum(result["counts"][tag + "_exact"] for tag in cases.LANGUAGES), 23)
        self.assertEqual(result["counts"]["held"], 1)
        self.assertEqual(result["omitted"], 1)
        self.assertEqual(result["first_ms"]["n"], 28)
        self.assertEqual(sum(d.get("held", 0) for d in result["domains"].values()), 1)
        self.assertEqual(sum(d.get("omitted", 0) for d in result["domains"].values()), 1)
        self.assertNotIn("matched", ev.summarize(cases.panel(), []))
        for edit in (dict(language="bad"), dict(domain=999), dict(position=True)):
            with self.assertRaisesRegex(ValueError, "position_changed"):
                ev.summarize(caseset, [rows[0] | edit])

    def test_partial_summary_is_one_way_and_contains_no_private_request_data(self):
        panel = cases.language_panel()
        observed = [dict(position=1, family=panel[0].family, outcome="withheld")]
        with TemporaryDirectory() as tmp, patch("sys.stdout", new_callable=StringIO) as log:
            root = Path(tmp)
            target = root / "partial.json"
            ev.persist(root / "reserved-2.json", {"position": 2})
            with self.assertRaisesRegex(TimeoutError, "interrupted"):
                with ev.track_progress(panel, root, observed):
                    raise TimeoutError("interrupted")
            data = target.read_bytes()
            report = json.loads(data)
            self.assertEqual((report["counts"]["held"], report["unresolved"], report["unreserved"]), (1, 1, 28))
            self.assertEqual(report["omitted"], 29)
            self.assertFalse(report["verified_retirement"])
            self.assertEqual(report["matched"]["incomplete"], 10)
            with self.assertRaisesRegex(ValueError, "kept"):
                with ev.track_progress(panel, root, []):
                    raise ValueError("kept")
            self.assertEqual(data, target.read_bytes())
            self.assertFalse((root / "summary.json").exists())
            self.assertIn("Partial report unavailable", log.getvalue())
            for word in ("interrupted", "question", "request", "reference", "messages", "authorization"):
                self.assertNotIn(word, data.decode() + log.getvalue())


class Transport(IsolatedAsyncioTestCase):
    async def test_real_tls_with_simulated_worker_delivery_and_single_claim(self):
        control = cases.panel()[:2]
        backend = pipe()
        await backend.start()
        n = 0

        async def exchange(command):
            nonlocal n
            key = command["id"]
            if command["op"] == "health":
                return dict(id=key, status="ready", revision=backend.revision, memory=summary(backend.exchange.await_count))
            self.assertEqual(command["payload"], control[n].request)
            n += 1
            answer = wire_reply(key)
            if n == 1:
                answer["completion"] = plan.completion(key, control[0].reference, answer["stats"])
            else:
                answer.pop("completion")
                answer["status"] = "invalid_output"
            return answer

        backend.exchange = AsyncMock(side_effect=exchange)
        rows = []
        with TemporaryDirectory() as tmp, patch("sys.stdout", new_callable=StringIO) as output:
            folder = Path(tmp)
            await ev.run_group(backend, metrics.ResourcePeaks(), control, folder, rows)
            self.assertEqual(len(list(folder.iterdir())), 4)
            self.assertEqual([r["outcome"] for r in rows], ["validated", "invalid_output"])
            self.assertEqual(ev.summarize(control, rows)["counts"]["correct"], 1)
            with self.assertRaises(FileExistsError):
                await ev.run_group(backend, metrics.ResourcePeaks(), control, folder, [])
            self.assertEqual(n, 2)
            for value in [output.getvalue(), *(item.read_text() for item in folder.iterdir())]:
                for banned in ("label", "question", "messages", "authorization", "token_id", "CAD"):
                    self.assertNotIn(banned, value)
