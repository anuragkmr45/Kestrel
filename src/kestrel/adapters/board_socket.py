"""In-project BI adapter. The client transmits references only. No bearer, chart body or SQL."""

import os
import re
import socket
import stat
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import ValidationError

from ..domain.dashboard import Binding, Conflict, Pending, Receipt, Strict

SOCKET = Path("/run/kestrel/bi-internal/adapter.sock")
LAB = "disposable"


class Call(Strict):
    verb: Literal["binding", "issue", "observe", "verify"]
    policy: UUID
    marker: UUID | None = None
    lease: UUID | None = None


def mode():
    value = os.environ.get("KESTREL_DASHBOARDS", "off")
    if value == "off":
        return None
    if (
        value != LAB
        or not re.fullmatch(r"kestrel-qa-[0-9a-f]{16}", os.environ.get("KESTREL_DRAFT_PROJECT", ""))
        or os.environ.get("KESTREL_RUNTIME") != "compose_synthetic"
        or os.environ.get("KESTREL_DATA_CLASS") != "synthetic_only"
    ):
        raise RuntimeError("Unqualified dashboard profile")
    return Client()


def exchange(call: Call):
    try:
        info = SOCKET.lstat()
        if (
            info.st_uid != 11001
            or info.st_gid != 11002
            or info.st_mode & 0o007
            or not stat.S_ISSOCK(info.st_mode)
        ):
            raise PermissionError
        with socket.socket(socket.AF_UNIX) as peer:
            peer.settimeout(10)
            peer.connect(str(SOCKET))
            peer.sendall(call.model_dump_json().encode() + b"\n")
            with peer.makefile("rb") as stream:
                data = stream.readline(1025)
        if len(data) > 1024 or not data.endswith(b"\n"):
            raise Pending
        if data == b"denied\n":
            raise PermissionError
        if data == b"conflict\n":
            raise Conflict
        if call.verb == "binding":
            return Binding.model_validate_json(data)
        if call.verb == "observe":
            return Receipt.model_validate_json(data)
        if data != b"ok\n":
            raise Pending
    except PermissionError:
        raise
    except (OSError, ValidationError):
        raise Pending from None


class Client:
    @staticmethod
    def ask(actor, verb, marker=None, lease=None):
        from checks.identities import INDIA, TENANT

        if (actor.tenant_id, actor.principal_id, actor.scope_ref) != (TENANT, INDIA, "india:v1") or not (
            actor.allows("view_dashboard") and actor.allows("read_result")
        ):
            raise PermissionError
        return exchange(Call(verb=verb, policy=UUID(actor.policy_revision), marker=marker, lease=lease))

    def binding(self, actor):
        return self.ask(actor, "binding")

    def issue(self, actor, intent, wire, series, *, lease):
        if not actor.allows("edit_dashboard") or wire.digest != intent.wire:
            raise PermissionError
        self.ask(actor, "issue", intent.marker, lease)

    def observe(self, actor, intent, wire, history):
        return self.ask(actor, "observe", intent.marker)

    def verify(self, actor, history, series):
        self.ask(actor, "verify", history["layout"].intent.marker)
