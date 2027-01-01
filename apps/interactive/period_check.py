"""Independent reporting-window checks. Compare the proposal, never fill in a missing date."""

import calendar
import re
from datetime import date, timedelta

from apps.interactive.language import COUNT_WORDS
from apps.interactive.query import calendar_shift, check, periods

# Calendar vocabulary is separate from business aliases. Only a dated expression
# uses a month name; an entity or a modal verb such as "may" is not itself a date.
_MONTHS = {
    name[i].casefold(): i for name in (calendar.month_name, calendar.month_abbr) for i in range(1, 13)
}
for language in (
    "जनवरी फरवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर",
    "janvari farvari march april mai june july agast sitambar aktubar navambar disambar",
):
    _MONTHS.update({label: i for i, label in enumerate(language.split(), 1)})
_MONTHS.update({"sept": 9, "फ़रवरी": 2, "सितम्बर": 9, "अक्टूबर": 10, "नवम्बर": 11, "दिसम्बर": 12})
_ORDINALS = {
    word: number
    for number, words in enumerate(
        (
            "first 1st पहली pehli",
            "second 2nd दूसरी doosri dusri",
            "third 3rd तीसरी teesri",
            "fourth 4th चौथी chauthi",
        ),
        1,
    )
    for word in words.split()
}
_YEAR = r"[1-9]\d{3}"
_M = r"(?:" + "|".join(map(re.escape, sorted(_MONTHS, key=len, reverse=True))) + r")\.?"
_Q = r"(?:q\s*[1-4]|quarter\s+[1-4]|(?:" + "|".join(_ORDINALS) + r")\s+quarter)"
_TAG = rf"(?:{_M}|{_Q})"
_DATES = re.compile(
    rf"(?<![\w\u0900-\u097f])(?<!\d\.)(?:"
    rf"(?P<iso>{_YEAR}-\d\d-\d\d)"
    rf"|(?P<ym>{_YEAR}-\d\d)"
    rf"|(?P<day>\d{{1,2}})(?:st|nd|rd|th)?\s+(?P<month>{_M}),?\s+(?P<dayyear>{_YEAR})"
    rf"|(?P<calmonth>{_M})\s+(?P<calday>\d{{1,2}})(?:st|nd|rd|th)?,?\s+(?P<calyear>{_YEAR})"
    rf"|(?P<tag>{_TAG})\s*(?:,\s*|of\s+|in\s+|[-/])?(?P<year>{_YEAR})"
    rf"|(?P<prefix>{_YEAR})\s+(?:(?:ki|ka|की|का|के|के लिए)\s+)?(?P<suffix>{_TAG})"
    rf"|(?P<whole>{_YEAR})(?!\.\d))"
    rf"(?![\w\u0900-\u097f])"
)
_COMPARE = re.compile(
    r"\b(?:compare|comparing|versus|vs|comparison|compared|growth|decline|difference|increase|decrease|changes?|yoy|mom|qoq)\b"
)


_NUMERIC_CUE = re.compile(
    r"(?:[>=<≠≥≤]|\b(?:ge|le|above|below|under|over|more than|less than|fewer than|at least|"
    r"at most|equal to|equals|exactly|exceeds?|higher than|lower than|greater than|top|bottom|"
    r"first|last|best|worst|not above|not below|up to))\s*$"
)


def calendar_mentions(text):
    """Classify occurrences once for both parameter collection and intent checks."""
    for m in _DATES.finditer(text):
        if m["whole"]:
            before, after = text[: m.start()], text[m.end() :]
            dated = re.search(
                r"\b(?:year|in|for|during|since|before|after|from|until|through)\s+$", before
            )
            range_end = re.search(r"\d{4}\s+up to\s+$", before)
            if (
                not dated
                and not range_end
                and (_NUMERIC_CUE.search(before) or re.match(r"\s+(?:ge|le|over|under)\b", after))
            ):
                continue
            if before.endswith("-") and not re.search(r"\d-$", before):
                continue
        yield m


def calendar_numbers(text):
    return {
        n.span()
        for m in calendar_mentions(text)
        for n in re.compile(r"\d+").finditer(text, m.start(), m.end())
    }


def window(match):
    if literal := match["iso"]:
        start = date.fromisoformat(literal)
        return start, start + timedelta(days=1)
    if match["day"] or match["calday"]:
        month = _MONTHS[(match["month"] or match["calmonth"]).rstrip(".")]
        start = date(
            int(match["dayyear"] or match["calyear"]), month, int(match["day"] or match["calday"])
        )
        return start, start + timedelta(days=1)
    if literal := match["ym"]:
        start = date.fromisoformat(literal + "-01")
        return start, calendar_shift(start, 1)
    if literal := match["whole"]:
        return date(int(literal), 1, 1), date(int(literal) + 1, 1, 1)
    year = int(match["year"] or match["prefix"])
    tag = (match["tag"] or match["suffix"]).rstrip(".")
    if tag in _MONTHS:
        start = date(year, _MONTHS[tag], 1)
        return start, calendar_shift(start, 1)
    quarter = int(tag[-1]) if tag[-1].isdigit() else _ORDINALS[tag.split()[0]]
    start = date(year, 3 * quarter - 2, 1)
    return start, calendar_shift(start, 3)


def exact(p, start, end):
    check((p.start, p.end_exclusive) == (start.isoformat(), end.isoformat()), "date")


# An offset moves the accepted interval. Clock-relative expressions such as
# "last month" and explicit calendar ranges have different anchors.
_LATER = frozenset(
    ("forward", "forwards", "later", "ahead", "advance", "after", "aage", "baad", "आगे", "बाद")
)
_EARLIER = frozenset(
    ("backward", "backwards", "earlier", "back", "before", "pehle", "pichhe", "peeche", "पहले", "पीछे")
)
_SHIFT = re.compile(
    r"(?<![\w\u0900-\u097f])(?:" + "|".join(sorted(_LATER | _EARLIER)) + r")(?![\w\u0900-\u097f])"
)
_DURATION = re.compile(
    r"(?<![\w.\-+\u0900-\u097f])(\d{1,4}|a|an|"
    + "|".join(COUNT_WORDS)
    + r")\s+(year|quarter|month|week|day)s?\b"
)


def period_offset(text):
    """Recognize a single directed amount, without choosing any dates for the planner."""
    directions = list(_SHIFT.finditer(text))
    units = list(_DURATION.finditer(text))
    if not directions and not re.search(r"\b(?:move|shift|slide|roll|advance|push|ago)\b", text):
        return None
    pairs = []
    for marker in directions:
        for amount in units:
            if marker.end() <= amount.start():
                gap = text[marker.end() : amount.start()]
            elif amount.end() <= marker.start():
                gap = text[amount.end() : marker.start()]
            else:
                continue
            if re.fullmatch(r"\s+(?:by\s+)?", gap):
                pairs.append((marker, amount))
    if not pairs:
        check(
            not re.search(r"\b(?:years?|quarters?|weeks?|months?|days?|window|period)\b", text)
            or not (
                units
                or re.search(
                    r"\b(?:forward|forwards|backward|backwards|earlier|later|ahead|ago)\b", text
                )
            ),
            "date",
        )
        return None
    check(len(pairs) == len(units) == len(directions) == 1, "date")
    check(
        not re.search(r"\b(?:from now|current|nowadays|ago|last|next|today|yesterday|tomorrow)\b", text),
        "date",
    )
    marker, amount = pairs[0]
    word, unit = amount.groups()
    number = int(word) if word.isdecimal() else COUNT_WORDS.get(word, 1)
    check(1 <= number <= 366, "date")
    sign = 1 if marker[0] in _LATER else -1
    return min(marker.start(), amount.start()), max(marker.end(), amount.end()), sign * number, unit


def verify_offset(p, previous, shift):
    check(previous and previous.start and p.source == previous.source, "date")
    # An offset-only edit has no mandate to replace a measure, cohort or dimension.
    for key in (
        "date",
        "measures",
        "dimensions",
        "filters",
        "grain",
        "calculation",
        "comparison",
        "rank",
        "limit",
        "order",
        "links",
    ):
        check(getattr(previous, key) == getattr(p, key), "date")
    _, _, count, unit = shift
    months = count * {"year": 12, "quarter": 3, "month": 1}.get(unit, 0)
    result = []
    for value in (previous.start, previous.end_exclusive):
        anchor = date.fromisoformat(value)
        if months:
            target = calendar_shift(anchor, months)
            # A clipped end of month can change the intended reporting window.
            check(calendar_shift(target, -months) == anchor, "date")
        else:
            ordinal = anchor.toordinal() + count * (7 if unit == "week" else 1)
            check(1 <= ordinal <= date.max.toordinal(), "date")
            target = date.fromordinal(ordinal)
        result.append(target)
    exact(p, *result)


def explicit_dates(p, text, today):
    """Preserve explicit inclusivity, order and comparison identity across languages."""
    check(not re.search(r"\b(?:fiscal|financial year|fy(?=\s*\d))", text), "date")
    matches = list(calendar_mentions(text))
    check(not re.search(r"\b(?:q|quarter\s*)\s*(?:[05-9]\d*|[1-4]\d)\b", text), "date")
    # Do not silently accept the whole year for a malformed or ambiguous date.
    check(not re.search(r"(?<!\d)\d{1,4}/\d{1,2}/\d{1,4}(?!\d)", text), "date")
    if not matches:
        # Bare quarter or reporting month has no unambiguous year.
        check(not re.search(r"(?<!\w)" + _Q + r"\b", text), "date")
        check(
            not re.search(
                r"\b(?:in|for|during|since|from|of|change to|switch to)\s+" + _M + r"(?!\w)", text
            ),
            "date",
        )
        relative_day = set(re.findall(r"\b(today|yesterday|tomorrow)\b", text))
        if relative_day:
            check(len(relative_day) == 1, "date")
            day = today + timedelta(
                days={"today": 0, "yesterday": -1, "tomorrow": 1}[relative_day.pop()]
            )
            exact(p, day, day + timedelta(days=1))
        matched_day = bool(re.search(r"\b(today|yesterday|tomorrow)\b", text))
        for code, months in (
            ("ytd|year to date", 12),
            ("mtd|month to date", 1),
            ("qtd|quarter to date", 3),
        ):
            if re.search(r"\b(?:" + code + r")\b", text):
                matched_day = True
                exact(
                    p,
                    today.replace(month=(today.month - 1) // months * months + 1, day=1),
                    today + timedelta(days=1),
                )
        return matched_day
    check(p.start and 1 <= len(matches) <= 2, "date")
    check(
        not re.search(
            r"\b(?:today|tomorrow|yesterday|ytd|mtd|qtd|(?:year|month|quarter) to date)\b", text
        ),
        "date",
    )
    try:
        spans = [window(m) for m in matches]
    except (ValueError, OverflowError):
        check(False, "date")
    if len(spans) == 1:
        start, end = spans[0]
        match = matches[0]
        prior = text[: match.start()]
        suffix = text[match.end() :]
        if match["whole"]:
            check(
                not re.search(r"\b(?:half|q[1-4]|quarter\s*[1-4]|[1-4](?:st|nd|rd|th) quarter)\b", text),
                "date",
            )
            check(not re.match(r"[-/]\d", suffix) and not re.search(r"\d[-/]$", prior), "date")
            # Do not silently expand a natural-language day, multiple months
            # or an unsupported period to the entire year.
            non_modal = re.sub(r"^may\s+(?:i|we|you)\b", "", text)
            check(
                not re.search(r"(?<![\w\u0900-\u097f])" + _TAG + r"(?![\w\u0900-\u097f])", non_modal),
                "date",
            )
        if match["tag"] or match["suffix"]:
            check(not re.search(r"\d{1,2}(?:st|nd|rd|th)?\s*$", prior), "date")
            check(not re.search(r"(?<!\w)" + _TAG + r"(?!\w)", prior + suffix), "date")
        check(not re.search(r"\b(?:before|after|until|since|starting|through|up to)\s+$", prior), "date")
        check(
            not re.match(r"\s+(?:and earlier|and later|onward|onwards|or later|or earlier)\b", suffix),
            "date",
        )
        check(not re.match(r"\s+(?:to|until|through|up to|and before|and after)\s+\d", suffix), "date")
        exact(p, start, end)
        return True
    left, right = matches
    connector = text[left.end() : right.start()].strip()
    (a, _), (c, d) = spans
    check(not re.search(r"\b(?:after|before|since|excluding)\s+$", text[: left.start()]), "date")
    check(
        not re.match(r"\s+(?:exclusive|not inclusive|excluded|onwards)\b", text[right.end() :]), "date"
    )
    if _COMPARE.search(text) and (
        connector not in {"to", "through", "–", "-", "—"} or p.comparison != "none"
    ):
        check(p.comparison != "none" and a != c, "date")
        earlier, later = sorted(spans)
        exact(p, *later)
        check(periods(*later, p.comparison)[:2] == earlier, "date")
        return True
    check(p.comparison == "none" and a <= c, "date")
    if connector == "and":
        check(re.search(r"\bbetween\s*$", text[: left.start()]), "date")
    else:
        check(
            connector
            in {
                "to",
                "through",
                "up to",
                "before",
                "to before",
                "to but not including",
                "se",
                "से",
                "–",
                "—",
                "-",
            },
            "date",
        )
    check(not (left["whole"] or right["whole"]) or bool(left["whole"] and right["whole"]), "date")
    exact(p, a, c if connector in {"before", "to before", "to but not including"} else d)
    return True
