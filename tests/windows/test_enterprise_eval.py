"""Check development references, analytical scoring and measurement integrity on CPU."""
from collections import Counter
from copy import deepcopy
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
