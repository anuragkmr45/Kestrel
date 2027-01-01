import csv
import unittest
from unittest.mock import patch

from deploy.windows import pilot_gates as gates


class PilotGates(unittest.TestCase):
    def setUp(self):
        path = gates.peer.ROOT / "planning" / "Backlog.csv"
        with path.open(encoding="utf-8-sig", newline="") as f:
            self.rows = [r for r in csv.DictReader(f) if int(r["Phase"]) <= 5]
        self.done = {host: {r["ID"]: "verified" for r in self.rows if r["Machine"] in machines}
                     for host, machines in gates.peer.ROLES.items()}

    def test_direct_and_transitive_requirements_on_both_hosts(self):
        for action in gates.ACTIONS:
            self.assertEqual(gates.missing(action, self.rows, self.done), [])
        self.done["gpu"]["R05"] = "blocked"
        self.done["mac"]["K12"] = "working"
        self.assertEqual(gates.missing("K19", self.rows, self.done), ["K12/mac", "R05/gpu"])
        self.assertEqual(gates.missing("K21", self.rows, self.done), ["K12/mac", "R05/gpu"])
        self.assertEqual(gates.missing("K27", self.rows, self.done), ["K12/mac", "R05/gpu"])

    def test_endpoint_and_challenger_not_released_early(self):
        self.done["gpu"].pop("K19")
        self.done["mac"].pop("R08")
        self.done["mac"].pop("R11")
        self.done["gpu"].pop("K25")
        self.assertEqual(gates.missing("R08", self.rows, self.done), ["K19/gpu"])
        self.assertEqual(gates.missing("K21", self.rows, self.done), ["K19/gpu", "R08/mac"])
        self.assertEqual(gates.missing("K26", self.rows, self.done),
                         ["K19/gpu", "K25/gpu", "R08/mac", "R11/mac"])
        self.assertEqual(gates.missing("K27", self.rows, self.done), [])

    def test_mac_interruption_support_inherits_both_state_and_model_checks(self):
        self.assertNotIn("K24", gates.ACTIONS)
        self.assertNotIn("K24", self.done["gpu"])
        self.assertEqual(gates.missing("K24", self.rows, self.done), [])
        for key, who in (("K21", "gpu"), ("K23", "gpu"), ("R09", "gpu"), ("R09", "mac"), ("R10", "mac")):
            self.done[who][key] = "working"
        self.assertEqual(gates.missing("K24", self.rows, self.done),
                         ["K21/gpu", "K23/gpu", "R09/gpu", "R09/mac", "R10/mac"])
        for task in ("K01", "K14", "K31", "K37"):
            with self.assertRaisesRegex(ValueError, "unassigned_action"):
                gates.prerequisites(task, self.rows)

    def test_private_drafts_and_persistent_writes_have_distinct_requirements(self):
        self.done["mac"].pop("K15")
        self.done["gpu"].pop("K27")
        self.assertEqual(gates.missing("K28", self.rows, self.done), ["K15/mac", "K27/gpu"])
        self.done["mac"].pop("K28")
        self.done["gpu"].pop("R12")
        self.done["mac"].pop("K29")
        self.assertEqual(gates.missing("R12", self.rows, self.done), ["K15/mac", "K27/gpu", "K28/mac"])
        self.assertEqual(gates.missing("K30", self.rows, self.done),
                         ["K15/mac", "K27/gpu", "K28/mac", "K29/mac", "R12/gpu"])

    def test_human_checks_both_verified_statuses_and_an_exact_reviewed_tip(self):
        import json

        head, mac = "a" * 40, "b" * 40
        def git(*args):
            if args[0] == "rev-parse":
                return mac.encode()
            role = args[2].split("/")[1]
            return json.dumps({key: {"state": value} for key, value in self.done[role].items()}).encode()

        with (patch.object(gates, "check", return_value=(head, mac)) as gate,
              patch.object(gates.peer, "git", side_effect=git),
              patch.object(gates.peer, "gpu_commit", return_value=head)):
            self.assertEqual(gates.human(), (head, mac))
            gate.assert_called_once_with("K34")
            for host, task in (("mac", "K34"), ("gpu", "K21"), ("mac", "K24"), ("gpu", "R08")):
                with (patch.dict(self.done[host], {task: "working"}),
                      self.assertRaisesRegex(ValueError, "human_prerequisites")):
                    gates.human()
            with (patch.object(gates.peer, "git", return_value=b"c" * 40),
                  self.assertRaisesRegex(ValueError, "review_required")):
                gates.human()
            with (patch.object(gates.peer, "gpu_commit", return_value="c" * 40),
                  self.assertRaisesRegex(ValueError, "human_heads_changed")):
                gates.human()

    def test_bad_task_plan_and_wrong_branch_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "unassigned_action"):
            gates.missing("K01", self.rows, self.done)
        with self.assertRaisesRegex(ValueError, "missing_or_unordered"):
            gates.missing("K19", self.rows[::-1], self.done)
        with (patch.object(gates.peer, "git", return_value=b"main") as git,
              self.assertRaisesRegex(ValueError, "wrong_branch")):
            gates.check("K19")
        git.assert_called_once_with("branch", "--show-current")
