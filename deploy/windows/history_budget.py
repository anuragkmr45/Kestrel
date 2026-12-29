"""Windows v1 history budget on independent development controls. No oracle, engine or weights."""
import json
import subprocess
import sys

from . import development_cases, fixture, proposal, template_probe, token_budget
from .template_probe import require

SECTION = "recent_and_summary"
CAP = fixture.PROFILE["allocations"][SECTION]
FIELDS = {"positions", "peak_cues", "empty_input", "peak_input", "peak_recent",
          "wide_recent", "boundary_recent", "boundary_input", "negative_controls", "output_reserve"}
SCHEDULE = {
    "new_branch": (0, 0), "early": (4, 4), "pressure_carried": (5, 5),
    "idle_pending": (8, 0), "saved": (8, 8), "recalled": (9, 8),
    "coalesced": (9, 9), "superseded": (10, 10), "full_window": (16, 16),
    "withdrawn": (9, None),
}


def cited(head, saved):
    """A missing accepted summary leaves recent topics. Failed citation authorization drops both."""
    require(type(head) is int and 0 <= head < 2**53)
    if saved is None:
        return []
    require(type(saved) is int and (saved == 0 or 4 <= saved <= head))
    recent = range(head, max(0, head - 3), -1)
    older = range(max(0, saved - 3), max(0, saved - 11), -1)
    return [*recent, *older]


def sources(head):
    """Simulate ordinary idle compaction after each eight turns, without early pressure."""
    require(type(head) is int and 0 <= head < 100)
    return cited(head, head - head % 8)


def schedule(tokenizer, control):
    """MAC-R09-003. Only vary authorized optional cues on the original development control."""
    from . import context_limit

    base = context_limit.control(control)
    expected = proposal.prepare(tokenizer, control)
    counts = {}
    for name, (head, saved) in SCHEDULE.items():
        history = [dict(source=n, topic="annual") for n in cited(head, saved)]
        data = dict(base, summary=fixture.encode(history).decode() if history else "")
        packet = proposal.request(data)
        require(proposal.servable(packet) == data and proposal.summary(data["summary"]) == history)
        job = proposal.prepare(tokenizer, packet)
        require(job.schema == expected.schema and job.output == expected.output
                and job.context == dict(expected.context, summary=data["summary"])
                and job.context["state"]["excluded"] == ["e8"] and job.context["editable"] == ["period"])
        counts[name] = [len(history), len(fixture.encode(packet)), job.sections[SECTION], len(job.ids)]
    return schedule_report(counts)


def schedule_report(counts):
    require(type(counts) is dict and counts.keys() == SCHEDULE.keys())
    for key, values in counts.items():
        require(type(values) is list and len(values) == 4 and all(type(n) is int for n in values))
        cues, size, section, tokens = values
        require(cues == len(cited(*SCHEDULE[key])) and 0 < size <= fixture.MAX_BODY
                and 0 < section <= CAP and section < tokens)
        token_budget.enforce_count(tokens, fixture.PROFILE["output_cap"])
    require(counts["withdrawn"] == counts["new_branch"]
            and counts["idle_pending"][3] < counts["saved"][3] < counts["full_window"][3]
            and counts["recalled"][3] < counts["coalesced"][3])
    return counts


def payload(cues, request="fixture:analysis"):
    # Fixed Windows development input. No answers, expected periods or history text.
    context = development_cases.exclusion()
    context.update(request=request, summary=fixture.encode(cues).decode() if cues else "")
    return proposal.request(context)


def reject_controls():
    cue = dict(source=1, topic="annual")
    invalid = [[dict(cue, instruction="untrusted")], [dict(cue, operation="remove")],
               [dict(cue, topic="reverse_exclusion")], [dict(cue, source=True)], [cue, cue],
               [cue, dict(cue, source=2)], [dict(cue, source=2**53)],
               [dict(cue, source=i) for i in range(12, 0, -1)]]
    for bad in invalid:
        try:
            proposal.servable(payload(bad))
        except fixture.Rejected as exc:
            require(exc.status == 422)
        else:
            raise ValueError("accepted_history")
    return len(invalid)


def measure(tokenizer):
    negative = reject_controls()
    base = proposal.prepare(tokenizer, payload([]))

    def render(cues, request="fixture:analysis"):
        packet = payload(cues, request)
        context = proposal.servable(packet)
        require(proposal.summary(context["summary"]) == cues)
        job = proposal.prepare(tokenizer, packet)
        require(job.schema == base.schema and job.context["state"] == base.context["state"]
                and job.context["editable"] == ["period"] and job.context["aliases"] == base.context["aliases"])
        require(all(job.schema["properties"][key] == {"const": []} for key in ("dimensions", "changes")))
        return job

    peak_cues = peak_input = peak_recent = 0
    for head in range(100):
        ordinals = sources(head)
        require(ordinals == sorted(set(ordinals), reverse=True) and all(0 < n <= head for n in ordinals))
        job = render([dict(source=n, topic="annual") for n in ordinals])
        peak_cues = max(peak_cues, len(ordinals))
        peak_input = max(peak_input, len(job.ids))
        peak_recent = max(peak_recent, job.sections[SECTION])

    # Separate stress case. Largest safe ordinals and all four presentation topics.
    wide = [dict(source=2**53 - 1 - i, topic=proposal.TOPICS[i % 4]) for i in range(11)]
    wide_recent = render(wide).sections[SECTION]
    count = CAP - render(wide, " x").sections[SECTION] + 1
    require(count > 0)
    boundary = render(wide, " x" * count)
    require(boundary.sections[SECTION] == CAP)
    oversized = " x" * (count + 1)
    sample = fixture.encode({"request": oversized, "summary": boundary.context["summary"]}).decode()
    require(len(tokenizer.encode(sample, add_special_tokens=False, truncation=False)) == CAP + 1)
    try:
        render(wide, oversized)
    except fixture.Rejected as exc:
        require(exc.code == "input_budget")
    else:
        raise ValueError("history_overflow")
    return dict(positions=100, peak_cues=peak_cues, empty_input=len(base.ids), peak_input=peak_input,
                peak_recent=peak_recent, wide_recent=wide_recent, boundary_recent=boundary.sections[SECTION],
                boundary_input=len(boundary.ids), negative_controls=negative + 1, output_reserve=base.output)


def public_report(raw):
    row = fixture.decode(raw, 1024)
    require(row.keys() == FIELDS and all(type(v) is int and v > 0 for v in row.values()))
    require(row["positions"] == 100 and row["peak_cues"] == 11 and row["negative_controls"] == 9)
    require(row["peak_recent"] <= row["wide_recent"] <= row["boundary_recent"] == CAP)
    require(row["empty_input"] < row["peak_input"] < row["boundary_input"])
    require(row["output_reserve"] == fixture.PROFILE["output_cap"])
    token_budget.enforce_count(row["boundary_input"], row["output_reserve"])
    return dict(row, synthetic=True, live_model=False)


if __name__ == "__main__":
    if sys.argv[1:] == ["--cpu"]:
        template_probe.check_receiver()
        print(json.dumps(measure(token_budget.load_local("/tokenizer")), sort_keys=True))
    elif not sys.argv[1:]:
        try:
            print(json.dumps(public_report(template_probe.invoke("history_budget")), sort_keys=True))
        except (OSError, RuntimeError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            sys.exit("History check held. Verify local tokenizer, projection and section limits.")
    else:
        sys.exit("No host options accepted")
