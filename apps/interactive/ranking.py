"""Check requested ordering independently of the model, retaining explicit tie semantics."""

import re

from apps.interactive.language import COUNT_WORDS, cues
from apps.interactive.period_check import calendar_mentions
from apps.interactive.query import check

_HIGH = r"(?:top|highest|greatest|largest|biggest|longest|leading|best|most)"
_LOW = r"(?:bottom|lowest|least|smallest|fewest|shortest|trailing|worst)"
_QUANTITY = r"(?P<n>\d{1,4}|" + "|".join(COUNT_WORDS) + r")(?![\w\u0900-\u097f])"


# The v3 plan supports "top N" and equal leaders, but no ordinal row selector.
# Remove only recognized date expressions, e.g. "second quarter of 2031".
_ORDINAL = re.compile(
    r"(?<![\w\u0900-\u097f])(?:\d+(?:st|nd|rd|th)|second|third|fourth|fifth|sixth|seventh|eighth|ninth|"
    r"tenth|eleventh|twelfth|thirteenth|fourteenth|fifteenth|sixteenth|seventeenth|eighteenth|nineteenth|"
    r"twentieth|thirtieth|fortieth|fiftieth|sixtieth|seventieth|eightieth|ninetieth|hundredth|nth|"
    r"runner[s]?[- ]up|penultimate|दूसर[ाेी]|तीसर[ाेी]|चौथ[ाेी]|पांचव[ाेी]|द्वितीय|तृतीय|"
    r"d(?:oo|u)sr[aie]|teesr[iae]|tisr[iae]|chauth[iae])(?![\w\u0900-\u097f])"
    r"|\bnext[- ](?:highest|lowest|best|worst|largest|smallest)\b"
    r"|\b(?:rank(?:ed|ing)?|position|place)\s*(?:number|no\.?|#|=)?\s*\d+\b"
    r"|#\s*\d+\b"
)


def check_ordinals(text):
    remainder = list(text)
    for span in calendar_mentions(text):
        remainder[span.start() : span.end()] = " " * (span.end() - span.start())
    check(not _ORDINAL.search("".join(remainder)), "grouping")


def direction(text):
    # "at least" and "at most" introduce a numeric predicate.
    text = re.sub(r"\b(?:at|the very) (?:least|most)\b", " ", text)
    high = bool(re.search(r"\b" + _HIGH + r"\b", text))
    low = bool(re.search(r"\b" + _LOW + r"\b", text))
    if re.search(r"(?:\b(?:which|kaun|kis|konsa)\b|कौन|किस)", text):
        high |= bool(re.search(r"\bmax\b", text)) and not low
        low |= bool(re.search(r"\bmin\b", text)) and not high
    return high, low


def requested_limit(text):
    # Mask both the comparative and its operand for the rank-only scan.
    # Keep a separator so neither neighbour becomes adjacent to another limit.
    # Predicate checks independently see the untouched question.
    text = re.sub(
        r"\bat\s+(?:least|most)\s+(?:[+-]?\d+(?:\.\d+)?\b|" + _QUANTITY + r")",
        " | ",
        text,
    )
    candidates = set()
    for pattern in (
        r"\b(?:" + _HIGH + "|" + _LOW + r"|which|first)\s+" + _QUANTITY,
        r"(?<![\w\u0900-\u097f])" + _QUANTITY + r"\s+(?:" + _HIGH + "|" + _LOW + r")\b",
    ):
        for match in re.finditer(pattern, text):
            n = match["n"]
            candidates.add(int(n) if n.isdecimal() else COUNT_WORDS[n])
    check(len(candidates) <= 1, "grouping")
    return next(iter(candidates), None)


def include_ties(ctx, fragment, p, raw):
    if p.rank == "none":
        return False
    text = cues(ctx.question)
    if re.search(r"\b(?:include|including|with|all|retain|keep) (?:all )?(?:ties|tied)\b", text):
        return True
    if raw.edit != "exclude_first" and any(direction(text)):
        return p.limit == 1 and requested_limit(text) is None
    return bool(raw.follow_up and fragment.saved and fragment.saved["state"].get("include_ties"))


def verify_ranking(ctx, p, raw):
    text = cues(ctx.question)
    prior = ctx.state if raw.follow_up else None
    check_ordinals(text)
    high, low = direction(text)
    count = requested_limit(text)
    same = bool(prior and (p.rank, p.limit) == (prior.rank, prior.limit))
    growing = bool(re.search(r"\b(?:increase[ds]?|growth|grew|gain(?:s|ed)?|rose)\b", text))
    falling = bool(re.search(r"\b(?:decline[ds]?|decrease[ds]?|fell|drop(?:ped)?|shrank)\b", text))
    if p.comparison != "none" and (growing or falling):
        check(not (growing and falling), "calculation")
        if p.rank != "none" or re.search(r"\b(?:which|only|where|had|showing|experienced)\b", text):
            check(p.calculation == ("growth" if growing else "decline"), "calculation")
    if p.calculation in ("growth", "decline") and not (prior and prior.calculation == p.calculation):
        check(
            p.comparison != "none" and (growing if p.calculation == "growth" else falling), "calculation"
        )
    if raw.edit == "exclude_first":
        check(
            prior
            and not (high and low)
            and (not high or prior.rank == "top")
            and (not low or prior.rank == "bottom"),
            "grouping",
        )
        check(count in (None, 1), "grouping")
        return
    if p.rank in ("top", "bottom"):
        check(
            len(p.measures) == 1 and p.calculation not in ("running_total", "percent_of_total"),
            "grouping",
        )
        check(p.order in ("auto", "desc" if p.rank == "top" else "asc"), "grouping")
        if p.comparison != "none" and re.search(
            r"\b(?:change|increase|growth|decline|decrease|difference)\b", text
        ):
            check(
                p.calculation in ("decline", "growth") or p.comparison == "percent_change", "calculation"
            )
            if re.search(r"%|\b(?:percent|percentage)\b", text):
                check(p.comparison == "percent_change", "calculation")
        check(high or low or same or re.search(r"\b(?:first|last)\s+\d+\b", text), "grouping")
    if high or low:
        check(not (high and low), "grouping")
        side = "top" if high else "bottom"
        if count is not None or re.search(
            r"\b(?:top|bottom|which|who|where|what|kis|kaun)\b|कौन|किस", text
        ):
            check(p.rank == side and p.limit == (1 if count is None else count), "grouping")
        elif p.rank != "none":
            check(p.rank == side and p.limit == 1, "grouping")
        elif p.dimensions or p.grain != "none":
            # "Highest duration by category" may ask for MAX within each
            # group. It must not turn into an unrelated unranked sum.
            check(
                p.order == ("desc" if high else "asc")
                or all(m.aggregate == ("max" if high else "min") for m in p.measures),
                "grouping",
            )
        else:
            check(all(m.aggregate == ("max" if high else "min") for m in p.measures), "metric")
    if raw.rank == "same":
        check(
            prior
            and re.search(
                r"\b(?:same|those|these|them|remaining|previous|selected|members|cohort)\b", text
            ),
            "grouping",
        )
    if re.search(r"\b(?:ascending|smallest first|low to high)\b", text):
        check(p.order == "asc" or p.rank == "bottom", "grouping")
    if re.search(r"\b(?:descending|largest first|high to low)\b", text):
        check(p.order == "desc" or p.rank == "top", "grouping")
