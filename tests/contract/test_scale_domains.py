import unittest

from checks.scale_domains import PROFILE, run, stub_tokens


class ScaleLimits(unittest.TestCase):
    def test_stub_boundary(self):
        limit = PROFILE["allocations"]["schema"]
        self.assertEqual(stub_tokens("x" * (limit - 2)), limit)
        with self.assertRaisesRegex(ValueError, "schema_cap"):
            stub_tokens("₹" * (limit // 3 + 1))

    def test_unapproved_size_never_opens_connection(self):
        with self.assertRaisesRegex(ValueError, "fixture_size"):
            run("facts", 10**10)

