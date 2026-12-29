"""An unauthenticated control is never evidence of a live model response."""

import unittest
from types import SimpleNamespace
from uuid import uuid4

import httpx

from src.kestrel.adapters.inference.private import Unavailable
from tests.paired.ordered import OrderedClient, read_denial


class Chunks(httpx.AsyncByteStream):
    def __init__(self, data):
        self.data = data

    async def __aiter__(self):
        yield self.data[:3]
        yield self.data[3:]


class Denial(unittest.IsolatedAsyncioTestCase):
    def test_non_loopback_target_cannot_prepare_identity(self):
        def blocked():
            raise AssertionError("identity requested")

        with self.assertRaises(Unavailable):
            OrderedClient(SimpleNamespace(address="localhost"), blocked, uuid4(), tracer=None)

    async def test_single_complete_denial_without_any_turn_attribution(self):
        sent, turn = str(uuid4()), uuid4()
        body = b'{"error":"unauthenticated"}'
        headers = [
            ("content-type", "application/json"),
            ("content-length", str(len(body))),
            ("cache-control", "private, no-store"),
            ("connection", "close"),
            ("www-authenticate", "Bearer"),
            ("x-correlation-id", str(uuid4())),
        ]

        async def read(pairs, data=body):
            response = httpx.Response(401, headers=pairs, stream=Chunks(data))
            try:
                await read_denial(response, sent, turn)
            finally:
                await response.aclose()

        await read(headers)
        for i in range(len(headers)):
            for attempt in (headers[:i] + headers[i + 1 :], [*headers, headers[i]]):
                with self.subTest(i=i), self.assertRaises(Unavailable):
                    await read(attempt)
        for echo in (sent, str(turn), "invalid"):
            with self.assertRaises(Unavailable):
                await read(headers[:-1] + [("x-correlation-id", echo)])
        for changed in (body + b"!", body[:-1], body.replace(b"u", b"r"), bytes(2048)):
            with self.assertRaises(Unavailable):
                await read(headers, changed)
        with self.assertRaises(Unavailable):
            await read([*headers, ("set-cookie", "unexpected")])
