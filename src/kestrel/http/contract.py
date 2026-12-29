"""Runtime validation for the reviewed 3.1 contract. No network resolution."""

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry

ROOT = Path(__file__).resolve().parents[3]
SPEC = yaml.safe_load((ROOT / "contracts/openapi.yaml").read_text())
SCHEMAS = SPEC["components"]["schemas"]
BASE = SPEC["servers"][0]["url"]
WORKFLOW = json.loads((ROOT / "contracts/workflow.json").read_text())
MAX_PAGE = WORKFLOW["limits"]["page_bytes"]
MAX_BODY = 65536


class InvalidWire(ValueError):
    """Messages never include the input or validation exception."""


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise InvalidWire("duplicate_key")
        obj[key] = value
    return obj


def _invalid_number(_):
    raise InvalidWire("invalid_number")


def _check_text(value: Any) -> None:
    if isinstance(value, str):
        if "\x00" in value:
            raise InvalidWire("invalid_text")
        value.encode("utf-8", errors="strict")
    elif isinstance(value, list):
        for item in value:
            _check_text(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            _check_text(key)
            _check_text(item)
    elif type(value) not in (int, bool, type(None)):
        # All v1 amounts are strings. No floating-point fields anywhere on this wire.
        raise InvalidWire("invalid_scalar")


def decode(raw: bytes, cap: int = MAX_BODY) -> Any:
    if len(raw) > cap:
        raise InvalidWire("payload_too_large")
    try:
        obj = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique,
            parse_float=_invalid_number,
            parse_constant=_invalid_number,
        )
        _check_text(obj)
        return obj
    except InvalidWire:
        raise
    except (ValueError, RecursionError):
        raise InvalidWire("malformed_json") from None


def encode(obj: Any, cap: int = MAX_BODY) -> bytes:
    try:
        _check_text(obj)
        data = json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    except InvalidWire:
        raise
    except (ValueError, TypeError, RecursionError):
        raise InvalidWire("invalid_json") from None
    if len(data) > cap:
        raise InvalidWire("payload_too_large")
    return data


@dataclass(frozen=True)
class Operation:
    name: str
    method: str
    path: str
    # Argument, wire name, location. The token is always supplied by the transport.
    params: tuple[tuple[str, str, str], ...]
    request: dict
    response: str
    status: int
    errors: tuple[int, ...]


def operations() -> dict[str, Operation]:
    out = {}
    for path, methods in SPEC["paths"].items():
        for method, op in methods.items():
            name = op["operationId"]
            fields, required, params = {}, [], []
            for ref in op["parameters"]:
                p = SPEC["components"]["parameters"][ref["$ref"].split("/")[-1]]
                arg = p["name"].lower().replace("-", "_")
                fields[arg] = p["schema"]
                params.append((arg, p["name"], p["in"]))
                if p.get("required"):
                    required.append(arg)
            if "requestBody" in op:
                fields["body"] = op["requestBody"]["content"]["application/json"]["schema"]
                required.append("body")
            statuses = op["responses"]
            code = next(k for k in statuses if k.startswith("2"))
            content = statuses[code]["content"]
            result = (
                "stream"
                if "text/event-stream" in content
                else content["application/json"]["schema"]["$ref"].split("/")[-1]
            )
            request = {
                "type": "object",
                "properties": fields,
                "required": required,
                "additionalProperties": False,
            }
            if name in out:
                raise RuntimeError("Duplicate operation")
            out[name] = Operation(
                name,
                method.upper(),
                BASE + path,
                tuple(params),
                request,
                result,
                int(code),
                tuple(int(k) for k in statuses if int(k) >= 400),
            )
    return out


OPERATIONS = operations()


@cache
def validator(name: str) -> Draft202012Validator:
    schema = OPERATIONS[name].request if name in OPERATIONS else {"$ref": "#/components/schemas/" + name}
    return Draft202012Validator(
        {"components": {"schemas": SCHEMAS}, **schema},
        registry=Registry(),
        format_checker=FormatChecker(),
    )


def validate(name: str, value: Any) -> None:
    try:
        _check_text(value)
        if not validator(name).is_valid(value):
            raise InvalidWire("invalid_fields")
        if name == "ResultPage" and any(len(r) != len(value["columns"]) for r in value["rows"]):
            raise InvalidWire("row_width")
        if name == "TurnTicket":
            path = f"/v1/turns/{value['turn_id']}"
            if value["status_url"] != path or value["events_url"] != path + "/events":
                raise InvalidWire("ticket_mismatch")
    except (UnicodeError, RecursionError):
        raise InvalidWire("invalid_text") from None
