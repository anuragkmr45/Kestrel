"""Process-local settings for the isolated K27 server. Never import as production configuration."""

import os
import secrets
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlencode

from superset.utils.log import AbstractEventLogger


class DiscardEvents(AbstractEventLogger):
    # Superset action records can contain query strings. Report only fixed lab outcomes.
    def log(self, *args, **kwargs):
        pass


_root = Path(os.environ.get("PGHOST", ""))
if os.environ.get("KESTREL_BI") == "compose_synthetic":
    _metadata = Path("/run/kestrel/bi")
    _warehouse = Path("/run/kestrel/warehouse")
    if os.geteuid() != 1000 or any(
        p.stat().st_uid != 999
        or p.is_symlink()
        or p.stat().st_mode & 0o022
        or not (p / ".s.PGSQL.54717").is_socket()
        for p in (_metadata, _warehouse)
    ):
        raise RuntimeError("Private database mounts required")
    SECRET_KEY = Path("/run/kestrel/bi-private/key").read_text()
    if len(SECRET_KEY) < 64:
        raise RuntimeError("Missing BI identity")
elif (
    os.environ.get("KESTREL_BI") != "disposable"
    or not _root.is_absolute()
    or _root.is_symlink()
    or not _root.name.startswith("kestrel-pg-")
    or _root.stat().st_mode & 0o077
    or _root.stat().st_uid != os.getuid()
    or not (_root / "cluster" / "postmaster.pid").is_file()
    or os.environ.get("PGPORT") != "54717"
):
    raise RuntimeError("Private synthetic cluster required")
else:
    _metadata = _warehouse = _root
    SECRET_KEY = secrets.token_urlsafe(64)


def _socket(root):
    return urlencode({"host": str(root), "port": 54717, "connect_timeout": 4})


SQLALCHEMY_DATABASE_URI = "postgresql+psycopg2://k_bi_meta@/kestrel_bi_meta?" + _socket(_metadata)
KESTREL_SOURCE = "postgresql+psycopg2://k_bi_reader@/kestrel_warehouse?" + _socket(_warehouse)
SQLALCHEMY_ENGINE_OPTIONS = {"pool_size": 2, "max_overflow": 1, "pool_timeout": 3}
JWT_ACCESS_TOKEN_EXPIRES = timedelta(minutes=3)
EVENT_LOGGER = DiscardEvents()
SESSION_COOKIE_SECURE = True
SESSION_COOKIE_SAMESITE = "Strict"
RATELIMIT_ENABLED = True
RATELIMIT_STORAGE_URI = "memory://"
ROW_LIMIT = 50
SQL_MAX_ROW = 50
PREVENT_UNSAFE_DB_CONNECTIONS = True
PUBLIC_ROLE_LIKE = None
SHOW_STACKTRACE = False
