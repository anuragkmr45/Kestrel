"""Socket-only CPU fixture for the K21 projection. It can never satisfy a live runtime check."""

import os
import stat
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import httpx

from ...domain.proposal import BYTE_FIXTURE
from ...http.contract import decode, encode
from .analysis import AnalysisClient, Runtime
from .private import Client, Credential, Endpoint, Unavailable
from .projection import MODEL

DIRECTORY = Path("/run/kestrel/mock")
SOCKET = DIRECTORY / "model.sock"
ORIGIN = "https://127.0.0.1"
REVISIONS = ("synthetic-period-1", "synthetic-bytes", "period-only", "cpu-fixture")
HEALTH = {"model": MODEL, "synthetic": True, "ready": True, "fixture": REVISIONS[0]}


@dataclass(frozen=True, slots=True)
class Simulation(Runtime):
    def verify(self):
        if (
            self.model_revision,
            self.tokenizer_sha256,
            self.template_blob,
            self.engine,
        ) != REVISIONS or (
            not self.expires_at.tzinfo
            or self.expires_at <= datetime.now(UTC)
            or not isinstance(self.run_id, UUID)
            or self.run_id.version != 4
        ):
            raise Unavailable("unqualified_runtime")


def trusted():
    try:
        for path, kind in (
            (DIRECTORY, stat.S_ISDIR),
            (SOCKET, stat.S_ISSOCK),
            (DIRECTORY / "binding", stat.S_ISREG),
        ):
            item = path.lstat()
            if (
                not kind(item.st_mode)
                or item.st_uid != os.getuid()
                or (path != SOCKET and item.st_mode & 0o077)
                or item.st_size > 4096
                and kind is stat.S_ISREG
            ):
                raise ValueError
        values = decode((DIRECTORY / "binding").read_bytes(), 4096)
        if set(values) != {"run", "token", "expires"}:
            raise ValueError
        end = datetime.fromisoformat(values["expires"])
        token = Credential(values["token"], end)
        token.authorization()
        runtime = Simulation(*REVISIONS, end, UUID(values["run"]))
        runtime.verify()
        return runtime, token
    except (AttributeError, ValueError, TypeError, OSError) as exc:
        raise Unavailable("simulation_offline") from exc


def endpoint():
    return Endpoint(
        "127.0.0.1", 443, DIRECTORY / "issuer.crt", DIRECTORY / "worker.crt", DIRECTORY / "worker.key"
    )


class Channel(Client):
    def _transport(self):
        return httpx.AsyncHTTPTransport(
            uds=str(SOCKET),
            verify=self._tls,
            trust_env=False,
            retries=0,
            limits=httpx.Limits(max_connections=1, max_keepalive_connections=0),
        )


class SimulatedClient(AnalysisClient):
    runtime_type = Simulation
    health = HEALTH

    def __init__(self, *, tracer=None):
        runtime, secret = trusted()

        def identity():
            current, token = trusted()
            if current != runtime or token != secret:
                raise Unavailable("identity_retired")
            return token

        try:
            channel = Channel(endpoint(), identity, tracer=tracer)
        except (OSError, ValueError, Unavailable) as exc:
            raise Unavailable("simulation_offline") from exc

        def observe():
            identity()
            channel._check_tls()
            return runtime

        super().__init__(channel, observe, BYTE_FIXTURE)


def reserve(ticket):
    """Acknowledge one durable worker reservation before any generation bytes are sent."""
    try:
        runtime, secret = trusted()
        if ticket.run_id != runtime.run_id or ticket.model_revision != runtime.model_revision:
            return False
        body = {
            "run": str(ticket.run_id),
            "challenge": str(ticket.challenge),
            "transport": ticket.transport,
        }
        with httpx.HTTPTransport(
            uds=str(SOCKET), verify=endpoint().context(), trust_env=False, retries=0
        ) as connection:
            req = httpx.Request(
                "POST",
                ORIGIN + "/_fixture/reserve",
                content=encode(body),
                headers={
                    "Content-Type": "application/json",
                    "Accept-Encoding": "identity",
                    "Authorization": secret.authorization(),
                    "X-Correlation-ID": str(ticket.correlation),
                },
                extensions={"timeout": httpx.Timeout(1).as_dict()},
            )
            reply = connection.handle_request(req)
            try:
                return reply.status_code == 204 and all(
                    reply.headers.get_list(k) == [v]
                    for k, v in (
                        ("X-Correlation-ID", str(ticket.correlation)),
                        ("X-Reservation-ID", body["challenge"]),
                    )
                )
            finally:
                reply.close()
    except (Unavailable, ValueError, OSError, httpx.HTTPError):
        return False
