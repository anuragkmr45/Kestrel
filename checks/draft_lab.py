"""Run the K28 synthetic integration only against a new isolated PostgreSQL cluster."""

import os
import sys

from checks.install import ROOT
from checks.isolated_pg import disposable

if __name__ == "__main__":
    os.umask(0o077)
    with disposable(ROOT / ".private/pg17/bin", bi=True) as (_, invoke):
        invoke(sys.executable, "-B", "-m", "checks.install")
        invoke(sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests/bi", "-v")
