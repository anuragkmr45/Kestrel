"""Windows side of the four K05 synthetic chat fixtures. Never dispatch tools."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROFILE = json.loads((ROOT / "contracts/workflow.json").read_bytes())["profiles"]["development"]
ALIAS = "kestrel-synthetic"
FIXTURES = dict(zip(("fixture:t4", "fixture:t5", "fixture:clarify", "fixture:lookup"),
                    json.loads((ROOT / "examples/agent.json").read_bytes())["accepted"], strict=True))
MAX_BODY = 65_536


class Rejected(ValueError):
    """Bounded public error. Never echo the value that failed validation."""

    def __init__(self, code: str, status: int = 422):
        self.code = code
        self.status = status
        super().__init__(code)


def unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise Rejected("duplicate_key", 400)
        obj[key] = value
    return obj


def invalid_number(_):
    raise Rejected("invalid_number", 400)


def check_text(value, depth=0):
    if depth > 24:
        raise Rejected("invalid_fields")
    if isinstance(value, str):
        if "\x00" in value:
            raise Rejected("invalid_text")
        value.encode("utf-8")
    elif isinstance(value, dict):
        for key, item in value.items():
            check_text(key, depth + 1)
            check_text(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            check_text(item, depth + 1)


def decode(raw: bytes, limit=MAX_BODY):
    if len(raw) > limit:
        raise Rejected("payload_too_large", 413)
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                           parse_float=invalid_number, parse_constant=invalid_number)
        check_text(value)
    except Rejected:
        raise
    except (ValueError, RecursionError):
        raise Rejected("malformed_json", 400) from None
    if not isinstance(value, dict):
        raise Rejected("invalid_fields")
    return value


def encode(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def request(key="fixture:t4", limit=2048):
    return {"model": ALIAS, "messages": [{"role": "user", "content": key}],
            "temperature": 0, "stream": False, "max_tokens": limit}


def complete(data):
    messages = data.get("messages")
    limit = data.get("max_tokens")
    if (not isinstance(messages, list) or len(messages) != 1 or type(limit) is not int
            or not 1 <= limit <= PROFILE["output_cap"] or not isinstance(messages[0], dict)
            or type(data.get("temperature", 0)) is not int or data.get("stream", False) is not False):
        raise Rejected("invalid_fields")
    key = messages[0].get("content")
    if not isinstance(key, str) or not 1 <= len(key) <= 8000:
        raise Rejected("invalid_fields")
    normalized = request(key, limit)
    if normalized != {"temperature": 0, "stream": False, **data}:
        raise Rejected("invalid_fields")
    # K05's synthetic wire counts bytes. Real generation must count the rendered template.
    if len(encode(normalized)) > PROFILE["input_cap"]:
        raise Rejected("input_budget")
    if key not in FIXTURES:
        raise Rejected("unknown_fixture")
    payload = encode(FIXTURES[key])
    if len(payload) > limit:
        raise Rejected("output_budget")
    message = {"role": "assistant", "content": payload.decode()}
    return {"id": "synthetic-" + key.split(":")[1], "object": "chat.completion", "model": ALIAS,
            "choices": [{"index": 0, "finish_reason": "stop", "message": message}]}


def verify(data, response: bytes):
    reply = decode(response)
    expected = complete(data)
    if reply != expected or type(reply["choices"][0]["index"]) is not int:
        raise Rejected("fixture_mismatch")
    return decode(reply["choices"][0]["message"]["content"].encode(), data["max_tokens"])
