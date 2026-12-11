"""Member 3: data-quality checks and a machine-readable pass/fail report."""
from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

log = logging.getLogger("pipeline")


def _check(name: str, passed: bool, failing_rows: int, detail: str) -> dict:
    return {"check": name, "passed": bool(passed), "failing_rows": int(failing_rows), "detail": detail}


def validate(
    final_df: pd.DataFrame,
    merged_df: pd.DataFrame,
    cfg: dict,
    invalid_dates: pd.DataFrame,
    raw_df: pd.DataFrame | None = None,
    clean_df: pd.DataFrame | None = None,
    rejected_dir: str | Path | None = None,
) -> pd.DataFrame:
    """Run at least eight checks and return a report with explicit pass/fail values."""
    settings = cfg["transformation"]
    start = pd.Period(settings["date_start"], freq="M")
    end = pd.Period(settings["date_end"], freq="M")
    months = pd.PeriodIndex(final_df["month"], freq="M") if len(final_df) else pd.PeriodIndex([], freq="M")
    key = ["month", "commodity", "price_type", "market", "governorate"]

    checks = []
    checks.append(_check("final monthly dataset is not empty", not final_df.empty, 0 if not final_df.empty else 1, f"rows={len(final_df)}"))
    bad_price = pd.to_numeric(final_df["median_price"], errors="coerce").isna() | (final_df["median_price"] <= 0)
    checks.append(_check("monthly prices are numeric and greater than zero", not bad_price.any(), bad_price.sum(), "median_price > 0"))

    outside = (months < start) | (months > end)
    checks.append(_check("months are inside the configured window", not outside.any(), outside.sum(), f"{start} through {end}"))

    valid_markets = final_df["market"].notna() & final_df["market"].astype("string").str.strip().ne("")
    valid_gov = final_df["governorate"].notna() & final_df["governorate"].astype("string").str.strip().ne("")
    checks.append(_check("each market has a governorate or national label", (valid_markets & valid_gov).all(), (~(valid_markets & valid_gov)).sum(), "market and governorate are non-empty"))

    duplicate = final_df.duplicated(key, keep=False)
    checks.append(_check("monthly series keys are unique", not duplicate.any(), duplicate.sum(), ", ".join(key)))

    unit_check = merged_df.groupby("commodity")["std_unit"].nunique(dropna=True)
    mixed_units = set(unit_check[unit_check > 1].index)
    missing_units = merged_df["std_unit"].isna() | merged_df["std_unit"].astype("string").str.strip().eq("")
    checks.append(_check("each commodity has one non-empty standard unit", not mixed_units and not missing_units.any(), missing_units.sum() + len(mixed_units), f"mixed-unit commodities: {sorted(mixed_units)}"))

    yoy = pd.to_numeric(final_df["yoy_pct"], errors="coerce")
    low, high = settings.get("yoy_min_pct", -100.0), settings.get("yoy_max_pct", 1000.0)
    invalid_yoy = yoy.notna() & ((yoy < low) | (yoy > high))
    checks.append(_check("year-over-year change is within the configured range", not invalid_yoy.any(), invalid_yoy.sum(), f"{low}% through {high}% (missing comparison months remain blank)"))

    dates = pd.to_datetime(merged_df["date"], format="%Y-%m-%d", errors="coerce", utc=True)
    invalid_logged = int(len(invalid_dates))
    missing_date_input = int(dates.isna().sum())
    checks.append(_check("invalid dates are documented and excluded", invalid_logged == missing_date_input, abs(invalid_logged - missing_date_input), f"logged rejects: {invalid_logged}; invalid merged dates: {missing_date_input}"))

    # Confirm World Bank years are joined, allowing only years after the latest published year
    # to have both indicators blank (the expected case for the latest FAO observations).
    wb_years = set(pd.to_numeric(merged_df.loc[merged_df["inflation_pct"].notna() | merged_df["usd_egp"].notna(), "year"], errors="coerce").dropna().astype(int))
    all_years = set(pd.to_numeric(merged_df["year"], errors="coerce").dropna().astype(int))
    last_wb_year = max(wb_years) if wb_years else None
    unexpected_years = {y for y in all_years if y not in wb_years and (last_wb_year is None or y <= last_wb_year)}
    checks.append(_check("World Bank indicators are joined where published", not unexpected_years, len(unexpected_years), f"unpublished later years may remain blank; missing interior years: {sorted(unexpected_years)}"))

    # Raw-to-clean reconciliation is the meaningful row-level count; monthly aggregation can
    # combine observations and is separately covered by unique-key validation.
    if rejected_dir is not None:
        rejected_count = 0
        folder = Path(rejected_dir)
        for path in folder.glob("rejected_*.csv"):
            if path.name == "rejected_invalid_dates.csv":
                continue
            try:
                rejected_count += len(pd.read_csv(path))
            except pd.errors.EmptyDataError:
                pass
    else:
        rejected_count = 0
    if raw_df is None:
        raw_count = len(merged_df)
    else:
        raw_count = len(raw_df)
    clean_count = len(clean_df) if clean_df is not None else len(merged_df)
    reconciles = raw_count == clean_count + rejected_count
    checks.append(_check("raw rows reconcile with cleaned rows and rejected rows", reconciles, abs(raw_count - clean_count - rejected_count), f"raw={raw_count}, cleaned={clean_count}, rejected={rejected_count}"))

    twist = cfg.get("personal_twist", {}) or {}
    twist_type = str(twist.get("type") or "").strip().lower()
    twist_value = twist.get("value")
    twist_ok, twist_failures, twist_detail = False, max(len(final_df), 1), "personal twist is not assigned in config.yaml"
    if twist_type and twist_value is not None:
        target = str(twist_value).strip().casefold()
        if twist_type in {"governorate", "province"}:
            matches = final_df["governorate"].astype("string").str.strip().str.casefold().eq(target)
            twist_detail = f"expected governorate={twist_value}"
        elif twist_type in {"market", "city"}:
            matches = final_df["market"].astype("string").str.strip().str.casefold().eq(target)
            twist_detail = f"expected market={twist_value}"
        elif twist_type in {"commodity", "category"}:
            matches = final_df["commodity"].astype("string").str.strip().str.casefold().eq(target)
            twist_detail = f"expected commodity={twist_value}"
        elif twist_type in {"date_window", "date range", "date_range"}:
            if isinstance(twist_value, dict):
                twist_start, twist_end = twist_value.get("start"), twist_value.get("end")
            elif isinstance(twist_value, (list, tuple)) and len(twist_value) == 2:
                twist_start, twist_end = twist_value
            else:
                twist_start = twist_end = None
            if twist_start and twist_end:
                periods = pd.PeriodIndex(final_df["month"], freq="M")
                start_period = pd.Period(pd.Timestamp(twist_start).strftime("%Y-%m"), freq="M")
                end_period = pd.Period(pd.Timestamp(twist_end).strftime("%Y-%m"), freq="M")
                matches = pd.Series((periods >= start_period) & (periods <= end_period), index=final_df.index)
                twist_detail = f"expected date window={twist_start} through {twist_end}"
            else:
                matches = pd.Series(False, index=final_df.index)
                twist_detail = "date_window twist needs start and end"
        else:
            matches = pd.Series(False, index=final_df.index)
            twist_detail = f"unsupported personal twist type: {twist_type}"
        twist_failures = int((~matches).sum())
        twist_ok = bool(len(final_df) and matches.all())
    checks.append(_check("instructor-assigned personal twist is configured and applied", twist_ok, twist_failures, twist_detail))

    report = pd.DataFrame(checks)
    log.info("validation complete: %d/%d checks passed", int(report["passed"].sum()), len(report))
    return report


def save_report(report: pd.DataFrame, path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    report.to_csv(path, index=False)
    lines = ["# Validation report", "", f"Passed {int(report['passed'].sum())} of {len(report)} checks.", "",
             "| Check | Result | Failing rows | Detail |", "|---|---:|---:|---|"]
    for row in report.to_dict("records"):
        lines.append(f"| {row['check']} | {'PASS' if row['passed'] else 'FAIL'} | {row['failing_rows']} | {row['detail']} |")
    path.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")
