"""Independent, content-free cross-check of the private dynamic gateway journal.

Use only after termination. The operator supplies ACL-checked records, an independently
verified runtime and its protected counters. This module cannot contact a peer, release
a receipt, retry an operation or verify the application's numerical result.
"""
import re

from . import comparison_record, dynamic_plan, fixture, private_record, runtime_worker, trace
from .gpu_kit import require

LIMIT = dynamic_plan.LIMIT
MEASURED = "input_tokens output_tokens valid first_ns total_ns".split()
FIELDS = {
    "dhealth": "outcome elapsed_ms",
    "dreserve": "",
    "dplan": ("intent follow_up prior named_filter edit changed_measure has_measure dimensions "
              "links input_tokens output_tokens"),
    "danswer": ("outcome elapsed_ms reserved handler_dispatched worker_called measured uncertain "
                "invalid_input worker_unavailable refusal"),
}
FLAGS = set("reserved handler_dispatched worker_called measured uncertain invalid_input worker_unavailable "
            "valid follow_up prior named_filter changed_measure has_measure".split())
ENUMS = {"intent": dynamic_plan.ENUMS["intent"].split(), "edit": dynamic_plan.ENUMS["edit"].split(),
         "outcome": trace.OUTCOMES, "refusal": runtime_worker.PLAN_ERRORS | {"invalid_output"}}
BOUNDS = {"elapsed_ms": trace.MAX_DURATION_MS, "first_ns": 120 * 10**9, "total_ns": 120 * 10**9,
          "input_tokens": 6144, "output_tokens": 2048, "dimensions": 4, "links": 5}
SUMMARY = "arrivals terminal reservations dispatched settled local_idle coverage held comparison".split()
BOOL = set("local_idle coverage held transport_complete active_runtime gateway_covered closed".split())


def check_row(kind, row):
    expected = set(FIELDS[kind].split())
    if kind == "danswer" and row.get("measured") is True:
        expected.update(MEASURED)
    require(set(row) == expected, "journal_shape")
    for key, value in row.items():
        if key in ENUMS:
            if key == "refusal" and value is None:
                continue
            require(type(value) is str and value in ENUMS[key], "journal_enum")
        elif key in FLAGS:
            require(type(value) is bool, "journal_flag")
        else:
            low = 1 if key in MEASURED else 0
            require(type(value) is int and low <= value <= BOUNDS[key], "journal_bound")
    if "first_ns" in row:
        require(row["first_ns"] <= row["total_ns"], "journal_clock")


def check_summary(summary):
    require(set(summary) == set(SUMMARY), "journal_summary")
    comparison = summary["comparison"]
    if comparison is not None:
        require(type(comparison) is dict and set(comparison) == set(comparison_record.CLOSE), "journal_comparison")
    for key, value in (*summary.items(), *(comparison or {}).items()):
        if key == "comparison" or (key == "active_runtime" and value is None):
            continue
        require(type(value) is bool if key in BOOL else type(value) is int and 0 <= value <= 2 * LIMIT,
                "journal_summary")


def matched(position, records, counts):
    if set(records) != set(FIELDS):
        return False
    plan, answer = records["dplan"], records["danswer"]
    if not (answer["outcome"] == records["dhealth"]["outcome"] == "ok"
            and answer["reserved"] and answer["handler_dispatched"] and answer["worker_called"]
            and answer["measured"] and answer["valid"] and not answer["uncertain"]
            and not answer["invalid_input"] and not answer["worker_unavailable"] and answer["refusal"] is None):
        return False
    required = (f"input_{position}", f"output_{position}", f"first_{position}_us", f"elapsed_{position}_us")
    if any(type(counts.get(k)) is not int for k in required):
        return False
    return (answer["input_tokens"] == plan["input_tokens"] == counts.get(f"input_{position}")
            and answer["output_tokens"] == plan["output_tokens"] == counts.get(f"output_{position}")
            and round(answer["first_ns"] / 1000) == counts.get(f"first_{position}_us")
            and round(answer["total_ns"] / 1000) == counts.get(f"elapsed_{position}_us")
            and counts.get(f"match_{position}") is True)


def inspect(run, entries, counts):
    """Read bounded (record kind, internal UUID, raw bytes) tuples. Return no identifiers."""
    runtime = private_record.external_id(run)
    require(type(counts) is dict and len(counts) <= 256, "journal_counters")
    for key, value in counts.items():
        require(type(key) is str and len(key) <= 64 and type(value) in (bool, int)
                and 0 <= value <= 10**10, "journal_counters")
    ids, rows, summary = {}, {}, None
    for n, (kind, key, raw) in enumerate(entries):
        require(n <= LIMIT * len(FIELDS) and type(raw) is bytes and 0 < len(raw) <= 2048, "journal_size")
        correlation = private_record.external_id(key)
        row = fixture.decode(raw, 2048)
        require(fixture.encode(row) == raw and row.pop("runtime", None) == runtime, "journal_runtime")
        if kind == "dsummary":
            require(correlation == runtime and summary is None, "journal_duplicate")
            check_summary(row)
            summary = row
            continue
        position = row.pop("position", None)
        require(type(kind) is str and kind in FIELDS and type(position) is int and 1 <= position <= LIMIT, "journal_order")
        require(correlation != runtime and ids.setdefault(position, correlation) == correlation
                and len(set(ids.values())) == len(ids), "journal_correlation")
        outcomes = rows.setdefault(position, {})
        require(kind not in outcomes, "journal_duplicate")
        check_row(kind, row)
        outcomes[kind] = row

    size = len(rows)
    transport = dict(zip(comparison_record.CLOSE, (True, size, 2 * size, size, 0, 0, 0, True, True), strict=True))
    expected = dict(arrivals=2 * size, terminal=2 * size, reservations=size, dispatched=size, settled=size,
                    local_idle=True, coverage=True, held=False, comparison=transport)
    final = dict(transport, closed=True, held=False, measured=size, validated=size, matches=size, health=size,
                 active=0, queued=0, unavailable=0, invalid_inputs=0, invalid_outputs=0, token_mismatches=0)
    # A shortened summary must not hide another measured attempt.
    extra = any(int(match[1]) not in rows for key in counts
                if (match := re.fullmatch(r"(?:input|output|match|wait|service|drain|first|elapsed)_(\d+)(?:_us)?", key)))
    complete = (not extra and size > 0 and sorted(rows) == list(range(1, size + 1)) and summary == expected
                and all(type(counts.get(k)) is type(v) and counts[k] == v for k, v in final.items())
                and all(matched(i, r, counts) for i, r in rows.items()))
    return dict(locally_matched=complete, preclose=summary, rows=rows)
