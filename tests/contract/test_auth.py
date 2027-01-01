import time
import unittest
from uuid import uuid4

import jwt

from src.kestrel.http.auth import AUDIENCE, ISSUER, SyntheticIssuer
from src.kestrel.http.contract import OPERATIONS
from src.kestrel.http.routes import Problem
from src.kestrel.store import ACTIONS, service_pool


class Tokens(unittest.TestCase):
    def test_local_issuer(self):
        with self.assertRaises(RuntimeError):
            SyntheticIssuer(environment="production")
        issuer = SyntheticIssuer(environment="development")
        subject = "synthetic-registered"
        token = issuer.issue(subject)
        self.assertEqual(issuer.verify(token)[0], subject)
        with self.assertRaises(Problem):
            SyntheticIssuer(environment="development").verify(token)
        with self.assertRaises(ValueError):
            issuer.issue("real")
        self.assertEqual(set(ACTIONS), set(OPERATIONS))
        for n in (0, True, 3, 100):
            with self.assertRaises(ValueError):
                service_pool("k_reader", size=n)

    def test_wrong_claims(self):
        issuer = SyntheticIssuer(environment="synthetic_pilot")
        now = int(time.time())
        valid = dict(
            iss=ISSUER,
            aud=AUDIENCE,
            sub="synthetic-test",
            iat=now,
            nbf=now,
            exp=now + 120,
            jti=str(uuid4()),
        )

        def sign(claims, typ="at+jwt"):
            return jwt.encode(claims, issuer._key, algorithm="HS256", headers={"typ": typ})

        self.assertEqual(issuer.verify(sign(valid))[0], valid["sub"])
        invalid = ["", "invalid", "x" * 4097, sign(valid, "JWT")]
        for change in (
            dict(iss="other"),
            dict(aud="other"),
            dict(aud=[AUDIENCE]),
            dict(sub="someone"),
            dict(iat=now + 20),
            dict(nbf=now + 20),
            dict(exp=now - 10),
            dict(exp=now + 901),
            dict(tenant_id=str(uuid4())),
            dict(role="administrator"),
            dict(iat=True),
            dict(exp=None),
            dict(sub=None),
            dict(iat=now + 0.1),
        ):
            invalid.append(sign(valid | change))
        for name in valid:
            invalid.append(sign({k: v for k, v in valid.items() if k != name}))
        for token in invalid:
            with self.assertRaises(Problem) as denied:
                issuer.verify(token)
            self.assertEqual(denied.exception.status, 401)
