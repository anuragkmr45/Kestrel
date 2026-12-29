import unittest
from uuid import uuid4

import httpx

from checks.identities import add_subject
from checks.install import CONTROL, connect
from src.kestrel.control.service import Control
from src.kestrel.http.auth import Identity, SyntheticIssuer
from src.kestrel.http.generated.client import KestrelClient
from src.kestrel.http.routes import create_api
from src.kestrel.http.transport import APIError
from src.kestrel.store import service_pool
from src.kestrel.telemetry import Tracer


def key():
    return str(uuid4())


class DatabaseCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.admin = self.enterContext(connect(CONTROL))
        self.subject = "synthetic-" + uuid4().hex
        self.principal = add_subject(self.admin, self.subject)
        self.pool = self.enterContext(service_pool("k_api"))
        self.issuer = SyntheticIssuer(environment="development")
        self.token = self.issuer.issue(self.subject)
        self.auth = Identity(self.issuer, self.pool)
        self.actor = self.auth.resolve(self.token, "listThreads")
        self.spans = []
        self.tracer = Tracer(self.spans.append)
        self.service = Control(self.pool)
        self.app = create_api(self.auth, self.handlers(), tracer=self.tracer)
        self.api = await self.client()
        self.topic = await self.new_thread()
        self.thread = self.topic["thread_id"]
        self.branch = self.topic["root_branch_id"]

    def handlers(self):
        return self.service.handlers()

    async def client(self, subject=None):
        token = self.issuer.issue(subject) if subject else self.token
        return await self.enterAsyncContext(
            KestrelClient("http://localhost", lambda: token, transport=httpx.ASGITransport(app=self.app))
        )

    async def new_thread(self, title="Retail"):
        return await self.api.createThread(idempotency_key=key(), body={"title": title})

    def command(self, text="India net revenue in 2025", version=0, branch=None, **body):
        return dict(
            thread_id=self.thread,
            idempotency_key=key(),
            body=dict(branch_id=branch or self.branch, expected_version=version, text=text, **body),
        )

    async def rejected(self, request, status, code=None):
        with self.assertRaises(APIError) as exc:
            await request
        self.assertEqual(exc.exception.status, status, exc.exception.problem)
        if code:
            self.assertEqual(exc.exception.problem["code"], code)
        return exc.exception

    async def cancel(self, ticket):
        return await self.api.cancelTurn(turn_id=ticket["turn_id"], idempotency_key=key())

    def scalar(self, query, *args):
        return self.admin.execute(query, args).fetchone()[0]
