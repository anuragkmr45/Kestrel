"""Only a request to inspect an existing result can reuse its rows unchanged."""

import re

from apps.interactive.language import folded
from apps.interactive.query import check

# Closed vocabulary for *presentation only*. Any additional subject, condition,
# number or comparison requires the analytical path with all its normal checks.
_FRAME = frozenset(
    [
        "please",
        "can",
        "could",
        "would",
        "you",
        "me",
        "i",
        "want",
        "to",
        "see",
        "show",
        "display",
        "give",
        "use",
        "put",
        "make",
        "turn",
        "change",
        "switch",
        "this",
        "that",
        "it",
        "these",
        "those",
        "my",
        "our",
        "the",
        "a",
        "an",
        "as",
        "in",
        "into",
        "of",
        "for",
        "on",
        "from",
        "current",
        "prior",
        "previous",
        "last",
        "same",
        "result",
        "results",
        "answer",
        "analysis",
        "view",
        "data",
        "output",
        "original",
        "format",
        "now",
        "yeh",
        "ye",
        "is",
        "inka",
        "inki",
        "unka",
        "unki",
        "ke",
        "इन",
        "उन",
        "इनको",
        "उनको",
        "इन्हें",
        "उन्हें",
        "inhe",
        "unhe",
        "inko",
        "unko",
        "इनका",
        "इनकी",
        "उनका",
        "उनकी",
        "के",
        "नतीजे",
        "नतीजों",
        "परिणाम",
        "उत्तर",
        "जवाब",
        "विश्लेषण",
        "iska",
        "iski",
        "ise",
        "isko",
        "uska",
        "uski",
        "usse",
        "iss",
        "pichla",
        "pichle",
        "ka",
        "ki",
        "ko",
        "mein",
        "me",
        "mujhe",
        "dikhao",
        "dikhaiye",
        "karo",
        "kar",
        "do",
        "kripya",
        "यह",
        "ये",
        "इसे",
        "इसका",
        "इसकी",
        "इस",
        "उस",
        "उसका",
        "उसकी",
        "पिछला",
        "पिछले",
        "का",
        "की",
        "को",
        "में",
        "मुझे",
        "दिखाओ",
        "दिखाइए",
        "करो",
        "कर",
        "दो",
        "कृपया",
    ]
)
_PLOT = frozenset(
    [
        "visualize",
        "visualise",
        "visualization",
        "visualisation",
        "plot",
        "replot",
        "graph",
        "chart",
        "charts",
        "graphical",
        "बनाओ",
        "चार्ट",
        "ग्राफ",
        "banao",
    ]
)
_TYPES = {
    "bar": "bar bars बार",
    "line": "line लाइन",
    "table": "table tabular तालिका टेबल",
    "stacked": "stacked स्टैक्ड",
    "kpi": "kpi",
    "histogram": "histogram",
}
_VIEW = {word: kind for kind, words in _TYPES.items() for word in words.split()}
_ACTION = {
    "visualize": _PLOT | _VIEW.keys(),
    "dashboard": {"dashboard", "डैशबोर्ड"},
    "sql": {"sql", "एसक्यूएल"},
    "explain": {
        "explain",
        "describe",
        "explanation",
        "calculated",
        "computed",
        "calculation",
        "samjhao",
        "समझाओ",
        "समझाइए",
    },
}
_EXTRA = {
    "dashboard": {"save", "pin", "add", "private", "सेव", "पर", "par"} | _PLOT | _VIEW.keys(),
    "sql": {"query", "generated", "used", "parameterized", "statement", "code", "क्वेरी"},
    "explain": {
        "how",
        "did",
        "was",
        "is",
        "what",
        "does",
        "mean",
        "calculation",
        "method",
        "hai",
        "kaise",
        "कैसे",
        "है",
    },
}


_SAVED = re.compile(
    r"(?:(?:this|these|that|those|it)|(?:the|my|our) (?:results?|answer|analysis|view|output)|"
    r"(?:(?:the|my|our) )?(?:current|last|previous|original|same|prior) "
    r"(?:results?|answer|analysis|view|output|data))(?= |$)"
)
_DISPLAY = re.compile(
    r"(?:(?:a|an|the|my|our) )?(?:private )?"
    r"(?:bar|line|stacked|chart|graph|table|dashboard|histogram|kpi)(?= |$)"
)


def verify_subjects(request, text):
    """A presentation word alone can also denote a member, even outside the projection."""
    labels = {folded(v.label) for v in request.values if v.label.strip()}
    # Postpositions bind to their left. A bare modifier can be an unprojected
    # member, even if it also appears in the display vocabulary.
    for suffix in re.finditer(r"(?<!\S)(?:का|की|के|ka|ki|ke)(?= |$)", text):
        left = text[: suffix.start()].strip()
        check(not any(left == name or left.endswith(" " + name) for name in labels), "ambiguous")
        check(
            re.search(
                r"(?:^| )(?:इस|उस|इन|उन|ये|यह|is|us|it|this|that|results?|answer|analysis|output|view|"
                r"नतीजे|नतीजों|परिणाम|उत्तर|जवाब|विश्लेषण)$",
                left,
            ),
            "ambiguous",
        )
    for name in labels & {
        "इन",
        "उन",
        "इनका",
        "उनका",
        "इनकी",
        "उनकी",
        "इन्हें",
        "उन्हें",
        "inka",
        "unka",
        "inki",
        "unki",
    }:
        check(name not in text.split(), "ambiguous")
    for match in re.finditer(r"(?<!\S)(for|from|of|in|on)(?: |$)", text):
        tail = text[match.end() :]
        candidates = {tail, re.sub(r"^(?:the|my|our|a|an) ", "", tail, count=1)}
        check(
            not any(
                value == name or value.startswith(name + " ") for name in labels for value in candidates
            ),
            "ambiguous",
        )
        check(_SAVED.match(tail) or match[1] in {"in", "on"} and _DISPLAY.match(tail), "ambiguous")


def verify_inspection(request, proposal):
    text = folded(request.question).strip(" .?!।॥")
    check(re.fullmatch(r"[\w\u0900-\u097f ]+", text), "ambiguous")
    verify_subjects(request, text)
    words = set(text.split())
    action = _ACTION[proposal.intent]
    check(
        words & action and not words - action - _FRAME - _EXTRA.get(proposal.intent, set()), "ambiguous"
    )
    views = {_VIEW[w] for w in words if w in _VIEW}
    if "stacked" in views:
        views.discard("bar")
    check(not views or views == {proposal.chart}, "grouping")
    check(not proposal.source or proposal.source == request.state.source, "scope")
