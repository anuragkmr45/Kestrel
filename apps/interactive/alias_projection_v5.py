"""Isolated v5 wrapper adding only relevance-filtered certified metric aliases."""
from __future__ import annotations

import re

from apps.interactive.alias_projection_v4 import (
    _RESERVED,
    MAX_ENVELOPE_BYTES,
    BoundEnvelope,
    _label,
)
from apps.interactive.alias_projection_v4 import bridge_payload as bridge_payload_v4
from apps.interactive.alias_projection_v4 import build_from_fragment as build_from_fragment_v4
from apps.interactive.catalogue import annotation
from apps.interactive.context import Fragment, metric_description
from apps.interactive.language import folded, literal, noun_forms
from apps.interactive.wire import Context
from src.kestrel.http.contract import decode, encode

MAX_METRICS = 8
MAX_ALIASES_PER_METRIC = 6
MAX_METRIC_ALIASES = 48
OUTER_MAX_BYTES = 32_768


def _metric_bindings(context: Context, fragment: Fragment) -> list[dict]:
    """Project only approved aliases for visible, same-fragment canonical metrics."""
    if type(context) is not Context or type(fragment) is not Fragment:
        raise ValueError("metric_alias_fragment_shape")
    release = getattr(fragment.access, "release", None)
    trusted_snapshot = getattr(release, "hex", None)
    if type(trusted_snapshot) is not str or context.snapshot != trusted_snapshot:
        raise ValueError("metric_alias_snapshot_binding")
    if len(context.metrics) > MAX_METRICS:
        raise ValueError("metric_alias_budget")

    question = folded(context.question)
    rows, seen = [], set()
    per_metric = {}
    projected = {item.id: item for item in context.metrics}
    for key, metric in projected.items():
        raw = fragment.metrics.get(key)
        identity = fragment.keys.get(key)
        table_identity = fragment.keys.get(metric.table)
        required = {"operation", "description", "field", "grain", "requires", "calendar", "unit",
                    "timezone", "dimensions", "version"}
        if (type(raw) is not dict or type(identity) is not list or len(identity) != 4
                or identity[0] != "m" or type(identity[1]) is not int
                or type(identity[2]) is not str or not identity[2]
                or type(identity[3]) is not int or identity[3] != raw.get("version")
                or type(table_identity) is not list or len(table_identity) != 2
                or identity[1] != table_identity[1] or raw.get("unit") != metric.unit
                or not required <= set(raw) or type(raw["version"]) is not int or raw["version"] < 1
                or type(raw["operation"]) is not str or type(raw["description"]) is not str
                or type(raw["field"]) is not str or type(raw["grain"]) is not str
                or type(raw["requires"]) not in (list, tuple)
                or any(type(value) is not str for value in raw["requires"])
                or type(raw["calendar"]) is not str or type(raw["timezone"]) is not str
                or ("where" in raw and type(raw["where"]) is not dict)
                or ("aliases" in raw and type(raw["aliases"]) not in (list, tuple))
                or any(type(value) is not str for value in raw.get("aliases", ()))
                or ("date" in raw and type(raw["date"]) is not str)
                or type(raw["dimensions"]) not in (list, tuple)
                or any(type(value) is not str for value in raw["dimensions"])):
            raise ValueError("metric_alias_projection_binding")
        aliases = raw.get("aliases", ())

        # Verify all context fields that are deterministically projected from the
        # same Fragment. Conditions remain private in Fragment and are not copied.
        expected_definition = metric_description(raw, annotation(raw.get("description"), 150))
        date_ids = [column.id for column in context.columns
                    if column.table == metric.table and column.name == raw.get("date")]
        expected_date = date_ids[0] if raw.get("date") and len(date_ids) == 1 else ""
        dimensions = []
        for column in context.columns:
            table = fragment.tables.get(column.table, {})
            qualified = f"{table.get('schema', '')}.{table.get('name', '')}.{column.name}"
            if ((column.table == metric.table and column.name in raw.get("dimensions", ()))
                    or qualified in raw.get("dimensions", ())):
                dimensions.append(column.id)
        if (metric.definition != expected_definition or metric.date != expected_date
                or metric.dimensions != dimensions):
            raise ValueError("metric_alias_projection_binding")

        canonical = folded(metric.name)
        for raw_alias in aliases:
            if type(raw_alias) is not str:
                raise ValueError("metric_alias_source_shape")
            normalized = folded(raw_alias)
            forms = {folded(form) for form in noun_forms(normalized)}
            if not any(re.search(literal(form), question) for form in forms):
                continue
            label = _label(raw_alias)
            if label in _RESERVED or label == canonical:
                continue
            pair = (key, label)
            if pair in seen:
                continue
            seen.add(pair)
            per_metric[key] = per_metric.get(key, 0) + 1
            if per_metric[key] > MAX_ALIASES_PER_METRIC:
                raise ValueError("metric_alias_budget")
            rows.append({"metric": key, "label": label, "provenance": "approved_metric_alias"})
    if len(rows) > MAX_METRIC_ALIASES:
        raise ValueError("metric_alias_budget")
    return rows


def build_from_fragment(context: Context, fragment: Fragment) -> BoundEnvelope:
    """Wrap frozen v4 content and add an exact v5 metric alias sidecar."""
    base = build_from_fragment_v4(context, fragment)
    metric_aliases = _metric_bindings(context, fragment)
    # Keep canonical-only requests byte-for-byte on the v4 path; the v5 wrapper
    # is needed only when at least one relevant approved metric alias is used.
    if not metric_aliases:
        return base
    base_v4 = decode(base.body, MAX_ENVELOPE_BYTES)
    envelope = {"version": 5, "base_v4": base_v4, "metric_aliases": metric_aliases}
    return BoundEnvelope(encode(envelope, MAX_ENVELOPE_BYTES), base.expected_snapshot)


def bridge_payload(context: Context, fragment: Fragment) -> BoundEnvelope:
    """Replace only the serialized model input; retain v4 Bridge and caller bindings."""
    v4_outer = bridge_payload_v4(context, fragment)
    outer = decode(v4_outer.body, OUTER_MAX_BYTES)
    inner = decode(build_from_fragment(context, fragment).body, MAX_ENVELOPE_BYTES)
    if (type(outer) is not dict or set(outer) != {"model", "messages", "temperature", "stream", "max_tokens"}
            or type(outer["messages"]) is not list or len(outer["messages"]) != 1):
        raise ValueError("metric_alias_bridge_payload")
    outer["messages"][0]["content"] = encode(inner, MAX_ENVELOPE_BYTES).decode("utf-8")
    return BoundEnvelope(encode(outer, OUTER_MAX_BYTES), v4_outer.expected_snapshot)
