import os
from pathlib import Path
import unittest
from unittest.mock import patch

from checks.isolated_pg import GIB, check_disk, isolated_env, run


class DisposableCluster(unittest.TestCase):
    def test_protect_reserve(self):
        check_disk(30 * GIB)
        with self.assertRaises(RuntimeError):
            check_disk(30 * GIB - 1)

    def test_no_ambient_pg_endpoint(self):
        overrides = dict.fromkeys(("PGUSER", "PGHOST", "PGHOSTADDR", "PGSERVICE",
                                   "PGDATABASE", "PGPASSWORD", "PGOPTIONS"), "untrusted")
        with patch.dict(os.environ, overrides):
            env = isolated_env(Path("/tmp/private"))
        self.assertEqual(env["PGHOST"], "/tmp/private")
        self.assertEqual(env["PGDATABASE"], "postgres")
        self.assertFalse(any(env.get(k) == "untrusted" for k in overrides))

    @patch("subprocess.check_output", return_value="pg_ctl (PostgreSQL) 18.1")
    @patch("subprocess.run")
    def test_reject_other_version_before_creation(self, command, version):
        with self.assertRaisesRegex(RuntimeError, "PostgreSQL 17"):
            run(Path("."), False)
        command.assert_not_called()
