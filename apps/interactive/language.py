"""Cues for independent validation only. User text and approved names stay unchanged."""

import re
from unicodedata import normalize


# Do not stem a name into a different identifier. Normalize separators for matching only.
def folded(value):
    return " ".join(normalize("NFKC", value).casefold().replace("_", " ").split()).translate(
        str.maketrans("०१२३४५६७८९", "0123456789")
    )


def noun_forms(label):
    """Only validated catalogue labels can bind. Never inflect actual parameter values."""
    name = folded(label)
    yield name
    prefix, _, tail = name.rpartition(" ")
    if not re.fullmatch(r"[a-z]{2,60}", tail):
        return
    head = prefix + " " if prefix else ""
    if tail.endswith("ies") and len(tail) > 3:
        yield head + tail[:-3] + "y"
    elif re.search(r"[^aeiou]y$", tail):
        yield head + tail[:-1] + "ies"
    elif tail.endswith(("ss", "x", "sh", "ch", "us")):
        yield name + "es"
    elif tail.endswith(("sses", "xes", "shes", "ches", "uses")):
        yield name[:-2]
        yield name[:-1]
    elif tail.endswith("sis"):
        yield name[:-2] + "es"
    elif tail.endswith("s"):
        if len(tail) > 3 and not tail.endswith("is"):
            yield name[:-1]
    else:
        yield name + "s"


# Python's \w omits Devanagari combining marks. Keep them with the
# consonant, but leave punctuation such as danda outside the identifier.
WORD_CHAR = r"[\w\u0900-\u0903\u093a-\u094f\u0951-\u0957\u0962\u0963]"


def word_tokens(text):
    return re.findall(WORD_CHAR + "+", text)


def literal(value):
    return rf"(?<!{WORD_CHAR})" + re.escape(folded(value)) + rf"(?!{WORD_CHAR})"


COUNT_WORDS = {}
for terms in (
    "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty",
    "एक दो तीन चार पांच छह सात आठ नौ दस",
    "ek do teen chaar paanch chhe saat aath nau das",
):
    COUNT_WORDS.update({word: i for i, word in enumerate(terms.split(), 1)})
COUNT_WORDS.update({"पाँच": 5, "छः": 6, "panch": 5, "char": 4, "chhah": 6})

EMPTY_TRANSLATIONS = ("खाली", "khali")
EMPTY_WORDS = ("empty", "blank", *EMPTY_TRANSLATIONS)
_WORDS = {
    "count": ("गिनती", "गिनें", "कितने", "कितनी", "kitni", "kitne", "gino", "ginti", "sankhya", "संख्या"),
    "distinct": ("अलग-अलग", "भिन्न", "alag alag", "alag-alag"),
    "sum": ("योग", "जोड़", "कुल", "kul", "jod"),
    "avg": ("औसत", "ausat"),
    "min": ("न्यूनतम", "सबसे कम", "nyuntam", "sabse kam"),
    "max": ("अधिकतम", "सबसे ज्यादा", "सबसे अधिक", "adhiktam", "sabse zyada"),
    "top": ("शीर्ष", "सबसे ऊपर", "sheersh"),
    "bottom": ("निचले", "सबसे नीचे", "neeche ke"),
    "year": ("वर्ष", "साल", "saal"),
    "quarter": ("तिमाही", "timahi"),
    "month": ("महीने", "महीना", "माह", "mahina", "mahine"),
    "week": ("सप्ताह", "हफ्ते", "hafte"),
    "day": ("दिन", "din"),
    "previous": (
        "पिछले",
        "पिछली",
        "पिछला",
        "pichhla",
        "pichhle",
        "pichhli",
        "pichle",
        "pichli",
        "pichla",
    ),
    "current": ("इस", "चालू", "वर्तमान", "iss", "vartaman"),
    "missing": ("गायब", "अनुपलब्ध", "दर्ज नहीं", "लापता", "gayab", "darj nahi"),
    "empty": EMPTY_TRANSLATIONS,
    "present": ("दर्ज हैं", "उपलब्ध", "मौजूद", "maujood"),
    "not": ("नहीं", "नही", "nahi", "nahin"),
    "without": ("बिना", "bina"),
    "except": (
        "छोड़कर",
        "छोड़ के",
        "हटाकर",
        "chhodkar",
        "chhod kar",
        "chhod ke",
        "chod kar",
        "hata kar",
    ),
    "over": ("से अधिक", "से ज्यादा", "se adhik", "se zyada", "se jyada"),
    "under": ("से कम", "se kam"),
    "ge": ("कम से कम", "kam se kam", "से कम नहीं", "से कम नही", "se kam nahi", "se kam nahin"),
    "le": (
        "ज्यादा से ज्यादा",
        "zyada se zyada",
        "से अधिक नहीं",
        "से ज्यादा नहीं",
        "से अधिक नही",
        "से ज्यादा नही",
        "se adhik nahi",
        "se adhik nahin",
        "se zyada nahi",
        "se zyada nahin",
        "se jyada nahi",
        "se jyada nahin",
    ),
    "each": ("हर", "प्रत्येक", "har", "pratyek"),
    "wise": ("के हिसाब से", "के अनुसार", "के आधार पर", "वार", "ke hisab se", "ke hisaab se", "ke anusar"),
    "in": ("में", "में ही", "mein"),
    "and": ("और", "तथा", "aur"),
    "or": ("या", "अथवा", "ya"),
    "only": ("सिर्फ", "केवल", "sirf", "keval"),
    "same": ("उसी", "वही", "वहीं", "wahi", "usi"),
    "remaining": ("बाकी", "शेष", "baaki", "baki"),
    "instead": ("की जगह", "के बजाय", "ki jagah", "ke bajay"),
    "compare": ("तुलना", "tulna"),
    "percent": ("प्रतिशत", "फ़ीसदी", "फीसदी", "pratishat", "feesadi"),
    "change": ("बदलाव", "बदलो", "badlo", "badlav"),
    "remove": ("हटाएं", "हटाओ", "हटाएँ", "hatao"),
    "add": ("जोड़ो", "jodo"),
    "undo": ("पूर्ववत", "वापस", "wapas"),
}
_MAPPING = {folded(token): name for name, tokens in _WORDS.items() for token in tokens}
_PATTERN = re.compile("|".join(literal(k) for k in sorted(_MAPPING, key=len, reverse=True)))


# Normalize postposed commands separately from leading exclusions. Keeping a
# case marker lets the verifier check the direction and extent of a value list.
_INCLUDE = r"(?:include|shaa?mil|शामिल|gin|गिन|count)"
_NEGATE = r"(?:mat|मत|not|na|न)"
_COMMAND_END = r"(?:karo|karna|kar(?:en|ein)|करो|करना|करें)"
_EXCLUDE_AFTER = re.compile(
    rf"(?<!{WORD_CHAR})(?:"
    r"(?:के|ke) (?:without|अलावा|alawa|alava)|"
    r"(?:ko|को)(?: (?:bhi|भी))? (?:"
    rf"{_NEGATE} (?:{_INCLUDE}(?: {_COMMAND_END})?|lena|लेना|lo|लो|गिनो|ginna|गिनना|rakho|rakhna|रखो|रखना)|"
    rf"{_INCLUDE} {_NEGATE} {_COMMAND_END}|"
    rf"exclude {_COMMAND_END}|(?:bahar|बाहर) (?:rakho|रखो)|"
    r"(?:हटा|hata|छोड़|chhod) (?:दें|दो|do|den)|"
    r"(?:rakho|रखो|rakhna|रखना) not|except|remove)|"
    r"(?:bhi|भी) not(?: (?:hai|hain|है|हैं))?|"
    rf"not (?:chahiye|चाहिए|lena|लेना|rakhna|रखना))(?!{WORD_CHAR})"
)


def cues(text):
    normalized = _PATTERN.sub(lambda m: _MAPPING[m.group()], folded(text))
    return _EXCLUDE_AFTER.sub("ko except", normalized)


# A syntactic token alone cannot act as a dimension value (including from memory).
# Classify normalized words, leaving approved labels and parameter values intact.
_OPERATOR_WORDS = (
    "in on and or plus as by per from of to at for with where is not only if except "
    "sum total totals count counts number mean average avg maximum max minimum min "
    "distinct different unique median first last next previous current top bottom "
    "group grouped over under year quarter month day week each every across "
    "show please the all without include exclude compare repeat a any now it me filter rank "
    "change remove reset undo instead an either unless nor between then same remaining"
)
_OPERATORS = frozenset(_OPERATOR_WORDS.split())


def operator_term(word):
    key = folded(word)
    return _MAPPING.get(key, key) in _OPERATORS


_QUOTED = re.compile(r"""(?<!\w)(?:"([^"]{1,80})"|“([^”]{1,80})”|‘([^’]{1,80})’|'([^']{1,80})')(?!\w)""")


def quoted_strings(text):
    return [next(part for part in m.groups() if part) for m in _QUOTED.finditer(text)]
