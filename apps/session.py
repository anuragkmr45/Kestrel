"""Issue one brief synthetic development session through the API's private operator socket."""

import asyncio
import os
import re
import socket
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from apps.qa_load import roster
from src.kestrel.deployment import require_runtime


def operator_path():
    test = os.environ.get("KESTREL_QA_PROJECT")
    if test is None:
        return Path("/tmp/kestrel-operator.sock")
    if not re.fullmatch(r"kestrel-qa-[0-9a-f]{16}", test):
        raise RuntimeError("Isolated QA project required")
    return Path("/run/kestrel/qa/operator.sock")


OPERATOR = operator_path()
SUBJECTS = {profile.role: profile.subject for profile in roster()} or {
    "analyst": "synthetic-india",
    "viewer": "synthetic-viewer",
    "regional": "synthetic-regional",
    "steward": "synthetic-data-steward",
    "administrator": "synthetic-administrator",
}


@asynccontextmanager
async def operator(identity):
    require_runtime(11001)

    async def emit(reader, writer):
        try:
            async with asyncio.timeout(4):
                action = (await reader.readuntil(b"\n"))[:-1].decode("ascii")
                token = identity.issuer.issue(SUBJECTS[action])
                await identity(token, "listThreads")
                writer.write(token.encode("ascii"))
                await writer.drain()
        except Exception:
            # Closed socket, disabled subject or malformed role. Never include inputs in a log.
            return
        finally:
            writer.close()

    server = await asyncio.start_unix_server(emit, path=OPERATOR, limit=32, backlog=8)
    OPERATOR.chmod(0o600)
    async with server:
        yield


def issue(role):
    require_runtime(11001)
    if (
        role not in SUBJECTS
        or not OPERATOR.is_socket()
        or OPERATOR.is_symlink()
        or OPERATOR.stat().st_uid != os.getuid()
    ):
        raise PermissionError("Development session unavailable")
    with socket.socket(socket.AF_UNIX) as channel:
        channel.settimeout(5)
        channel.connect(str(OPERATOR))
        channel.sendall(role.encode("ascii") + b"\n")
        line = channel.makefile("rb").read(4097)
        if len(line) > 4096 or line.count(b".") != 2:
            raise PermissionError("No active access")
        return line.decode("ascii")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Supply one synthetic identity")
    try:
        # stdout of this explicit operator CLI only. The API itself never prints a credential.
        print(issue(sys.argv[1]))
    except Exception:
        raise SystemExit("No active development session") from None
