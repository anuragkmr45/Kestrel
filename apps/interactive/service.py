"""Bound the existing private operator sign-in to the remaining personal service interval."""

from datetime import UTC, datetime

import jwt

from apps.session import SUBJECTS
from src.kestrel.http.auth import AUDIENCE, ISSUER, Identity, SyntheticIssuer
from src.kestrel.store import scoped


def service(c):
    return c.execute("""SELECT s.state,s.started_at,s.ends_at,s.epoch,
                 a.seen_at>clock_timestamp()-interval '12 seconds',a.available,
                 a.expires_at,s.changed_at,a.catalogue_id
      FROM kestrel.live_sessions a JOIN kestrel.live_service s USING(tenant_id,owner_id,runtime_id)
      LIMIT 1""").fetchone()


def detail(c, access, ready):
    row = service(c)
    if not row:
        return {}
    state, start, end, epoch, fresh, active, leaf, changed, revision = row
    now = datetime.now(UTC)
    if now >= end:
        state = "expired"
    elif revision != access.release:
        state = "access_changed"
    elif state == "rotating" and (now - changed).total_seconds() > 48:
        state = "interrupted"
    elif state == "connected":
        if not fresh or not active:
            state = "interrupted"
        elif now >= leaf:
            state = "identity_expired"
        elif not ready:
            state = "finishing"
    return {
        "service_state": state,
        "service_start": int(start.timestamp()),
        "service_until": int(end.timestamp()),
        "epoch": epoch,
    }


class OperatorIssuer(SyntheticIssuer):
    """Only the operator socket mints a short application token. There is no web mint route."""

    def __init__(self, pool):
        super().__init__(environment="development")
        self.pool = pool

    def issue(self, subject):
        token = super().issue(subject)
        if subject != SUBJECTS["analyst"]:
            return token
        actor = Identity(self, self.pool).resolve(token, "listThreads")
        with scoped(self.pool, actor, "listThreads") as c:
            row = service(c)
        if not row or row[0] not in {"rotating", "connected"}:
            return token
        # Shorten only. All other claims and the issuer's in-memory signing identity stay fixed.
        end = int(row[2].timestamp())
        if actor.expires_at.timestamp() <= end:
            return token
        if row[2] <= datetime.now(UTC):
            raise PermissionError("service_expired")
        claims = jwt.decode(token, self._key, algorithms=["HS256"], audience=AUDIENCE, issuer=ISSUER)
        if not claims["iat"] < end < claims["exp"]:
            raise PermissionError("session_ending")
        claims["exp"] = end
        return jwt.encode(claims, self._key, algorithm="HS256", headers={"typ": "at+jwt"})
