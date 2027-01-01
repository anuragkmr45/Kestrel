import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from checks.isolated_pg import GIB, check_disk, isolated_env, private_cluster, run


class DisposableCluster(unittest.TestCase):
    def test_protect_reserve(self):
        check_disk(30 * GIB)
        with self.assertRaises(RuntimeError):
            check_disk(30 * GIB - 1)

    def test_no_ambient_pg_endpoint(self):
        overrides = dict.fromkeys(
            ("PGUSER", "PGHOST", "PGHOSTADDR", "PGSERVICE", "PGDATABASE", "PGPASSWORD", "PGOPTIONS"),
            "untrusted",
        )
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

    @patch("subprocess.check_output", return_value="pg_ctl (PostgreSQL) 17.6")
    @patch("subprocess.run")
    def test_retain_only_a_private_fresh_operator_cluster(self, command, version):
        with TemporaryDirectory(dir="/tmp") as tmp:
            parent = Path(tmp).resolve()
            parent.chmod(0o755)
            with self.assertRaises(PermissionError), private_cluster(Path("."), retain_under=parent):
                self.fail("public directory accepted")
            command.assert_not_called()
            parent.chmod(0o700)
            with (
                patch("checks.isolated_pg.check_disk"),
                patch("checks.isolated_pg.init_peer_roles"),
                private_cluster(Path("."), retain_under=parent) as (env, _),
            ):
                path = Path(env["PGHOST"])
                self.assertEqual(path.parent, parent)
                self.assertEqual(path.stat().st_mode & 0o777, 0o700)
                (path / "retained").touch()
            command.reset_mock()
            with self.assertRaises(PermissionError), private_cluster(Path("."), retain_under=parent):
                self.fail("retained cluster reused")
            command.assert_not_called()
            self.assertTrue((path / "retained").is_file())
