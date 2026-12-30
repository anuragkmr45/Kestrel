"""Resolve grounded Gregorian windows using the supplied reference date. No host clock."""
from calendar import monthrange
from datetime import date, timedelta
import re

from .plan_labels import (INTERVAL, LIST, RANK_SIZE, after, before, comparison, folded,
                          has, mentions, phrase, quantity)

LAST = r"(?:last|previous|prior) (?:calendar )?year|pichh?le saal|पिछले (?:साल|वर्ष)|गत वर्ष"
THIS = r"(?:this|current) (?:calendar )?year|is saal|इस (?:साल|वर्ष)"
COMPARE = r"compar(?:e|ed|ing|ison)|versus|vs|तुलना|tulna|mukabla"


def time_signal(scope, text):
    """Default untimed totals only when neither a period nor a date field is referenced."""
    if re.search(r"\d{4}", text) or has(COMPARE, text):
        return True
    # A named duration is a measure, even if its label contains a time unit.
    # Hide only confirmed, non-temporal aggregate fields from this cue scan.
    for start, end, ids in reversed(list(mentions(text, scope.columns))):
        if all(scope.columns[k]["aggregates"] and k not in scope.role("date") for k in ids):
            text = text[:start] + " " * (end-start) + text[end:]
    temporal = (r"dates?|times?|trends?|periods?|range|since|until|before|after|between|recent|latest|"
                r"prior|previous|current|last|this (?:morning|afternoon)|ago|today|yesterday|tomorrow|"
                r"financial|fiscal|fy\d*|ytd|qtd|mtd|yoy|mom|q[1-4]|year(?:s|ly)?|quarter(?:s|ly)?|"
                r"month(?:s|ly)?|week(?:s|ly)?|day(?:s|wise)?|daily|hour(?:s|ly)?|annual(?:ly)?|"
                r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|"
                r"sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|running|growth|decline|change|"
                r"वर्ष|साल|तिमाही|महीन[ाेों]+|माह|दिन|सप्ताह|हफ्त[ेा]|तारीख|आज|कल|पिछल[ाीे]|अवधि|"
                r"saal|varsh|din|mahina|mahine|hafta|hafte|tarikh|kal|aaj|pichh?l[aei]")
    return has(temporal, text) or any(
        key in scope.role("date") for _, _, ids in mentions(text, scope.columns) for key in ids)


YEARS = phrase(r"[1-9][0-9]{3}") + r"(?!\.[0-9])"
MONTH = (r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
         r"aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?")
RELATIVE = r"(last|previous|prior|this|current|next) (?:calendar )?(month|quarter|year)"
PERCENT = (r"percent(?:age)? (?:change|difference|increase|decrease|growth|decline|drop)|"
           r"प्रतिशत (?:बदलाव|परिवर्तन|वृद्धि|गिरावट)")
PERIOD = r"(?:previous|prior|preceding|last) period"
GRAINS = {
    "month": r"monthly|मासिक|हर महीने|har mahine",
    "year": r"yearly|annually|वार्षिक|हर साल|har saal",
    "quarter": r"quarterly|तिमाही वार|हर तिमाही",
    "week": r"weekly|साप्ताहिक|हर सप्ताह",
    "day": r"daily|प्रतिदिन|दैनिक",
}


# Only Gregorian periods fully specified in a grounded request can narrow
# decoding. A loose year must never consume a date suffix or a value operand.
CAL_MONTHS = ("january february march april may june july august september october november december",
              "जनवरी फरवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर",
              "janvari farvari march april mai june july agast sitambar aktubar navambar disambar")
MONTHS = {word: i for names in CAL_MONTHS for i, word in enumerate(names.split(), 1)}
MONTHS.update({word[:3]: i for i, word in enumerate(CAL_MONTHS[0].split(), 1)})
MONTHS.update({"sept": 9, "फ़रवरी": 2, "सितम्बर": 9, "नवम्बर": 11, "दिसम्बर": 12})
QUARTERS = {label: i for labels in ("first second third fourth", "1st 2nd 3rd 4th")
            for i, label in enumerate(labels.split(), 1)}
ORDINAL_TAG = r"(?:" + "|".join(QUARTERS) + r") quarter"
TAG = r"(?:q(?:uarter)?\s*[1-4]|" + ORDINAL_TAG + "|" + "|".join(map(re.escape, MONTHS)) + r")"
Y = r"[1-9][0-9]{3}"
POINT = re.compile(phrase(
    rf"(?P<iso>{Y}-[0-9]{{2}}(?:-[0-9]{{2}})?)"
    rf"|(?P<tag>{TAG})\.? (?:of |in )?(?P<year>{Y})"
    rf"|(?P<prefix>{Y}) (?:की |के |का |in )?(?P<suffix>{TAG})"))


def months_from_first(first, width):
    year, month = divmod(first.year * 12 + first.month - 1 + width, 12)
    return date(year, month + 1, 1)


def point_window(match):
    if iso := match["iso"]:
        if len(iso) == 10:
            start = date.fromisoformat(iso)
            return start, start + timedelta(days=1)
        start = date.fromisoformat(iso + "-01")
        return start, months_from_first(start, 1)
    year = int(match["year"] or match["prefix"])
    part = match["tag"] or match["suffix"]
    month = MONTHS.get(part)
    quarter = QUARTERS.get(part.split()[0])
    start = date(year, month or 1 + ((quarter or int(part[-1])) - 1) * 3, 1)
    return start, months_from_first(start, 1 if month else 3)


def day_window(text, today):
    day = timedelta(days=1)
    current = re.search(phrase("today|yesterday|tomorrow|आज|aaj"), text)
    if current:
        start = today + {"yesterday": -day, "tomorrow": day}.get(current.group(), timedelta())
        return start, start + day
    rolling = re.search(phrase(r"(last|past|previous|next) ([0-9]+) days?"), text)
    if rolling:
        days = int(rolling.group(2))
        if not 1 <= days <= 366:
            raise ValueError()
        if rolling.group(1) == "next":
            return today + day, today + (days + 1) * day
        return today - (days - 1) * day, today + day
    relative = re.search(phrase(r"(this|current|last|previous|prior|next) day"), text)
    if relative:
        start = today + {"this": 0, "current": 0, "next": 1}.get(relative.group(1), -1) * day
        return start, start + day
    week = re.search(phrase(r"(this|current|last|previous|prior|next) week"), text)
    if week:
        monday = today - day * today.weekday()
        offset = {"this": 0, "current": 0, "next": 1}.get(week.group(1), -1)
        start = monday + offset * 7 * day
        return start, start + 7 * day
    for width, words in ((12, "ytd|year to date"), (3, "qtd|quarter to date"), (1, "mtd|month to date")):
        if has(words, text):
            return today.replace(month=(today.month-1)//width*width + 1, day=1), today + day
    return None


def compound_window(text, years, today, compare, percent):
    """A concrete subperiod or range, distinguishing inclusive and exclusive ends."""
    points = list(POINT.finditer(text))
    clocks = re.findall(phrase(r"(last|prior|previous|this|current|next) (?:calendar )?"
                               r"(year|quarter|month|week|day)"), text)
    if len(clocks) > 1:
        if (not compare or len(clocks) != 2 or points or years
                or has(r"today|yesterday|tomorrow|[ymq]td|to date", text)):
            raise ValueError()
        return adjacent_periods(clocks, today, percent)
    if (clocks and (points or years) and not compare
            or years and not points and clocks and clocks[0][1] != "year"
            or has(r"(?:past|next|last|previous|current|this) [0-9]+ (?:weeks?|months?|quarters?|years?)", text)
            or has(r"(?:this|current) [0-9]+ days?", text)):
        raise ValueError()
    relative = day_window(text, today)
    if relative:
        clocks = re.findall(phrase(r"today|yesterday|tomorrow|आज|aaj|[ymq]td|(?:year|month|quarter) to date|"
                                   r"(?:last|current|past|this|previous|prior|next) (?:\d+ )?(?:days?|week|month|quarter|year)"),
                            text)
        if points or years or compare or len(clocks) != 1:
            raise ValueError()
        return *relative, "none"
    if not points:
        if len(years) != 2 or compare:
            return None
        points = years
        spans = [(date(int(m.group()), 1, 1), date(int(m.group()) + 1, 1, 1)) for m in points]
    else:
        spans = [point_window(m) for m in points]
        rest = POINT.sub(" ", text)
        if (any(not any(m.start() <= y.start() < m.end() for m in points) for y in years)
                or has(TAG, rest) or re.search(r"\d{1,2}(?:st|nd|rd|th)?\s*$", text[:points[0].start()])):
            raise ValueError()
    if len(spans) > 2 or before(r"before|after|since|until|next", text[:points[0].start()]):
        raise ValueError()
    if len(spans) == 1:
        if compare:
            if clocks and clocks[0][0] in ("last", "prior", "previous") and clocks[0][1] in ("quarter", "month"):
                start, end = spans[0]
                width = UNITS[clocks[0][1]]
                if start.day != 1 or (start.month-1) % width or months_from_first(start, width) != end:
                    raise ValueError()
                return start, end, "percent_change" if percent else "prior_period"
            if not has(LAST, text) or percent:
                raise ValueError()
            return *spans[0], "prior_year"
        return *spans[0], "percent_change" if percent else "none"
    if compare or percent:
        (a, b), (c, d) = sorted(spans)
        if a.month == c.month and a.day == c.day == 1 and c.year == a.year + 1 and (
                b.year == d.year - 1 and b.month == d.month and b.day == d.day == 1 and not percent):
            return c, d, "prior_year"
        width = (d.year - c.year) * 12 + d.month - c.month
        begin = (months_from_first(c, -width) if width and c.day == d.day == 1 else c - (d-c))
        if (a, b) != (begin, c):
            raise ValueError()
        return c, d, "percent_change" if percent else "prior_period"
    connector = text[points[0].end():points[1].start()].strip()
    exclusive = {"before", "to before", "to but not including"}
    if connector == "and" and before("between", text[:points[0].start()]):
        connector = "through"
    if connector not in exclusive | {"to", "through", "up to", "se", "से", "-", "–", "—"}:
        raise ValueError()
    left, right = spans
    end = right[0] if connector in exclusive else right[1]
    if left[0] > right[0] or left[0] >= end:
        raise ValueError()
    return left[0], end, "none"


def calendar_years(scope, text):
    """Resolve occurrences, not values. The same digits may also appear in a numeric predicate."""
    years = list(re.finditer(YEARS, text))
    projected = {folded(v["label"]) for v in scope.values.values()}
    operands, candidates = set(), []
    for year in years:
        prefix, tail = text[:year.start()], text[year.end():]
        if prefix.endswith(("-", "/")) or tail.startswith(("-", "/")):
            continue
        if comparison(prefix, tail) in {"ge", "le", "lt", "gt", "ne"} or prefix.rstrip().endswith("="):
            operands.add(year.group())
            continue
        terse = (scope.context["state"] and not tail.strip(" .,!?।") and
                 not re.sub(phrase(r"now|and|again|instead|और|अब|aur|ab"), "", prefix).strip(" .,?!"))
        if (terse or before(r"in|for|to|during|year|from|between|through|वर्ष|साल", prefix)
                or after(r"में|का|की|के|के लिए|ka|ki|ke|mein|me", tail)
                or (len(years) == 2 and has(COMPARE, text))
                or (candidates and re.fullmatch(LIST, text[candidates[-1].end():year.start()]))):
            candidates.append(year)
    return [m for m in candidates if m.group() not in projected or m.group() in operands]


def date_target(scope, text, delta):
    dates = scope.role("date")
    prior = scope.context["state"]
    targets = {c for _, _, ids in mentions(text, scope.columns) for c in ids if c in dates}
    if not targets and prior and delta and prior["date"]:
        targets = {prior["date"]}
    if not targets:
        targets = {scope.metrics[k]["date"] for _, _, ids in mentions(text, scope.metrics)
                   for k in ids if scope.metrics[k]["date"]} or set(dates)
    return next(iter(targets)) if len(targets) == 1 else None


UNITS = {word: size for size, words in (
    (12, "year years saal varsh साल वर्ष"), (3, "quarter quarters timahi तिमाही"),
    (1, "month months mahina mahine महीना महीने माह"),
    (-7, "week weeks hafta hafte हफ्ते सप्ताह"), (-1, "day days din दिन"),
) for word in words.split()}
OFFSET = re.compile(phrase(rf"(?P<count>{RANK_SIZE}|0|a|an) (?P<unit>{'|'.join(UNITS)})"))
FORWARD = r"forward|forwards|ahead|later|advance|aage|आगे"
BACK = r"back|backward|backwards|earlier|pehle|peeche|पीछे|पहले"


def shift_anchor(value, months):
    first = months_from_first(value.replace(day=1), months)
    return first.replace(day=min(value.day, monthrange(first.year, first.month)[1]))


def shifted_period(text, field, state):
    """Apply a single directed offset to both accepted endpoints, never to the wall clock."""
    parts = list(OFFSET.finditer(text))
    if not parts:
        return None
    offsets = []
    for piece in parts:
        prefix, suffix = text[:piece.start()], text[piece.end():]
        advance = after(FORWARD, suffix) or before(rf"(?:{FORWARD})(?: by)?", prefix)
        retreat = after(BACK, suffix) or before(rf"(?:{BACK})(?: by)?", prefix)
        if not advance and not retreat:
            continue
        if advance and retreat:
            raise ValueError()
        count, unit = piece["count"], UNITS[piece["unit"]]
        n = 1 if count in ("a", "an") else quantity(count)
        if not n or n > 9999:
            raise ValueError()
        offsets.append((unit, n if advance else -n))
    if not offsets:
        return None
    if (not state or not field or state["date"] != field or not state["start"] or len(parts) != 1
            or has(r"yesterday|today|tomorrow|last|current|next|instead of|fiscal", text)):
        raise ValueError()
    unit, offset = offsets[0]
    values = [date.fromisoformat(state[k]) for k in ("start", "end_exclusive")]
    if unit > 0:
        start, end = (shift_anchor(d, unit * offset) for d in values)
    else:
        start, end = (d + timedelta(days=-unit * offset) for d in values)
    if start >= end:
        raise ValueError()
    return start.isoformat(), end.isoformat()


# Convert complete relative phrases only. Never translate model text,
# identifiers, filter labels, the reference clock or occurrence offsets.
RELATIVE_WORDS = re.compile(phrase(
    rf"(?P<when>पिछल[ेीा]|pichh?l[aei]|वर्तमान|चालू|इस|iss|vartaman) "
    rf"(?:(?P<n>[0-9]+) )?(?P<unit>{'|'.join(UNITS)})"))


def normalize_period(match):
    direction = "previous" if match["when"].startswith(("पिछल", "pich")) else "current"
    unit = {12: "year", 3: "quarter", 1: "month", -7: "week", -1: "day"}[UNITS[match["unit"]]]
    if match["n"]:
        return f"{direction} {match['n']} {unit}s"
    return f"{direction} {unit}"


def adjacent_periods(clocks, today, percent):
    """Two comparison operands must be adjacent intervals of the same width."""
    directions = {"this": 0, "current": 0, "next": 1, "previous": -1, "last": -1, "prior": -1}
    widths = {UNITS[unit] for _, unit in clocks}
    offsets = {directions[mark] for mark, _ in clocks}
    if len(widths) != 1 or offsets not in ({-1, 0}, {0, 1}):
        raise ValueError()
    width = widths.pop()
    step = max(offsets)
    if width > 0:
        anchor = today.replace(month=(today.month - 1) // width * width + 1, day=1)
        start = months_from_first(anchor, step * width)
        end = months_from_first(start, width)
    else:
        anchor = today - timedelta(days=today.weekday() if width == -7 else 0)
        start = anchor + timedelta(days=step * -width)
        end = start + timedelta(days=-width)
    return start, end, "percent_change" if percent else "prior_year" if width == 12 else "prior_period"


def calendar_window(scope, text, years, *, delta, grounded):
    """Return an exact half-open interval, grain and any provably unsupported request."""
    grains = [unit for unit, words in GRAINS.items()
              if has(rf"(?:by|per|every|each|across) {unit}s?|{words}", text)]
    if len(grains) > 1:
        return None, None, True
    grain = grains[0] if grains else None
    field = date_target(scope, text, delta)
    state = scope.context["state"]
    normalized = RELATIVE_WORDS.sub(normalize_period, text)
    if normalized != text:
        text = normalized
        years = calendar_years(scope, text)
    percent = has(PERCENT, text) or bool(re.search(r"%\s*change\b", text))
    compare = has(COMPARE, text)
    last, current = has(LAST, text), has(THIS, text)
    if (has(r"fiscal|financial (?:years?|quarters?|periods?)|fy[0-9]*|वित्तीय (?:वर्ष|साल)", text)
            or re.search(r"\d{1,4}/\d{1,2}/\d{1,4}", text)
            or (has(r"कल|kal", text) and not any(folded(v["label"]) in ("कल", "kal")
                                               for v in scope.values.values()))):
        return None, grain, True
    try:
        shift = shifted_period(text, field, state)
    except (ValueError, OverflowError):
        return None, grain, True
    if shift:
        if not delta or compare or percent or grain or years or POINT.search(text):
            return None, grain, True
        return (field, *shift, "none"), None, False
    if grounded:
        if not field and (years or grain or POINT.search(text) or last or current or has(RELATIVE, text)):
            return None, grain, True
        try:
            span = compound_window(text, years, date.fromisoformat(scope.context["today"]), compare, percent)
            if span:
                if not field:
                    return None, grain, True
                start, end, rule = span
                return (field, start.isoformat(), end.isoformat(), rule), grain, False
        except (ValueError, OverflowError):
            return None, grain, True
    if (POINT.search(text) or has(r"q\s*[0-9]+|quarter [0-9]+|first half|last half|"
                                   r"(?:first|second|third|fourth|fifth|[0-9]+(?:st|nd|rd|th)) quarter|last day", text)
            or (years and has(MONTH, re.sub(r"^may (?:i|we|you) ", "", text)))):
        return None, grain, grounded
    if has(r"since|until|through|between|before|after|से पहले|के बाद", INTERVAL.sub(" ", text)):
        return None, grain, False
    if delta and compare and not years and has(r"(?:last|previous|prior) (?:month|quarter)", text):
        if not state["start"] or not state["date"] or field != state["date"]:
            return None, grain, True
        start = date.fromisoformat(state["start"])
        width = 3 if has(r"(?:last|previous|prior) quarter", text) else 1
        if (start.day != 1 or start.year == 1 or (start.month-1) % width
                or months_from_first(start, width).isoformat() != state["end_exclusive"]):
            return None, grain, True
        relation = "percent_change" if percent else "prior_period"
        return (field, state["start"], state["end_exclusive"], relation), grain, False
    if not years and delta and (percent or (compare and (last or has(PERIOD, text)))) and not current:
        if not state["date"] or not state["start"] or field != state["date"]:
            return None, grain, True
        if percent and last and (not state["start"].endswith("-01-01") or
                not state["end_exclusive"].endswith("-01-01") or
                int(state["end_exclusive"][:4]) != int(state["start"][:4]) + 1):
            # A percent comparison in v3 shifts one period, which may differ from a year.
            return None, grain, True
        relation = "percent_change" if percent else "prior_year" if last else "prior_period"
        return (field, state["start"], state["end_exclusive"], relation), grain, False
    if not field:
        return None, grain, False
    relation = "none"
    if len(years) == 2 and compare:
        current_year, previous_year = sorted((int(m.group()) for m in years), reverse=True)
        if current_year != previous_year + 1:
            return None, grain, True
        year, month, width = current_year, 1, 12
        relation = "prior_year"
    elif len(years) == 1:
        if current or (last and not compare):
            return None, grain, False
        if compare:
            if not last:
                return None, grain, False
            relation = "prior_year"
        year, month, width = int(years[0].group()), 1, 12
    elif not years:
        match = re.search(phrase(RELATIVE), text)
        if (not match and not (last or current)) or (compare and not (last and current)):
            return None, grain, False
        if len(re.findall(phrase(RELATIVE), text)) > 1 and not (compare and last and current):
            return None, grain, False
        if last and current and not compare:
            return None, grain, False
        when = "year" if last or current else match.group(2)
        offset = -int(last and not current) if last or current else {
            "this": 0, "current": 0, "next": 1}.get(match.group(1), -1)
        if compare:
            relation = "prior_year"
        today = scope.context["today"]
        year, month = int(today[:4]), int(today[5:7])
        width = {"year": 12, "quarter": 3, "month": 1}[when]
        month = ((month - 1) // width + offset) * width + 1
    else:
        return None, grain, False
    if percent:
        relation = "percent_change"
    begin_year, begin_month = divmod(year * 12 + month - 1, 12)
    end_year, end_month = divmod(year * 12 + month - 1 + width, 12)
    if not 1 <= begin_year <= end_year <= 9999 or (begin_year == 1 and relation != "none"):
        return None, grain, True
    begin, end = f"{begin_year:04}-{begin_month+1:02}-01", f"{end_year:04}-{end_month+1:02}-01"
    return (field, begin, end, relation), grain, False
