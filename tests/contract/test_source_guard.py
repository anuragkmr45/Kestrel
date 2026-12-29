import unittest

from checks.source_guard import SENSITIVE, path_rule


class SourceGuard(unittest.TestCase):
    def test_guard(self):
        for path in (
            ".env.production",
            "foo/.ssh/config",
            "archive.sql.gz",
            "id_rsa",
            "data/sales.csv",
            ".private/working.xlsx",
            "src/key.p12",
            "run.HAR",
            "dump.log",
            "weights.safetensors",
        ):
            self.assertIsNotNone(path_rule(path))
        for path in (".env.example", "contracts/openapi.yaml", "src/kestrel/domain/sales.py"):
            self.assertIsNone(path_rule(path))
        for sample in (
            b"postgresql://role:" + b"test@localhost/db",
            b"ghp_" + 30 * b"T",
            b"-----BEGIN " + b"PRIVATE KEY-----",
            b"TEST_API_KEY=" + b"x" * 30,
        ):
            self.assertRegex(sample, SENSITIVE)
        self.assertNotRegex(b"Kestrel-Task-Tracker-Integrated.xlsx", SENSITIVE)
        self.assertNotRegex(b"KESTREL_MOCK_TOKEN=\n", SENSITIVE)
