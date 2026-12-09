"""Text and pattern features (Member 2, Role 3). Stage 4 in the course pack's text step.

* parse_series_name()  M2-03  "Egypt, National Average, Wheat (flour), Retail (EGP/Kg)" -> parts   (Defense Q2)
* normalize_place()    M2-04  lowercase, drop Al-/El-, drop "Governorate", unify spellings, Arabic
* fuzzy_match()        M2-06  closest governorate for a market name, with a "review" band
Only the standard library is used (difflib), so no extra package is needed.
"""
import math
import re
import unicodedata
from difflib import SequenceMatcher

# --------------------------------------------------------------------------- series names
# "<country>, <market>, <commodity>, <Retail|Wholesale> (<CUR>/<unit>)"
# The commodity is matched lazily up to ", Retail (" so it may contain parentheses ("Wheat (flour)")
# and even commas. The market is the 2nd comma-separated token, so a market containing a comma is
# NOT supported (none exists in the Egypt data; parse_series_name raises, nothing is guessed).
SERIES_RE = re.compile(
    r"^\s*(?P<country>[^,]+?)\s*,\s*(?P<market>[^,]+?)\s*,\s*(?P<commodity>.+?)\s*,\s*"
    r"(?P<price_type>retail|wholesale)\s*\(\s*(?P<currency>[A-Za-z]{3})\s*/\s*(?P<unit>[^)]+?)\s*\)\s*$",
    re.IGNORECASE,
)


def parse_series_name(name):
    """Split a series name into its parts. Raises ValueError when the pattern does not fit,
    so the caller can reject the row with a reason instead of guessing."""
    m = SERIES_RE.match(str(name))
    if not m:
        raise ValueError(f"series name does not match the pattern: {name!r}")
    d = {k: re.sub(r"\s+", " ", v).strip() for k, v in m.groupdict().items()}
    d["price_type"] = d["price_type"].title()      # Retail / Wholesale
    d["currency"] = d["currency"].upper()
    return d


def is_hard_series(parts):
    """Hard cases for the defense: brackets or commas inside the commodity, or a unit with a
    space/digit ("1 unit"). A naive split(", ") or split("(") breaks on these."""
    return bool(re.search(r"[(),]", parts["commodity"]) or re.search(r"[\s\d]", parts["unit"]))


# --------------------------------------------------------------------------- place names
_AR_MAP = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ـ": ""})

# Known spelling variants -> one canonical key. Both sides of the match (market names and the
# governorate list) go through normalize_place(), so the canonical key only has to be consistent.
SPELLING = {
    "assiut": "asyut", "asyout": "asyut", "assyut": "asyut",
    "fayoum": "faiyum", "fayyum": "faiyum", "fayum": "faiyum",
    "menia": "minya", "minia": "minya",
    "menoufia": "monufia", "menofia": "monufia", "minufiya": "monufia", "monufiyya": "monufia",
    "kalyoubia": "qalyubia", "qalyubiyya": "qalyubia", "qalubiya": "qalyubia", "qaliubiya": "qalyubia",
    "sharkia": "sharqia", "sharqiyya": "sharqia", "sharqiya": "sharqia",
    "gharbiyya": "gharbia", "garbia": "gharbia",
    "dakahliya": "dakahlia", "daqahliyya": "dakahlia", "dakhlia": "dakahlia",
    "behera": "beheira", "buhayra": "beheira", "bohayra": "beheira",
    "bani suwayf": "beni suef", "beni sweif": "beni suef", "bani suef": "beni suef",
    "matruh": "matrouh", "marsa matruh": "matrouh", "mersa matruh": "matrouh",
    "bur said": "port said", "portsaid": "port said",
    "ismailiyah": "ismailia", "ismailiya": "ismailia",
    "iskandariyya": "alexandria", "iskandariya": "alexandria",
    "dumyat": "damietta", "bahr ahmar": "red sea", "wadi gedid": "new valley", "wadi gadid": "new valley",
    "suways": "suez", "uqsur": "luxor", "aswan": "aswan", "qina": "qena", "suhaj": "sohag",
}


def normalize_arabic(text):
    """Arabic letters to one form: no diacritics/tatweel, one alef, ya instead of alef maqsura,
    ha instead of ta marbuta."""
    s = unicodedata.normalize("NFKD", str(text))
    s = "".join(c for c in s if not unicodedata.combining(c))      # drops tashkeel, hamza/madda marks
    return s.translate(_AR_MAP)


def normalize_place(text):
    """Key used to match a market name to a governorate name.

    lowercase -> accents/Arabic marks removed -> footnote markers [1] removed ->
    the word "Governorate" removed -> leading "Al-"/"El-" removed from every word ->
    punctuation to spaces -> known spelling variants unified.
    """
    if text is None or (isinstance(text, float) and math.isnan(text)):
        return ""
    s = normalize_arabic(text).casefold()
    s = re.sub(r"[\u2010-\u2015\u2212]", "-", s)                   # every dash type -> "-"
    s = re.sub(r"\[[^\]]*\]", " ", s)                              # footnote markers
    s = re.sub(r"\bgovernorate\b|محافظه", " ", s)
    s = re.sub(r"\b(?:al|el)[\s\-]+(?=\w)", "", s)                 # Al-Minya, El Minya -> minya
    s = re.sub(r"(?<!\w)ال(?=\w)", "", s)                          # Arabic definite article
    s = re.sub(r"[^\w\s]|_", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return SPELLING.get(s, s)


# --------------------------------------------------------------------------- fuzzy matching
def similarity(a, b):
    return SequenceMatcher(None, a, b).ratio()


def fuzzy_match(name_norm, candidates, threshold=0.90, review_low=0.75):
    """Best candidate for an already-normalized name.

    Returns (best_candidate, score, status) with status
      "match"     score >= threshold      (accepted automatically)
      "review"    review_low <= score     (a person decides; saved in market_match_review.csv)
      "no_match"  below review_low
    An exact match always scores 1.0.
    """
    best, score = None, 0.0
    for c in candidates:
        s = 1.0 if c == name_norm else similarity(name_norm, c)
        if s > score:
            best, score = c, s
    if best is None or score < review_low:
        return best, round(score, 3), "no_match"
    return best, round(score, 3), ("match" if score >= threshold else "review")
