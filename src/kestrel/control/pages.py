"""Signed, short-lived keyset cursors. No process-side cursor store."""

import base64
import binascii
import hmac
import secrets
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from ..http.contract import MAX_PAGE, decode, encode
from ..http.routes import Call, Problem


def instant(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


@dataclass(frozen=True, slots=True)
class Listing:
    through: datetime
    created_at: datetime | None = None
    key: UUID | None = None


class Cursors:
    def __init__(self):
        self._key = secrets.token_bytes(32)

    def _sign(self, call: Call, data: bytes) -> bytes:
        p = call.principal
        scope = [
            str(p.tenant_id),
            str(p.principal_id),
            p.scope_ref,
            p.policy_revision,
            call.operation,
            *[call.args.get(k) for k in ("thread_id", "branch_id", "result_id")],
        ]
        # Preserve the default and explicit oldest-first scope byte for byte.
        if call.operation == "listTurns" and call.args.get("order") == "newest":
            scope.append("newest")
        return hmac.digest(self._key, encode(scope) + b"\x00" + data, "sha256")

    def pack(self, call: Call, value: list) -> str:
        data = encode([int(time.time()) + 900, value], cap=1400)
        return base64.urlsafe_b64encode(self._sign(call, data) + data).decode("ascii")

    def unpack(self, call: Call) -> list:
        try:
            token = call.args["cursor"]
            raw = base64.b64decode(token, altchars=b"-_", validate=True)
            tag, data = raw[:32], raw[32:]
            if (
                len(data) > 1400
                or base64.urlsafe_b64encode(raw).decode("ascii") != token
                or not hmac.compare_digest(self._sign(call, data), tag)
            ):
                raise ValueError
            expires, value = decode(data)
            if expires <= time.time():
                raise ValueError
            return value
        except (binascii.Error, ValueError, TypeError, KeyError):
            raise Problem(400, "invalid_cursor") from None

    def listing(self, c, call: Call) -> Listing:
        if "cursor" not in call.args:
            return Listing(c.execute("SELECT clock_timestamp()").fetchone()[0])
        through, when, key = self.unpack(call)
        return Listing(datetime.fromisoformat(through), datetime.fromisoformat(when), UUID(key))

    def page(self, call: Call, rows: Iterable, listing: Listing, project: Callable) -> dict:
        """Rows lead with the sort tuple. Keep a single lookahead and reserve cursor bytes."""
        items = []
        bytes_used = len(b'{"items":[]}') + 2080
        last = None
        for row in rows:
            item = project(row)
            cost = len(encode(item, MAX_PAGE)) + int(bool(items))
            if len(items) >= call.args.get("limit", 25) or bytes_used + cost > MAX_PAGE:
                if not items:
                    raise Problem(422, "row_too_wide")
                return {"items": items, "next_cursor": self.pack(call, last)}
            items.append(item)
            bytes_used += cost
            last = [instant(listing.through), instant(row[0]), str(row[1])]
        return {"items": items}
