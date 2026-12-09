"""Cleaning (Member 2, Role 4). Stage 3: Cleaning.

clean() takes data/interim/fao_prices.csv (Member 1) and returns everything Member 2 delivers:
  prices_clean   row_id, market, market_norm, commodity, price_type, date, price_std, std_unit, is_extreme
  rejected       one table per reason, every row with a reject_reason          (M2-12)
  changelog      step, column, rule, rows_affected, before_example, after_example (M2-13)
  series_table   every distinct series name and its parsed parts                  (M2-03)
  unit_table     the unit conversion table                                         (M2-07)
  match_review   market -> governorate matches, with a column for the human review (M2-06)

Reconciliation rule enforced by an assert:  raw rows = clean rows + rejected rows.
Retail and wholesale are never mixed: price_type is part of every key (KEY below)   (Defense Q5).
"""
import logging
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from src.text_features import fuzzy_match, is_hard_series, normalize_place, parse_series_name

log = logging.getLogger("member2")

# Key of one observation. price_type is part of it: a retail and a wholesale price of the same
# commodity, market and month are two different observations, never duplicates of each other.
KEY = ["market_norm", "commodity", "price_type", "date"]
GROUP = ["commodity", "price_type"]                    # extreme-price flags are per commodity AND price type
CLEAN_COLS = ["row_id", "market", "market_norm", "commodity", "price_type", "date",
              "price_std", "std_unit", "is_extreme"]
REVIEW_COLS = ["market_norm", "best_candidate", "score", "status", "auto_decision", "reviewer_decision"]


@dataclass
class CleanResult:
    prices_clean: pd.DataFrame
    rejected: dict
    changelog: pd.DataFrame
    series_table: pd.DataFrame
    unit_table: pd.DataFrame
    match_review: pd.DataFrame
    raw_rows: int


def _reject(df, mask, bucket, reason, rejected, raw_cols):
    """Move the rows in `mask` to the rejected bucket (raw columns + reject_reason); return what is left."""
    if mask.any():
        r = df.loc[mask, raw_cols].copy()
        r["reject_reason"] = reason[mask].to_numpy() if isinstance(reason, pd.Series) else reason
        rejected.setdefault(bucket, []).append(r)
    return df[~mask]


def match_markets(markets, gov, threshold, review_low, previous_review=None):
    """Match every market name to a governorate. National series are not matched (they stay 'national').
    Decisions a person already typed in an earlier review file are kept."""
    cands = [] if gov is None else sorted(gov["governorate_norm"].dropna().unique())
    rows = []
    for m in sorted(set(markets)):
        if "national" in m:
            rows.append({"market_norm": m, "best_candidate": "", "score": "", "status": "national",
                         "auto_decision": "national (no governorate)", "reviewer_decision": ""})
            continue
        if not cands:
            rows.append({"market_norm": m, "best_candidate": "", "score": "", "status": "no_governorate_list",
                         "auto_decision": "none", "reviewer_decision": ""})
            continue
        best, score, status = fuzzy_match(m, cands, threshold, review_low)
        auto = {"match": f"accept -> {best}", "review": "needs review", "no_match": "no match"}[status]
        rows.append({"market_norm": m, "best_candidate": best or "", "score": score, "status": status,
                     "auto_decision": auto, "reviewer_decision": ""})
    out = pd.DataFrame(rows, columns=REVIEW_COLS)
    if previous_review is not None and len(previous_review):            # never lose a human decision
        keep = previous_review.set_index("market_norm")["reviewer_decision"].fillna("")
        out["reviewer_decision"] = out["market_norm"].map(keep).fillna("")
    return out


def clean(fao, cfg, gov=None, previous_review=None):
    """Run every cleaning step on the FAO table. See the module docstring for the outputs."""
    c = cfg["cleaning"]
    raw_cols = list(fao.columns)
    raw_rows = len(fao)
    assert fao["row_id"].is_unique, "row_id must be unique at ingestion (M2-14)"
    df = fao.copy()
    rejected, changes = {}, []

    def note(step, column, rule, affected, before="", after=""):
        changes.append({"step": step, "column": column, "rule": rule, "rows_affected": int(affected),
                        "before_example": before, "after_example": after})
        log.info("clean %-22s %-12s rows affected: %d", step, column, affected)

    # 1. parse series names (M2-03) ------------------------------------------------------------
    parsed, series_rows = {}, []
    for name in sorted(df["series_name"].dropna().unique()):
        try:
            p = parse_series_name(name)
            parsed[name] = p
            series_rows.append({"series_name": name, **p, "parse_ok": True, "hard_case": is_hard_series(p)})
        except ValueError:
            series_rows.append({"series_name": name, "parse_ok": False, "hard_case": True})
    series_table = pd.DataFrame(series_rows)
    ok = df["series_name"].isin(parsed)
    df = _reject(df, ~ok, "unparsed_series", "series name does not match the pattern", rejected, raw_cols)
    note("parse_series_name", "series_name", "split into country, market, commodity, price_type, currency, unit",
         int((~ok).sum()), df["series_name"].iloc[0] if len(df) else "",
         str(parsed[df["series_name"].iloc[0]]) if len(df) else "")
    for col in ["market", "commodity", "price_type", "currency", "unit"]:
        df[col + "_p"] = df["series_name"].map(lambda s, col=col: parsed[s][col])

    # 2. missing values (written policy: reject, never fill) ----------------------------------
    df["price"] = pd.to_numeric(df["price"], errors="coerce")
    n_before = len(df)
    df = _reject(df, df["price"].isna(), "missing_values", "missing price", rejected, raw_cols)
    note("missing_price", "price", "row with no numeric price is rejected, not filled", n_before - len(df))
    n_before = len(df)
    df = _reject(df, df["price"] <= 0, "missing_values", "non-positive price", rejected, raw_cols)
    note("non_positive_price", "price", "price <= 0 is rejected", n_before - len(df))
    n_before = len(df)
    df = _reject(df, df["date"].isna() | (df["date"].astype("string").str.strip() == ""),
                 "missing_values", "missing date", rejected, raw_cols)
    note("missing_date", "date", "row with no date cannot be placed in a month and is rejected", n_before - len(df))

    # 3. text normalisation + matching market names to governorates (M2-04, M2-06) ---------------
    df["market"] = df["market_p"]
    df["market_norm"] = df["market"].map(normalize_place)
    df["commodity"] = df["commodity_p"]
    df["price_type"] = df["price_type_p"]                       # "Retail" / "Wholesale" kept apart
    changed = df["market"].str.casefold() != df["market_norm"]
    note("normalize_place", "market_norm", "lowercase, drop Al-/El-/Governorate, unify spellings (counts rows whose key differs from the lowercased name)",
         changed.sum(), df["market"].iloc[0] if len(df) else "", df["market_norm"].iloc[0] if len(df) else "")
    match_review = match_markets(df["market_norm"], gov, c["fuzzy_threshold"], c["fuzzy_review_low"], previous_review)
    accepted = {}
    for _, r in match_review.iterrows():
        if r["reviewer_decision"].strip().lower() == "accept" and r["best_candidate"]:
            accepted[r["market_norm"]] = r["best_candidate"]            # a person said yes
        elif r["status"] == "match":
            accepted[r["market_norm"]] = r["best_candidate"]            # score >= threshold
    remap = df["market_norm"].map(accepted)
    n_remap = int((remap.notna() & (remap != df["market_norm"])).sum())
    ex = next(((k, v) for k, v in accepted.items() if k != v), ("", ""))
    df["market_norm"] = remap.fillna(df["market_norm"])
    note("fuzzy_match_market", "market_norm", f"similarity >= {c['fuzzy_threshold']} (or reviewed 'accept') "
         "-> governorate key", n_remap, ex[0], ex[1])

    # 4. one standard unit per commodity (M2-07) --------------------------------------------------
    rules = {k: tuple(v) for k, v in c["unit_rules"].items()}
    bad_unit = ~df["unit_p"].isin(rules) | (df["currency_p"] != c["allowed_currency"])
    n_before = len(df)
    df = _reject(df, bad_unit, "bad_unit", "no conversion rule for this unit or currency", rejected, raw_cols)
    note("reject_no_rule", "unit", f"unit not in unit_rules or currency != {c['allowed_currency']}", n_before - len(df))
    df["factor"] = df["unit_p"].map(lambda u: rules[u][1])
    df["std_unit"] = df["currency_p"] + "/" + df["unit_p"].map(lambda u: rules[u][0])
    df["price_std"] = (df["price"] * df["factor"]).round(4)
    unit_table = (df.groupby(["commodity", "unit_p", "currency_p", "std_unit", "factor"], as_index=False)
                  .size().rename(columns={"unit_p": "source_unit", "currency_p": "currency", "size": "rows"}))
    moved = df["factor"] != 1
    note("convert_units", "price_std", "price_std = price x factor from unit_rules", moved.sum(),
         "n/a: every source unit already equals its standard unit" if not moved.any() else "",
         "")

    # 5. duplicates: same market, commodity, price type and date (M2-11) ---------------------------
    df = df.sort_values(KEY + ["row_id"]).reset_index(drop=True)
    dup = df.duplicated(KEY, keep="first")
    kept = df.groupby(KEY)["row_id"].transform("first")
    n_before = len(df)
    df = _reject(df, dup, "duplicates", "duplicate of " + kept.astype(str), rejected, raw_cols)
    note("deduplicate", "row", "same " + "+".join(KEY) + ": keep the lowest row_id, reject the rest",
         n_before - len(df))

    # 6. extreme prices: flag, never delete (M2-08) --------------------------------------------------
    q1 = df.groupby(GROUP)["price_std"].transform(lambda s: s.quantile(0.25))
    q3 = df.groupby(GROUP)["price_std"].transform(lambda s: s.quantile(0.75))
    k = c["iqr_factor"]
    df["is_extreme"] = (df["price_std"] < q1 - k * (q3 - q1)) | (df["price_std"] > q3 + k * (q3 - q1))
    first = df[df["is_extreme"]].head(1)
    note("flag_extreme", "is_extreme", f"outside [Q1 - {k}*IQR, Q3 + {k}*IQR] per {' + '.join(GROUP)}; flagged only",
         df["is_extreme"].sum(), f"{first['price_std'].iloc[0]} {first['std_unit'].iloc[0]}" if len(first) else "",
         "is_extreme = True" if len(first) else "")

    # 7. result + reconciliation -------------------------------------------------------------------
    prices = df[CLEAN_COLS].sort_values(["market_norm", "commodity", "price_type", "date"]).reset_index(drop=True)
    rej = {}
    for bucket in ["unparsed_series", "missing_values", "bad_unit", "duplicates"]:      # always the same four files
        parts = rejected.get(bucket)
        rej[bucket] = (pd.concat(parts, ignore_index=True) if parts
                       else pd.DataFrame(columns=raw_cols + ["reject_reason"]))
    n_rej = sum(len(v) for v in rej.values())
    assert raw_rows == len(prices) + n_rej, f"raw {raw_rows} != clean {len(prices)} + rejected {n_rej}"
    assert prices["row_id"].is_unique
    assert not prices.duplicated(KEY).any()
    log.info("clean done: raw %d = clean %d + rejected %d", raw_rows, len(prices), n_rej)
    return CleanResult(prices, rej, pd.DataFrame(changes), series_table, unit_table, match_review, raw_rows)


def missing_months(prices):
    """Per series: months between first and last observation that have no row. Gaps are reported, never filled."""
    d = prices.assign(month=pd.to_datetime(prices["date"], format="%Y-%m-%d").dt.to_period("M"))
    g = d.groupby(["market_norm"] + GROUP)["month"].agg(first="min", last="max", present="nunique")
    g["expected"] = [(b - a).n + 1 for a, b in zip(g["first"], g["last"])]
    g["missing"] = g["expected"] - g["present"]
    return g.reset_index()


def save_result(res, interim, rejected_dir, final_dir, reports_dir):
    """Write every Member 2 file. Returns the list of paths written."""
    out = []
    def w(df, path):
        df.to_csv(path, index=False); out.append(path)
    w(res.prices_clean, Path(interim) / "prices_clean.csv")
    for bucket, df in res.rejected.items():
        w(df, Path(rejected_dir) / f"rejected_{bucket}.csv")
    w(res.series_table, Path(final_dir) / "series_breakdown.csv")
    w(res.unit_table, Path(final_dir) / "unit_conversion.csv")
    w(res.match_review, Path(interim) / "market_match_review.csv")
    w(res.changelog, Path(reports_dir) / "cleaning_changelog.csv")
    return out
