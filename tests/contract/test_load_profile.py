import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from apps.monitor import workload
from apps.qa_load import STAGES, owners, roster, seed
from scripts.portable.images import USERS, locked_services, release
from scripts.validation.load_fixture import pinned_builds, stage


class LoadProfiles(unittest.TestCase):
    def setUp(self):
        self.env = {
            "KESTREL_QA_PROJECT": "kestrel-qa-" + "b" * 16,
            "KESTREL_QA_USERS": "20",
            "KESTREL_RUNTIME": "compose_synthetic",
            "KESTREL_DATA_CLASS": "synthetic_only",
            "KESTREL_ENVIRONMENT": "development",
            "KESTREL_OBSERVE": "local",
            "INFERENCE_MODE": "mock",
        }

    def test_default_and_missing_selector(self):
        with patch.dict(os.environ, {}, clear=True), patch("apps.migrate.admin") as open_db:
            self.assertEqual(roster(), ())
            with self.assertRaises(RuntimeError):
                seed()
            open_db.assert_not_called()
            with self.assertRaises(ValueError):
                workload(SimpleNamespace(name="k_api"), tuple(range(4)))

    def test_distinct_scoped_users(self):
        for count in STAGES:
            with patch.dict(os.environ, self.env | {"KESTREL_QA_USERS": str(count)}, clear=True):
                self.assertEqual(len(set(owners())), count)
                self.assertEqual(len({p.subject for p in roster()}), count)
                self.assertTrue(all(p.role.startswith("load-") for p in roster()))
                with self.assertRaises(ValueError):
                    workload(SimpleNamespace(name="k_worker"), owners()[:-1])

    def test_refuse_non_qa_or_unsupported_users(self):
        for key, values in {
            "KESTREL_QA_PROJECT": ["kestrel-mac", "kestrel-qa-a", "../project"],
            "KESTREL_QA_USERS": ["-1", "0", "01", "2", "21", "100", "5.0", "1\n", ""],
            "KESTREL_DASHBOARDS": ["disposable"],
            "INFERENCE_MODE": ["remote"],
            "KESTREL_OBSERVE": ["off"],
            "KESTREL_DATA_CLASS": ["unknown"],
            "KESTREL_RUNTIME": ["native"],
            "KESTREL_ENVIRONMENT": ["production"],
        }.items():
            for value in values:
                with (
                    self.subTest(key=key, value=value),
                    patch.dict(os.environ, self.env | {key: value}, clear=True),
                    patch("apps.migrate.admin") as db,
                ):
                    with self.assertRaises(RuntimeError):
                        seed()
                    db.assert_not_called()

    def test_missing_build_prevents_provisioning_before_the_first_qa_service(self):
        for position in range(3):
            with (
                patch("scripts.validation.load_fixture.engine"),
                patch(
                    "scripts.validation.load_fixture.present", side_effect=[True] * position + [False]
                ),
                patch("scripts.validation.load_fixture.disposable") as create,
                self.assertRaisesRegex(RuntimeError, "missing approved local build"),
                stage(1),
            ):
                self.fail("entered a mixed-version project")
            create.assert_not_called()

    def test_qa_images_bound_to_same_reviewed_builds(self):
        doc = release()
        with (
            patch("scripts.validation.load_fixture.engine"),
            patch("scripts.validation.load_fixture.present", return_value=True) as check,
        ):
            roles = pinned_builds()
        for role in ("api", "postgres", "web"):
            check.assert_any_call(doc["images"][role]["index"], USERS[role])
        for name in ("api", "worker", "mock", "migrate"):
            self.assertEqual(roles[name], doc["images"]["api"]["index"])
        self.assertEqual(roles["web"], doc["images"]["web"]["index"])
        config = locked_services(roles)
        self.assertNotIn(b"kestrel-local", config)
        self.assertEqual(config.count(b"pull_policy: never"), len(roles))
        for key, ref in (("api\n", roles["api"]), ("api", "local:latest")):
            with self.assertRaises(ValueError):
                locked_services({key: ref})

    def test_no_unbounded_or_boolean_stage(self):
        with patch("scripts.validation.load_fixture.disposable") as create:
            for value in (True, 0, 3, 20.0, 21, "5"):
                with self.assertRaises(RuntimeError), stage(value):
                    self.fail()
            create.assert_not_called()
