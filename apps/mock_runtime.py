"""An isolated CPU simulation of one K21 operation. No data access, model or external listener."""

import asyncio
import fcntl
import os
import re
import secrets
import ssl
import sys
import tempfile
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import monotonic
from uuid import UUID, uuid4

import uvicorn
from fastapi import Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from apps.mock_inference import authorized_app
from checks.lab_tls import issue
from src.kestrel.adapters.inference.private import TurnBudget
from src.kestrel.adapters.inference.projection import MODEL, PROFILE, _history
from src.kestrel.adapters.inference.simulated import DIRECTORY, HEALTH, SOCKET, SimulatedClient
from src.kestrel.deployment import require_runtime
from src.kestrel.domain.plan import fixed_request, period
from src.kestrel.http.body import body
from src.kestrel.http.contract import decode, encode

FAULTS = {"none", "capacity", "error", "invalid", "repair", "timeout", "interrupt"}


def require(condition):
    if not condition:
        raise ValueError("unapproved_simulation")


def proposal(data):
    """Return only the allowed period operation. Do not interpret history as a command."""
    require(set(data) == {"model", "messages", "temperature", "stream", "max_tokens"})
    require(
        data["model"] == MODEL
        and data["stream"] is False
        and type(data["temperature"]) is int
        and data["temperature"] == 0
    )
    cap = data["max_tokens"]
    require(type(cap) is int and 0 < cap <= PROFILE["output_cap"])
    messages = data["messages"]
    require(type(messages) is list and len(messages) == 1 and type(messages[0]) is dict)
    item = messages[0]
    require(set(item) == {"role", "content"} and item["role"] == "user" and type(item["content"]) is str)
    size = len(encode({"messages": messages}))
    require(size <= PROFILE["input_cap"] and size + cap <= PROFILE["max_sequence"])
    msg = decode(item["content"].encode())
    require(
        type(msg) is dict
        and set(msg) == {"version", "action", "state", "request", "editable", "summary", "aliases"}
    )
    require(
        type(msg["version"]) is int
        and msg["version"] == 1
        and msg["action"] == "analysis"
        and msg["editable"] == ["period"]
    )
    summary = msg["summary"]
    require(
        type(summary) is str
        and len(summary) <= 3200
        and len(encode({"request": msg["request"], "summary": summary}))
        <= PROFILE["allocations"]["recent_and_summary"]
    )
    require(len(encode(msg | {"summary": ""})) <= PROFILE["allocations"]["instructions_and_state"])
    if summary:
        _history({"prior_topics": decode(summary.encode())})
    state = msg["state"]
    require(
        type(state) is dict
        and set(state) == {"year", "population", "top_n", "comparison", "products", "excluded"}
    )
    require(
        state["year"] in (2024, 2025)
        and state["top_n"] is None
        and state["comparison"] == "none"
        and state["population"] == "all_permitted"
    )
    require(type(state["products"]) is list and type(state["excluded"]) is list)
    selected = state["products"] + state["excluded"]
    require(
        len(selected) <= 20
        and all(type(k) is str for k in selected)
        and len(set(selected)) == len(selected)
    )
    aliases = msg["aliases"]
    require(type(aliases) is list and len(aliases) <= 24)
    codes = ["e" + str(x) for x in range(8, 8 + len(aliases) - 4)]
    require(
        aliases == (["e1", "e2", "e6", "e7", *codes] if codes else ["e1", "e6", "e7"])
        and set(selected) <= set(codes)
    )
    text = msg["request"]
    require(type(text) is str)
    if match := re.fullmatch(r"keep these filters for (2024|2025)\.?", text, re.ASCII | re.I):
        year = int(match[1])
    else:
        year = fixed_request(text).year
    decision = dict(
        action="analysis",
        metric="e1",
        period=period(year),
        dimensions=[],
        changes=[],
        population="all_permitted",
        source=None,
        top_n=None,
        comparison="none",
    )
    require(len(encode(decision)) <= cap)
    return decision


def fixture(secret, run_id, expires, fault="none"):
    require(fault in FAULTS and run_id.version == 4 and expires.tzinfo)
    app = authorized_app(secret, require_correlation=True)
    # An unused acknowledgement may expire without dispatch. An active generation
    # occupies the only slot until this handler has terminated.
    slot = asyncio.Lock()
    pending = None
    seen = set()

    def active():
        return expires > datetime.now(UTC)

    @app.get("/health")
    async def health():
        return JSONResponse(HEALTH) if active() else Response(status_code=503)

    @app.post("/_fixture/reserve")
    async def claim(request: Request):
        nonlocal pending
        try:
            item = await body(request, required=True)
            require(set(item) == {"challenge", "run", "transport"} and item["run"] == str(run_id))
            ordinal = item["transport"]
            require(type(ordinal) is int and 2 <= ordinal <= 6)
            key = item["challenge"]
            require(type(key) is str and str(UUID(key, version=4)) == key)
        except (ValueError, TypeError, AttributeError):
            return Response(status_code=422)
        if not active() or len(seen) >= 4096:
            return Response(status_code=503)
        if slot.locked() or pending and pending[1] > monotonic():
            return Response(status_code=429)
        if key in seen:
            return Response(status_code=409)
        seen.add(key)
        pending = (request.headers["x-correlation-id"], monotonic() + 5, ordinal)
        return Response(status_code=204, headers={"X-Reservation-ID": key})

    @app.post("/v1/chat/completions")
    async def generate(request: Request):
        nonlocal pending
        if slot.locked() or fault == "capacity":
            return Response(status_code=429)
        if (
            not active()
            or not pending
            or pending[0] != request.headers["x-correlation-id"]
            or pending[1] <= monotonic()
        ):
            return Response(status_code=403)
        async with slot:
            ordinal = pending[2]
            pending = None
            try:
                async with asyncio.timeout(2):
                    result = proposal(await body(request, required=True))
            except (TypeError, ValueError, TimeoutError, AttributeError):
                return Response(status_code=422)
            if fault == "error":
                return Response(status_code=503)
            if fault == "timeout":
                await asyncio.sleep(17)
                return Response(status_code=504)
            if fault == "interrupt":

                async def interrupted():
                    yield b'{"id":'
                    raise ConnectionResetError("simulated_disconnect")

                return StreamingResponse(interrupted(), media_type="application/json")
            if fault == "invalid" or fault == "repair" and ordinal == 2:
                result["action"] = "edit_draft"
            return {
                "id": "simulated-period",
                "object": "chat.completion",
                "model": MODEL,
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": encode(result).decode()},
                    }
                ],
            }

    return app


def write(name, data):
    temp = DIRECTORY / ("." + secrets.token_hex(16))
    with temp.open("xb") as output:
        output.write(data)
    temp.chmod(0o600)
    temp.replace(DIRECTORY / name)


def serve():
    fault = os.environ.get("KESTREL_MOCK_FAULT", "none")
    if fault != "none":
        require(re.fullmatch("kestrel-qa-[0-9a-f]{16}", os.environ.get("KESTREL_QA_PROJECT", "")))
    require(
        DIRECTORY.stat().st_uid == os.getuid()
        and not DIRECTORY.is_symlink()
        and not DIRECTORY.stat().st_mode & 0o077
    )
    with (
        (DIRECTORY / "fixture.lock").open("a") as lock,
        tempfile.TemporaryDirectory() as tmp,
        ExitStack() as cleanup,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for item in ("model.sock", "binding", "worker.key", "worker.crt", "issuer.crt"):
            cleanup.callback((DIRECTORY / item).unlink, missing_ok=True)
        private = Path(tmp)
        issue(private)
        for name in ("worker.key", "worker.crt", "issuer.crt"):
            write(name, (private / name).read_bytes())
        secret = secrets.token_hex(32)
        expiry = datetime.now(UTC) + timedelta(hours=20)
        run_id = uuid4()
        write("binding", encode({"run": str(run_id), "expires": expiry.isoformat(), "token": secret}))
        uvicorn.run(
            fixture(secret, run_id, expiry, fault),
            uds=str(SOCKET),
            access_log=False,
            proxy_headers=False,
            ws="none",
            server_header=False,
            log_level="critical",
            limit_concurrency=12,
            timeout_graceful_shutdown=3,
            ssl_keyfile=str(private / "peer.key"),
            ssl_certfile=str(private / "peer.crt"),
            ssl_ca_certs=str(private / "issuer.crt"),
            ssl_cert_reqs=ssl.CERT_REQUIRED,
        )


if __name__ == "__main__":
    os.umask(0o077)
    try:
        require_runtime(11002)
        require(os.environ.get("INFERENCE_MODE") == "mock")
        if sys.argv[1:] == ["health"]:
            asyncio.run(SimulatedClient().probe(TurnBudget(uuid4(), monotonic() + 3)))
        elif not sys.argv[1:]:
            serve()
        else:
            raise ValueError("invalid_option")
    except Exception as exc:
        raise SystemExit("Simulation unavailable " + type(exc).__name__) from None
