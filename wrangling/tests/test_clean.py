"""Tests for src/clean.py on SYNTHETIC rows that contain the defects the real FAO data does not have."""
import pandas as pd
import pytest
import yaml

from src.clean import clean, match_markets, missing_months

CFG = yaml.safe_load(open("config.yaml", encoding="utf-8"))


def raw(rows):
    return pd.DataFrame(rows, columns=["row_id", "series_name", "date", "price", "unit", "currency", "series_uuid"])


S_RET = "Egypt, Cairo, Sugar, Retail (EGP/Kg)"
S_WHO = "Egypt, Cairo, Sugar, Wholesale (EGP/100 Kg)"


@pytest.fixture
def messy():
    return raw([
        ["a1", S_RET, "2024-01-01", 40.0, "Kg", "EGP", "u1"],
        ["a2", S_RET, "2024-01-01", 41.0, "Kg", "EGP", "u1"],          # duplicate of a1 (same key)
        ["a3", S_RET, "2024-02-01", None, "Kg", "EGP", "u1"],          # missing price
        ["a4", S_RET, "2024-03-01", 0.0, "Kg", "EGP", "u1"],           # non-positive
        ["a5", S_WHO, "2024-01-01", 3500.0, "100 Kg", "EGP", "u2"],    # same market/commodity/month, wholesale
        ["a6", "Egypt, Cairo, Sugar, Retail (USD/Kg)", "2024-01-01", 1.0, "Kg", "USD", "u3"],   # currency without rule
        ["a7", "Egypt, Cairo, Sugar, Retail (EGP/Bag)", "2024-01-01", 5.0, "Bag", "EGP", "u4"],  # unit without rule
        ["a8", "not a series name", "2024-01-01", 5.0, "Kg", "EGP", "u5"],                       # unparseable
        ["a9", S_RET, "2024-04-01", 42.0, "Kg", "EGP", "u1"],
    ])


def test_every_dropped_row_has_a_reason_and_rows_reconcile(messy):
    r = clean(messy, CFG)
    rejected = pd.concat(r.rejected.values())
    assert set(rejected["row_id"]) == {"a2", "a3", "a4", "a6", "a7", "a8"}
    assert rejected["reject_reason"].notna().all() and (rejected["reject_reason"] != "").all()
    assert len(r.prices_clean) + len(rejected) == len(messy) == r.raw_rows
    assert set(r.prices_clean["row_id"]) == {"a1", "a5", "a9"}


def test_duplicate_keeps_lowest_row_id_and_names_it(messy):
    r = clean(messy, CFG)
    d = r.rejected["duplicates"]
    assert d["row_id"].tolist() == ["a2"] and d["reject_reason"].iloc[0] == "duplicate of a1"


def test_retail_and_wholesale_are_separate_series_not_duplicates(messy):   # Defense Q5
    r = clean(messy, CFG)
    jan = r.prices_clean[r.prices_clean["date"] == "2024-01-01"]
    assert sorted(jan["price_type"]) == ["Retail", "Wholesale"]


def test_unit_conversion_100kg_to_kg(messy):
    r = clean(messy, CFG)
    w = r.prices_clean.set_index("row_id").loc["a5"]
    assert w["price_std"] == pytest.approx(35.0) and w["std_unit"] == "EGP/kg"
    assert r.unit_table.set_index("source_unit").loc["100 Kg", "factor"] == 0.01


def test_extreme_price_is_flagged_not_deleted():
    rows = [[f"r{i}", S_RET, f"2024-{i:02d}-01", 40.0 + i, "Kg", "EGP", "u"] for i in range(1, 11)]
    rows.append(["r99", S_RET, "2024-12-01", 900.0, "Kg", "EGP", "u"])
    r = clean(raw(rows), CFG)
    flagged = r.prices_clean[r.prices_clean["is_extreme"]]
    assert flagged["row_id"].tolist() == ["r99"] and len(r.prices_clean) == 11


def test_row_id_is_carried_to_the_clean_table(messy):
    r = clean(messy, CFG)
    assert set(r.prices_clean["row_id"]) <= set(messy["row_id"])


def test_changelog_has_one_row_per_step_with_counts(messy):
    log = clean(messy, CFG).changelog.set_index("step")
    assert log.loc["deduplicate", "rows_affected"] == 1
    assert log.loc["missing_price", "rows_affected"] == 1
    assert log.loc["non_positive_price", "rows_affected"] == 1
    assert list(clean(messy, CFG).changelog.columns) == ["step", "column", "rule", "rows_affected",
                                                         "before_example", "after_example"]


GOV = pd.DataFrame({"governorate_norm": ["alexandria", "minya", "sharqia", "cairo"]})


def test_market_matching_national_match_review_and_human_decision():
    from src.text_features import normalize_place
    markets = [normalize_place(m) for m in ["National Average", "Menia", "Sharkiya", "Tanta"]]   # menia -> minya (spelling rule)
    mm = match_markets(markets, GOV, 0.90, 0.75).set_index("market_norm")
    assert mm.loc["national average", "status"] == "national"
    assert (mm.loc["minya", "status"], mm.loc["minya", "score"]) == ("match", 1.0)
    assert (mm.loc["sharkiya", "status"], mm.loc["sharkiya", "best_candidate"]) == ("review", "sharqia")
    assert mm.loc["tanta", "status"] == "no_match"
    prev = pd.DataFrame({"market_norm": ["sharkiya"], "reviewer_decision": ["accept"]})
    kept = match_markets(["sharkiya"], GOV, 0.90, 0.75, prev)
    assert kept["reviewer_decision"].iloc[0] == "accept"           # a typed decision survives a re-run


def test_reviewed_accept_rewrites_market_key():
    fao = raw([["b1", "Egypt, Sharkiya, Sugar, Retail (EGP/Kg)", "2024-01-01", 40.0, "Kg", "EGP", "u"]])
    prev = pd.DataFrame({"market_norm": ["sharkiya"], "reviewer_decision": ["accept"]})
    assert clean(fao, CFG, GOV, prev).prices_clean["market_norm"].iloc[0] == "sharqia"
    assert clean(fao, CFG, GOV).prices_clean["market_norm"].iloc[0] == "sharkiya"    # not accepted yet


def test_missing_months_are_counted_not_filled():
    r = clean(raw([["c1", S_RET, "2024-01-01", 1.0, "Kg", "EGP", "u"],
                   ["c2", S_RET, "2024-04-01", 2.0, "Kg", "EGP", "u"]]), CFG)
    mm = missing_months(r.prices_clean)
    assert mm["missing"].iloc[0] == 2 and len(r.prices_clean) == 2
