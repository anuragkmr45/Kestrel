"""Synthetic K32 coverage checks. No browser sessions, live credentials or peer execution."""
from copy import deepcopy
from hashlib import sha256
import unittest
from unittest.mock import patch

from deploy.windows import browser_review as browser


def example():
    paths = {"/page" + str(i): {"get": {"operationId": "page" + str(i), "responses": {"200": {}}}}
             for i in range(13)}
    paths["/dashboards/{dashboard_id}"] = {"get": {"operationId": "getDashboard", "responses": {"200": {}}}}
    paths["/dashboards/{dashboard_id}/revisions"] = {
        "post": {"operationId": "reviseDashboard", "responses": {"202": {}}}}
    return dict(paths=paths, base="/v1")


class BrowserReview(unittest.TestCase):
    def test_ambiguous_path_missing_operation_and_wrong_revision_status(self):
        spec = example()
        self.assertEqual(len(browser.routes(spec)), 15)
        for field in ("missing", "status", "collision", "name", "version"):
            changed = deepcopy(spec)
            paths = changed["paths"]
            if field == "missing":
                paths.pop("/page1")
            elif field == "status":
                paths["/dashboards/{dashboard_id}/revisions"]["post"]["responses"] = {"200": {}}
            elif field == "collision":
                paths["/dashboards/{other_id}"] = paths.pop("/page1")
            elif field == "name":
                paths["/page1"]["get"]["operationId"] = "page2"
            else:
                changed["base"] = "/v2"
            with self.subTest(field=field), self.assertRaises(ValueError):
                browser.routes(changed)

    def test_both_private_routes_have_client_and_test_ownership(self):
        wire = browser.routes(example())
        data = "operation,handler,client,test,owner,acceptance\n" + "".join(
            f"{k},{k},{k},test_{k}," + ("BI+BE+UI,K32" if k in browser.BI else "BE+UI,K18") + "\n" for k in wire)
        self.assertEqual(browser.check_index(wire, data.encode()), {200: 14, 202: 1})
        for edited in (data.replace("K32", "K18", 1), data.replace("test_getDashboard", "missing"),
                       data.replace("BI+BE+UI", "BE+UI"), data.replace("reviseDashboard", "getDashboard"),
                       data + data.splitlines()[1]):
            with self.assertRaises(ValueError):
                browser.check_index(wire, edited.encode())

    def test_case_labels_are_unique_within_the_reviewed_task(self):
        header = b"case_id,run_id,fixture_revision,role_class,unexpected_effects,observed_result_ref,verdict\n"
        cases = (b"K32,mac-workspace-01,MAC-K32-001,synthetic,0,docs/deployment/compose-drafts.md,PASS trial\n"
                 b"K32,mac-journey-01,sales-critical-v1,synthetic,0,parallel/mac/handoffs/K32.md,PASS trial\n")
        unrelated = b"K18,mac-journey-01,sales-critical-v1,synthetic,0,another_report,PASS earlier\n"
        with patch.object(browser, "PIN", sha256(b"report").hexdigest()):
            browser.observed_cases(b"report", header + unrelated + cases)
            with self.assertRaisesRegex(ValueError, "browser_report"):
                browser.observed_cases(b"changed", header + cases)
            for invalid in (b"", cases * 2, cases.replace(b",0,", b",1,"), cases.replace(b"PASS", b"HOLD")):
                with self.assertRaises(ValueError):
                    browser.observed_cases(b"report", header + unrelated + invalid)

    def test_fixed_membership_replay_denial_and_missing_month_are_independent(self):
        rows, fresh = browser.tile_review.series()
        months = [["2025-01-01", "0.00", "280.00", "-1"], ["2025-02-01", None, None, None]] + [
            [f"2025-{n:02d}-01", None, None, None] for n in range(3, 13)]
        good = dict(T1=dict(total="400.00"), T2=dict(rows=months), T5=dict(tile_rows=rows),
                    T6=dict(outcome="denied", preserved_state="T5", disclosed_values=[], effects=[]),
                    T7=dict(rows=deepcopy(months), state_from="T2", effects=["fork"]),
                    edit=dict(tile_rows=rows), fresh=dict(rows=fresh))
        self.assertEqual(browser.controls(good), dict(months=12, matched_values=10))
        for turn, delta in (("T6", dict(effects=["write"])), ("T6", dict(disclosed_values=[1])),
                            ("T7", dict(rows=months[:-1])), ("T7", dict(state_from="T4")),
                            ("T5", dict(tile_rows=rows[::-1])), ("fresh", dict(rows=rows))):
            with self.assertRaises(ValueError):
                browser.controls({**good, turn: {**good[turn], **delta}})
        for turn in ("T2", "T7"):
            good[turn]["rows"][1][1] = "0.00"
        with self.assertRaisesRegex(ValueError, "monthly"):
            browser.controls(good)
