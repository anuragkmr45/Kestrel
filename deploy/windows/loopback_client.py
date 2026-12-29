"""Bounded, single-attempt probes for Kestrel's private, loopback-only TLS service."""
import asyncio
from dataclasses import dataclass
import re
import ssl
from uuid import uuid4

from . import fixture, gateway, trace


class Discard(Exception):
    """No visible result. Never resubmit after an incomplete or untrusted response."""


@dataclass(frozen=True, slots=True)
class Reply:
    status: int
    body: bytes
    echoed: bool
    duration_ms: float


def parse_headers(raw, key):
    if len(raw) > gateway.HEADER_LIMIT or not raw.endswith(b"\r\n\r\n"):
        raise Discard("framing")
    lines = raw[:-4].split(b"\r\n")
    allowed = {b"content-length", b"content-type", b"connection", b"cache-control",
               b"www-authenticate", trace.HEADER.lower().encode()}
    fields = {}
    for line in lines[1:]:
        name, sep, value = line.partition(b": ")
        name = name.lower()
        if not sep or name not in allowed or name in fields:
            raise Discard("framing")
        fields[name] = value
    codes = {f"HTTP/1.1 {s} {t}".encode(): s for s, t in gateway.STATUS.items()}
    status = codes.get(lines[0])
    length = fields.get(b"content-length", b"")
    if (not status or fields.get(b"content-type") != b"application/json"
            or fields.get(b"connection") != b"close" or fields.get(b"cache-control") != b"private, no-store"
            or not re.fullmatch(b"[1-9][0-9]{0,4}", length) or int(length) > 16_384):
        raise Discard("framing")
    echoed = fields.get(trace.HEADER.lower().encode()) == trace.correlation(key).encode("ascii")
    if status == 200 and not echoed:
        raise Discard("correlation")
    return status, int(length), echoed


async def exchange(address, tls, token, payload=None, *, remaining=3, key=None, ready=False):
    """Accept no URL, redirects, alternate trust, retries, response compression or extensions."""
    if (address[0] != "127.0.0.1" or type(address[1]) is not int or not 0 < address[1] <= 65535
            or tls.protocol != ssl.PROTOCOL_TLS_CLIENT or not tls.check_hostname
            or tls.verify_mode != ssl.CERT_REQUIRED or tls.minimum_version < ssl.TLSVersion.TLSv1_2
            or not gateway.TOKEN.fullmatch(token) or type(remaining) not in (float, int)
            or not 0 < remaining <= trace.MAX_DURATION_MS / 1000):
        raise ValueError("unsafe_probe")
    loop = asyncio.get_running_loop()
    start = loop.time()
    deadline = start + remaining
    key = str(uuid4()) if key is None else trace.correlation(key)
    data = b"" if payload is None else fixture.encode(payload)
    if len(data) > fixture.MAX_BODY:
        raise ValueError("request_size")
    route = "POST /v1/chat/completions" if data else ("GET /ready" if ready else "GET /health")
    wire = (f"{route} HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n"
            f"Authorization: Bearer {token}\r\n{trace.HEADER}: {key}\r\n"
            f"Content-Type: application/json\r\nContent-Length: {len(data)}\r\n\r\n").encode() + data
    writer = None
    try:
        async with asyncio.timeout_at(deadline):
            async with asyncio.timeout_at(min(deadline, start + 1)):
                reader, writer = await asyncio.open_connection(
                    *address, ssl=tls, limit=gateway.HEADER_LIMIT, ssl_handshake_timeout=1,
                    ssl_shutdown_timeout=1)
            writer.write(wire)
            await writer.drain()
            status, size, echoed = parse_headers(await reader.readuntil(b"\r\n\r\n"), key)
            if (status != 200 or not data) and size > 1024:
                raise Discard("framing")
            body = await reader.readexactly(size)
            if status != 200:
                try:
                    error = fixture.decode(body)
                    if set(error) != {"error"} or error["error"] not in gateway.PUBLIC[status]:
                        raise Discard("error_shape")
                except (fixture.Rejected, TypeError):
                    raise Discard("error_shape") from None
            end = loop.time()
            if end >= deadline:
                raise TimeoutError
            return Reply(status, body, echoed, (end - start) * 1000)
    except TimeoutError:
        raise Discard("deadline") from None
    except asyncio.IncompleteReadError:
        raise Discard("partial") from None
    except asyncio.LimitOverrunError:
        raise Discard("framing") from None
    except (ssl.SSLError, OSError):
        raise Discard("transport") from None
    finally:
        if writer is not None:
            writer.close()
