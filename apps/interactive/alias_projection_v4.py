"""Private IS-068 prototype: bounded, typed catalogue aliases for v4."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from apps.interactive.context import Fragment
from apps.interactive.language import folded, literal, noun_forms
from apps.interactive.wire import Context
from src.kestrel.http.contract import decode, encode

MAX_COLUMNS = 32
MAX_ALIASES = 96
MAX_PER_COLUMN = 6
MAX_LABEL = 64
MAX_ENVELOPE_BYTES = 24_000
_BAD = re.compile(r"[\x00-\x1f\x7f{}\[\]]")
_SHAPE = re.compile(r"[\w\u0900-\u097f]+(?:[-'’][\w\u0900-\u097f]+)*(?: [\w\u0900-\u097f]+(?:[-'’][\w\u0900-\u097f]+)*)*")
_RESERVED = frozenset(["sum", "summed", "total", "count", "average", "averaged", "avg", "mean", "minimum", "maximum", "min", "max", "year", "years", "month", "months", "quarter", "quarters", "week", "weeks", "day", "days", "date", "dates", "group", "groups", "grouped", "per", "each", "every", "by", "top", "bottom", "rank", "ranking", "highest", "lowest", "include", "excluding", "exclude", "without", "not", "only", "where", "filter", "compare", "versus", "change", "null", "missing", "empty", "in", "from", "of", "and", "or", "with", "for"])


@dataclass(frozen=True, slots=True)
class BoundEnvelope:
    """Serialized request plus Mac-trusted snapshot retained outside the payload."""

    body: bytes
    expected_snapshot: str


def build_from_fragment(context: Context, fragment: Fragment, *, max_bytes: int = MAX_ENVELOPE_BYTES):
    """Derive snapshot and aliases from the current validated Mac authorization fragment."""
    if type(context) is not Context or type(fragment) is not Fragment:
        raise ValueError("alias_fragment_shape")
    release = getattr(fragment.access, "release", None)
    trusted_snapshot = getattr(release, "hex", None)
    if type(trusted_snapshot) is not str or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", trusted_snapshot):
        raise ValueError("alias_fragment_scope")
    if context.snapshot != trusted_snapshot:
        raise ValueError("alias_snapshot_binding")
    if set(fragment.tables) != {table.id for table in context.tables}:
        raise ValueError("alias_projection_binding")
    for table in context.tables:
        physical = fragment.tables.get(table.id)
        binding = fragment.keys.get(table.id)
        if (type(physical) is not dict or binding != ["t", physical.get("id")]
                or type(physical.get("schema")) is not str or type(physical.get("name")) is not str
                or table.name != f"{physical['schema']}.{physical['name']}"):
            raise ValueError("alias_projection_binding")
    approved_rules = {}
    if set(fragment.columns) != {column.id for column in context.columns}:
        raise ValueError("alias_projection_binding")
    question = folded(context.question)
    mentioned = set()
    for column in context.columns:
        physical = fragment.columns.get(column.id)
        binding = fragment.keys.get(column.id)
        if (type(physical) is not dict or binding != ["c", physical.get("id"), physical.get("att")]
                or physical.get("table") != column.table or physical.get("name") != column.name
                or physical.get("type") != column.type):
            raise ValueError("alias_projection_binding")
        rules = physical.get("rules")
        if type(rules) is not dict:
            raise ValueError("alias_projection_binding")
        raw_aliases = rules.get("aliases", ())
        if type(raw_aliases) not in (tuple, list):
            raise ValueError("alias_projection_binding")
        selected = []
        for raw in raw_aliases:
            if type(raw) is not str:
                raise ValueError("alias_projection_binding")
            # Relevance matching can inspect a long approved catalogue label;
            # strict wire shape and size checks apply only if it is selected.
            normalized = folded(raw)
            forms = {folded(form) for form in noun_forms(normalized)}
            if any(re.search(literal(form), question) for form in forms):
                label = _label(raw)
                mentioned.add(label)
                selected.append(label)
        approved_rules[column.id] = {"aliases": selected}
    # Filter at the label level so every authorized collision binding survives.
    approved_rules = {
        column: {"aliases": [label for label in rules["aliases"] if label in mentioned]}
        for column, rules in approved_rules.items()
    }
    return build_bound(context.model_dump(), approved_rules, trusted_snapshot=trusted_snapshot,
                       max_bytes=max_bytes)


def bridge_payload(context: Context, fragment: Fragment) -> BoundEnvelope:
    """Create a v4 model payload while leaving Bridge's pending v3 objects intact.

    The caller must retain `(context, fragment)` for Completion.read, context
    equality and answer(); this helper only replaces the serialized model input.
    """
    bound = build_from_fragment(context, fragment)
    outer = decode(context.payload(), 32_768)
    if (type(outer) is not dict or set(outer) != {"model", "messages", "temperature", "stream", "max_tokens"}
            or type(outer["messages"]) is not list or len(outer["messages"]) != 1
            or type(outer["messages"][0]) is not dict
            or outer["messages"][0].get("role") != "user"
            or outer["messages"][0].get("content") != encode(context.model_dump(), 24_000).decode()
            or outer["max_tokens"] != context.budget.output):
        raise ValueError("alias_bridge_payload")
    outer["messages"][0]["content"] = bound.body.decode("utf-8")
    return BoundEnvelope(encode(outer, 32_768), bound.expected_snapshot)


def build_bound(context: dict, approved_rules: dict[str, dict], *, trusted_snapshot: str,
                max_bytes: int = MAX_ENVELOPE_BYTES) -> BoundEnvelope:
    """Bind projection to caller-attested authorization state and cap exact wire bytes.

    `trusted_snapshot` must come from the current Mac authorization/catalogue check,
    not from a payload or model response. It remains out-of-band for response checks.
    """
    if type(context) is not dict:
        raise ValueError("alias_context_shape")
    if type(trusted_snapshot) is not str or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", trusted_snapshot):
        raise ValueError("alias_snapshot_binding")
    if context.get("snapshot") != trusted_snapshot:
        raise ValueError("alias_snapshot_binding")
    if type(max_bytes) is not int or not 1 <= max_bytes <= MAX_ENVELOPE_BYTES:
        raise ValueError("alias_envelope_budget")
    try:
        body = encode(build(context, approved_rules), max_bytes)
    except ValueError as error:
        if str(error) == "payload_too_large":
            raise ValueError("alias_envelope_budget") from None
        raise
    return BoundEnvelope(body, trusted_snapshot)


def _label(value: object) -> str:
    if type(value) is not str or not 1 <= len(value) <= MAX_LABEL:
        raise ValueError("alias_shape")
    normalized = " ".join(unicodedata.normalize("NFKC", value).casefold().replace("_", " ").split())
    if (not normalized or len(normalized) > MAX_LABEL or _BAD.search(normalized)
            or not _SHAPE.fullmatch(normalized)):
        raise ValueError("alias_label")
    return normalized


def build(context: dict, approved_rules: dict[str, dict]) -> dict:
    """Wrap an unchanged v3 context; alias targets must be currently projected c IDs.

    `approved_rules` is passed by the Mac catalogue projector from its already
    authorized column fragment. Descriptions and user text are never read here.
    """
    if type(context) is not dict or context.get("version") != 3:
        raise ValueError("alias_context_version")
    columns = context.get("columns")
    if type(columns) is not list or len(columns) > MAX_COLUMNS:
        raise ValueError("alias_context_columns")
    visible = {row.get("id") for row in columns if type(row) is dict}
    if len(visible) != len(columns) or any(type(k) is not str or not re.fullmatch(r"c[1-9][0-9]*", k)
                                            for k in visible):
        raise ValueError("alias_context_columns")
    if type(approved_rules) is not dict or set(approved_rules) - visible:
        raise ValueError("alias_source_scope")
    bindings = []
    canonical_labels = {
        column["id"]: _label(column["name"])
        for column in columns
    }
    for column in columns:
        key = column["id"]
        rules = approved_rules.get(key, {})
        if type(rules) is not dict:
            raise ValueError("alias_rules")
        aliases = rules.get("aliases", ())
        if type(aliases) not in (tuple, list) or len(aliases) > MAX_PER_COLUMN:
            raise ValueError("alias_count")
        seen = set()
        for raw in aliases:
            label = _label(raw)
            if label in _RESERVED or label == canonical_labels[key]:
                continue
            if label not in seen:
                seen.add(label)
                bindings.append({"column": key, "label": label, "provenance": "approved_catalogue_alias"})
    if len(bindings) > MAX_ALIASES:
        raise ValueError("alias_budget")
    return {"version": 4, "context": context, "column_aliases": bindings}
