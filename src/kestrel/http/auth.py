"""Isolated D04 synthetic authentication. Never accepts external signing keys or caller scope."""

import asyncio
import re
import secrets
import time
from datetime import UTC, datetime
from uuid import uuid4

import jwt
from psycopg_pool import ConnectionPool

from ..domain.identity import Principal
from ..store import bind, require, transaction
from .routes import Problem

ISSUER = "https://synthetic.kestrel.invalid"
AUDIENCE = "kestrel-local-development"
LIFETIME = 900
CLAIMS = ("iss", "aud", "sub", "exp", "iat", "nbf", "jti")
SUBJECT = re.compile(r"synthetic-[a-z0-9-]{1,80}")


class SyntheticIssuer:
    """In-process test issuer. Tokens die with this instance. No network or discovery."""

    def __init__(self, *, environment: str):
        if environment not in ("development", "synthetic_pilot"):
            raise RuntimeError("Synthetic issuer cannot be used in this environment")
        self._key = secrets.token_bytes(48)

    def issue(self, subject: str) -> str:
        if not SUBJECT.fullmatch(subject):
            raise ValueError("Synthetic subject required")
        now = int(time.time())
        return jwt.encode(
            dict(
                iss=ISSUER,
                aud=AUDIENCE,
                sub=subject,
                iat=now,
                nbf=now,
                exp=now + LIFETIME,
                jti=str(uuid4()),
            ),
            self._key,
            algorithm="HS256",
            headers={"typ": "at+jwt"},
        )

    def verify(self, token: str) -> tuple[str, datetime]:
        try:
            if type(token) is not str or len(token) > 4096:
                raise ValueError
            decoded = jwt.decode_complete(
                token,
                self._key,
                algorithms=["HS256"],
                issuer=ISSUER,
                audience=AUDIENCE,
                options={"require": list(CLAIMS), "strict_aud": True},
            )
            claims = decoded["payload"]
            if (
                decoded["header"] != {"typ": "at+jwt", "alg": "HS256"}
                or set(claims) != set(CLAIMS)
                or not SUBJECT.fullmatch(claims["sub"])
                or any(type(claims[n]) is not int for n in ("iat", "nbf", "exp"))
                or not claims["iat"] <= claims["nbf"] < claims["exp"] <= claims["iat"] + LIFETIME
            ):
                raise ValueError
            return claims["sub"], datetime.fromtimestamp(claims["exp"], UTC)
        except (jwt.PyJWTError, ValueError, TypeError, OverflowError, RecursionError, KeyError):
            raise Problem(401, "unauthenticated") from None


class Identity:
    def __init__(self, issuer: SyntheticIssuer, pool: ConnectionPool):
        if pool.name != "k_api":
            raise ValueError("Identity requires the API service")
        self.issuer = issuer
        self.pool = pool

    def resolve(self, token: str, operation: str) -> Principal:
        subject, expires_at = self.issuer.verify(token)
        with transaction(self.pool) as conn:
            row = conn.execute(
                "SELECT * FROM kestrel.local_subject(%s,%s)", (ISSUER, subject)
            ).fetchone()
            if not row:
                raise Problem(403, "action_denied")
            actor = bind(conn, *row, expires_at)
            # Re-evaluate after acquiring the identity lock. A remap invalidates this admission.
            if conn.execute("SELECT issuer, subject FROM kestrel.principals").fetchone() != (
                ISSUER,
                subject,
            ):
                raise Problem(403, "action_denied")
            require(actor, operation)
            return actor

    async def __call__(self, token: str, operation: str) -> Principal:
        return await asyncio.to_thread(self.resolve, token, operation)
