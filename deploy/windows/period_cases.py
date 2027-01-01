"""Windows synthetic development controls for MAC-K23-001. No holdout, labels or business rows on the wire."""
from dataclasses import dataclass
from hashlib import sha256

from . import fixture, history_budget, proposal, qualification_case as seed, token_budget
from .runtime_worker import ANNUAL_MASK

CHECKPOINTS = (5, 20, 50, 100)
MIX = ("en",) * 7 + ("hi_en",) * 2 + ("hi",)
FROZEN = "265dd39d319c6ea89efee1ff114433e4554e04ff4fb68da7fd8ee9ebf86b7182"
TOKEN_COUNTS = "cdcf31ceb883867feba5686e8f0842cf1ae66fcb3af2c2991b366963f9af3573"
FIELDS = ("action", "metric", "period", "dimensions", "changes", "population", "source", "top_n", "comparison")


@dataclass(frozen=True, repr=False)
class Case:
    group: str
    position: int
    language: str
    target: int
    payload: dict


def examples(control):
    """One fixed seed and 99 independent follow-ups. Translations stay in the same development family."""
    initial = proposal.servable(seed.validate(fixture.encode(control) + b"\n", "adapter"))
    text = initial["request"]
    seed.check(text.count("2024") == 1 and initial["state"]["year"] == 2025
               and initial["state"]["excluded"] == ["e8"], "seed_changed")
    for turn in range(2, 101):
        year = 2024 if turn % 2 == 0 else 2025
        cues = [dict(source=n, topic="annual") for n in history_budget.sources(turn - 1)]
        packet = proposal.request(dict(initial, request=text.replace("2024", str(year)),
                                       summary=fixture.encode(cues).decode(),
                                       state=dict(initial["state"], year=2025 if year == 2024 else 2024)))
        seed.check(turn != 2 or fixture.encode(packet) == fixture.encode(control), "seed_encoding")
        yield Case("history", turn, "en", year, packet)

    # The ten variants belong to one case, separate from the original 99-turn English replay.
    year = "2024"
    body = text[0].lower() + text[1:]
    variants = (text, "Please " + body, text.replace("these", "the same"),
                text.replace("Keep", "Retain"), text.replace("Keep", "Reuse"),
                text.replace("Keep", "Apply"), "For " + year + ", " + body.split(" for ")[0] + ".",
                year + " ke liye ye filters rakho.", "Same filters " + year + " ke liye rakhiye.",
                year + " के लिए यही फ़िल्टर रखें।")
    seed.check(len(set(variants)) == len(MIX) and all(year in v for v in variants), "language_family")
    for n, (language, request) in enumerate(zip(MIX, variants, strict=True), start=1):
        yield Case("languages", n, language, 2024, proposal.request(dict(initial, request=request)))


def digest(cases):
    data = sha256()
    for case in cases:
        data.update(fixture.encode([case.group, case.position, case.language, case.target, case.payload]) + b"\n")
    return data.hexdigest()


def frozen(control):
    cases = tuple(examples(control))
    seed.check(len(cases) == 109 and digest(cases) == FROZEN, "period_cases_drift")
    return cases


def calendar(year):
    return {"start": f"{year}-01-01", "end_exclusive": f"{year + 1}-01-01"}


def misses(case, value):
    """Score an independently validated delta. A valid but incorrect year is a semantic miss."""
    base = proposal.servable(case.payload)
    proposal.guard(base, value)
    expected = dict(action="analysis", metric="e1", period=calendar(case.target), dimensions=[], changes=[],
                    population="all_permitted", source=None, top_n=None, comparison="none")
    actual = value.copy()
    for key in ("population", "comparison"):
        if actual[key] == "inherit":
            actual[key] = base["state"][key]
    return tuple(k for k in FIELDS if actual[k] != expected[k])


def adverse(candidate):
    for delta in (dict(period={"start": "2024-02-31", "end_exclusive": "2025-01-01"}),
                  dict(metric="e9"), dict(dimensions=["e2"]), dict(population="rank", top_n=5),
                  dict(population="fixed", source="e3"), dict(action="publish"), dict(comparison="prior_year"),
                  dict(changes=[dict(field="e2", operation="remove", values=[])]),
                  dict(result=350), dict(tool_calls=[])):
        yield dict(candidate, **delta)


def verify_annual_sampler(job, compiled, tokenizer, value, target):
    """MAC-K23-009. Exhaust the independent diagnostic grid, never use its values as model input."""
    from itertools import product

    from jsonschema import Draft202012Validator, FormatChecker
    import xgrammar as xgr
    from .runtime_worker import sampler_schema

    original = Draft202012Validator(job.schema, format_checker=FormatChecker())
    allowed = Draft202012Validator(sampler_schema(job), format_checker=FormatChecker())
    admitted = exact = other = 0
    for start, end, population, comparison, count in product(
            (2024, 2025), (2025, 2026), ("inherit", "all_permitted", "fixed", "rank"),
            ("none", "inherit", "prior_year"), (None, 1)):
        sample = dict(value, period=dict(start=f"{start}-01-01", end_exclusive=f"{end}-01-01"),
                      population=population, comparison=comparison, top_n=count)
        seed.check(original.is_valid(sample), "decoder_contract")
        expected = (end == start + 1 and population in ("inherit", "all_permitted")
                    and comparison in ("none", "inherit") and count is None)
        data = fixture.encode(sample).decode()
        tokens = tokenizer.encode(data, add_special_tokens=False)
        matcher = xgr.GrammarMatcher(compiled, terminate_without_stop_token=True)
        masked = all(matcher.accept_token(i) for i in tokens) and matcher.is_terminated()
        seed.check(allowed.is_valid(sample) == masked == expected, "annual_mask")
        try:
            proposal.guard(job.context, sample)
        except fixture.Rejected:
            seed.check(not expected, "expected_accepted")
        else:
            seed.check(expected, "protected_edit")
            admitted += 1
            exact += int(start == target)
            other += int(start != target)
    seed.check((admitted, exact, other) == (8, 4, 4), "annual_choices")


def measure(tokenizer, compiler, control):
    import xgrammar as xgr
    from vllm.v1.structured_output.backend_xgrammar import validate_xgrammar_grammar
    from .runtime_worker import sampler_schema, sampling

    cases = frozen(control)
    counts, recent = [], []
    compiled = None
    for case in cases:
        job, _ = seed.checked_render(tokenizer, case.payload)
        seed.check(job.output == 2048 and job.context["state"]["excluded"] == ["e8"], "protected_fields")
        seed.check(sha256(fixture.encode(sampler_schema(job))).hexdigest() == ANNUAL_MASK, "sampler_drift")
        if compiled is None:
            validate_xgrammar_grammar(sampling(job))
            compiled = compiler.compile_json_schema(sampler_schema(job))
        value = dict(fixture.FIXTURES["fixture:t4"], population="all_permitted", source=None, dimensions=[],
                     period=calendar(case.target))
        if case.group == "history" and case.position in (2, 3):
            verify_annual_sampler(job, compiled, tokenizer, value, case.target)
        output = fixture.encode(value).decode()
        ids = tokenizer.encode(output, add_special_tokens=False)
        matcher = xgr.GrammarMatcher(compiled, terminate_without_stop_token=True)
        seed.check(all(matcher.accept_token(i) for i in ids) and matcher.is_terminated(), "grammar")
        checked = proposal.validate_output(job, tokenizer, output, len(ids), "stop")
        seed.check(not misses(case, checked), "reference_mismatch")
        opposite = dict(value, period=calendar(job.context["state"]["year"]))
        seed.check(misses(case, opposite) == ("period",), "unscored_semantic_miss")
        counts.append(len(job.ids))
        recent.append(job.sections["recent_and_summary"])
    refusals = 0
    for bad in adverse(value):
        output = fixture.encode(bad).decode()
        try:
            proposal.validate_output(job, tokenizer, output, len(tokenizer.encode(output, add_special_tokens=False)),
                                     "stop")
        except fixture.Rejected:
            refusals += 1
    return report(dict(freeze=FROZEN, mode="cpu_reference", families=1, history_calls=99, translations=10,
                       rendered=counts, peak_recent=max(recent), reference_matches=len(counts),
                       wrong_year_detected=len(counts), invalid_outputs_rejected=refusals, output_reserve=2048))


def report(row):
    fixed = dict(freeze=FROZEN, mode="cpu_reference", families=1, history_calls=99, translations=10,
                 reference_matches=109, wrong_year_detected=109, invalid_outputs_rejected=10, output_reserve=2048)
    seed.check(type(row) is dict and row.keys() == fixed.keys() | {"rendered", "peak_recent"}
               and all(type(row[k]) is type(v) and row[k] == v for k, v in fixed.items()), "period_scope")
    counts = row["rendered"]
    seed.check(type(counts) is list and len(counts) == 109 and counts[0] == counts[99] == 400
               and type(row["peak_recent"]) is int and 0 < row["peak_recent"] <= history_budget.CAP, "period_counts")
    for n in counts:
        token_budget.enforce_count(n, row["output_reserve"])
    seed.check(sha256(fixture.encode(counts)).hexdigest() == TOKEN_COUNTS and row["peak_recent"] == 138,
               "period_token_drift")
    return row
