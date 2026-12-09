"""M2-05: tests for the text and pattern features (series names, place names, fuzzy matching)."""
import pytest

from src.text_features import fuzzy_match, is_hard_series, normalize_place, parse_series_name

# 8 series names -> (market, commodity, price_type, currency, unit)
SERIES = [
    ("Egypt, National Average, Wheat (flour), Retail (EGP/Kg)", ("National Average", "Wheat (flour)", "Retail", "EGP", "Kg")),
    ("Egypt, National Average, Rice (packaged), Retail (EGP/Kg)", ("National Average", "Rice (packaged)", "Retail", "EGP", "Kg")),
    ("Egypt, National Average, Rice (unpackaged), Retail (EGP/Kg)", ("National Average", "Rice (unpackaged)", "Retail", "EGP", "Kg")),
    ("Egypt, National Average, Chicken, Retail (EGP/1 unit)", ("National Average", "Chicken", "Retail", "EGP", "1 unit")),
    ("Egypt, National Average, Cottonseed oil, Retail (EGP/Liter)", ("National Average", "Cottonseed oil", "Retail", "EGP", "Liter")),
    ("Egypt, Cairo, Sugar, wholesale (EGP/100 Kg)", ("Cairo", "Sugar", "Wholesale", "EGP", "100 Kg")),   # lower case + other unit
    ("Egypt,  Asyut ,  Beans, dry , Retail (egp/kg)", ("Asyut", "Beans, dry", "Retail", "EGP", "kg")),   # extra spaces, comma in commodity
    ("Egypt, Giza, Fish (Tilapia), Retail (EGP/Kg)", ("Giza", "Fish (Tilapia)", "Retail", "EGP", "Kg")),
]


@pytest.mark.parametrize("name,expected", SERIES)
def test_parse_series_name(name, expected):
    p = parse_series_name(name)
    assert (p["market"], p["commodity"], p["price_type"], p["currency"], p["unit"]) == expected
    assert p["country"] == "Egypt"


@pytest.mark.parametrize("bad", ["Egypt, National Average, Bread", "", "Wheat (flour), Retail (EGP/Kg)",
                                 "Egypt, Cairo, Sugar, Semi-wholesale (EGP/Kg)"])
def test_unparseable_names_raise_instead_of_guessing(bad):
    with pytest.raises(ValueError):
        parse_series_name(bad)


def test_hard_cases_are_flagged():
    assert is_hard_series(parse_series_name(SERIES[0][0]))           # brackets in commodity
    assert is_hard_series(parse_series_name(SERIES[3][0]))           # unit with a space: "1 unit"
    assert not is_hard_series(parse_series_name("Egypt, National Average, Sugar, Retail (EGP/Kg)"))


# 9 place names -> normalized key
PLACES = [
    ("El-Minya Governorate", "minya"),
    ("Al Fayyum", "faiyum"),                    # prefix + spelling variant
    ("Alexandria", "alexandria"),               # "Al" inside a word must NOT be removed
    ("Kafr El-Sheikh", "kafr sheikh"),
    ("Assiut[1]", "asyut"),                     # footnote marker + spelling variant
    ("Port-Said", "port said"),
    ("  Aswan  ", "aswan"),
    ("Cairo Governorate", "cairo"),
    ("Al\u2011Minya", "minya"),                 # non-breaking hyphen
]


@pytest.mark.parametrize("raw,expected", PLACES)
def test_normalize_place(raw, expected):
    assert normalize_place(raw) == expected


def test_normalize_place_handles_missing_and_arabic():
    assert normalize_place(None) == "" and normalize_place(float("nan")) == ""
    assert normalize_place("القاهرة") == normalize_place("قاهرة")      # Arabic definite article removed


def test_same_place_written_differently_gets_the_same_key():
    assert normalize_place("El-Minya Governorate") == normalize_place("Menia") == normalize_place("Al Minya")


CANDS = ["alexandria", "asyut", "kafr sheikh", "minya", "qalyubia", "sharqia", "south sinai"]


def test_fuzzy_exact_and_close_match_are_accepted():
    assert fuzzy_match("asyut", CANDS) == ("asyut", 1.0, "match")
    best, score, status = fuzzy_match("alexandrea", CANDS)
    assert (best, status) == ("alexandria", "match") and score >= 0.90


def test_fuzzy_borderline_goes_to_review_and_unknown_is_no_match():
    assert fuzzy_match("sharkiya", CANDS)[2] == "review"            # 0.80: between 0.75 and 0.90
    assert fuzzy_match("tanta", CANDS)[2] == "no_match"


def test_fuzzy_threshold_comes_from_the_caller():
    assert fuzzy_match("sharkiya", CANDS, threshold=0.78)[2] == "match"
    assert fuzzy_match("sharkiya", CANDS, threshold=0.90, review_low=0.85)[2] == "no_match"
    assert fuzzy_match("x", [])[2] == "no_match"
