"""Member 3: explicit date parsing and monthly price transformation."""
from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

log = logging.getLogger("pipeline")

REQUIRED_COLUMNS = {
    "row_id", "market", "governorate", "commodity", "price_type", "date",
    "price_std", "std_unit", "inflation_pct", "usd_egp",
}
GROUP_KEYS = ["market", "governorate", "commodity", "price_type"]
FINAL_COLUMNS = [
    "month", "commodity", "price_type", "market", "governorate",
    "median_price", "yoy_pct", "inflation_pct", "usd_egp",
]


def parse_dates(values: pd.Series, formats: list[str]) -> tuple[pd.Series, pd.Series]:
    """Parse only configured formats, in UTC; return parsed timestamps and invalid mask."""
    parsed = pd.Series(pd.NaT, index=values.index, dtype="datetime64[ns, UTC]")
    text = values.astype("string").str.strip()
    for fmt in formats:
        pending = parsed.isna() & text.notna() & text.ne("")
        if pending.any():
            parsed.loc[pending] = pd.to_datetime(
                text.loc[pending], format=fmt, errors="coerce", utc=True, exact=True
            )
    invalid = parsed.isna()
    return parsed, invalid


def transform(
    source: pd.DataFrame,
    cfg: dict,
    invalid_dates_path: str | Path | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build the tidy monthly dataset using the configured median or mean."""
    missing = sorted(REQUIRED_COLUMNS - set(source.columns))
    if missing:
        raise ValueError(f"merged input is missing required columns: {missing}")

    settings = cfg["transformation"]
    agg_name = str(settings.get("aggregation", "median")).lower()
    if agg_name not in {"median", "mean"}:
        raise ValueError("transformation.aggregation must be 'median' or 'mean'")
    formats = settings.get("date_formats", ["%Y-%m-%d"])
    work = source.copy()
    work["price_std"] = pd.to_numeric(work["price_std"], errors="coerce")
    parsed, invalid = parse_dates(work["date"], formats)
    rejected = work.loc[invalid].copy()
    if not rejected.empty:
        rejected["reject_reason"] = "date did not match any configured explicit format"
        log.warning("transform rejected %d rows with invalid dates", len(rejected))
        for row in rejected[["row_id", "date"]].itertuples(index=False, name=None):
            log.warning("invalid date row_id=%s value=%s", row[0], row[1])
    if invalid_dates_path is not None:
        path = Path(invalid_dates_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        rejected.to_csv(path, index=False)

    work = work.loc[~invalid].copy()
    work["_date_utc"] = parsed.loc[~invalid]
    start = pd.Timestamp(settings["date_start"], tz="UTC")
    end = pd.Timestamp(settings["date_end"], tz="UTC")
    outside = (work["_date_utc"] < start) | (work["_date_utc"] > end)
    if outside.any():
        log.info("transform excluded %d rows outside the configured date window", int(outside.sum()))
    work = work.loc[~outside].copy()

    twist = cfg.get("personal_twist", {}) or {}
    twist_type = str(twist.get("type") or "").strip().lower()
    twist_value = twist.get("value")
    if twist_type and twist_value is not None:
        before_twist = len(work)
        target = str(twist_value).strip().casefold()
        if twist_type in {"governorate", "province"}:
            mask = work["governorate"].astype("string").str.strip().str.casefold().eq(target)
        elif twist_type in {"market", "city"}:
            mask = work["market"].astype("string").str.strip().str.casefold().eq(target)
        elif twist_type in {"commodity", "category"}:
            mask = work["commodity"].astype("string").str.strip().str.casefold().eq(target)
        elif twist_type in {"date_window", "date range", "date_range"}:
            if isinstance(twist_value, dict):
                twist_start, twist_end = twist_value.get("start"), twist_value.get("end")
            elif isinstance(twist_value, (list, tuple)) and len(twist_value) == 2:
                twist_start, twist_end = twist_value
            else:
                raise ValueError("date_window personal twist value must be {start, end} or [start, end]")
            if not twist_start or not twist_end:
                raise ValueError("date_window personal twist requires both start and end")
            twist_start = pd.Timestamp(twist_start, tz="UTC")
            twist_end = pd.Timestamp(twist_end, tz="UTC")
            mask = work["_date_utc"].between(twist_start, twist_end, inclusive="both")
        else:
            raise ValueError(f"unsupported personal_twist.type: {twist_type}")
        work = work.loc[mask].copy()
        log.info("personal twist %s=%s retained %d/%d rows", twist_type, twist_value, len(work), before_twist)
    elif twist_type or twist_value is not None:
        raise ValueError("personal_twist.type and personal_twist.value must both be set")
    else:
        log.warning("personal twist is not set; no team-specific filter was applied")

    work["month"] = work["_date_utc"].dt.to_period("M").astype("string")
    work["year"] = work["_date_utc"].dt.year

    # Indicators are annual, so first() preserves their joined value within each month.
    grouped = work.groupby(GROUP_KEYS + ["month"], dropna=False, sort=True)
    agg = grouped.agg(
        median_price=("price_std", agg_name),
        inflation_pct=("inflation_pct", "first"),
        usd_egp=("usd_egp", "first"),
        std_unit=("std_unit", "first"),
    ).reset_index()
    agg["year"] = pd.PeriodIndex(agg["month"], freq="M").year

    # Match each row to the same series exactly 12 calendar months earlier.
    series_keys = GROUP_KEYS
    previous = agg[series_keys + ["month", "median_price"]].copy()
    previous["month"] = (pd.PeriodIndex(previous["month"], freq="M") + 12).astype("string")
    previous = previous.rename(columns={"median_price": "_price_12m_ago"})
    agg = agg.merge(previous, on=series_keys + ["month"], how="left", validate="one_to_one")
    agg["yoy_pct"] = (agg["median_price"] / agg["_price_12m_ago"] - 1) * 100
    agg["yoy_pct"] = agg["yoy_pct"].where(agg["_price_12m_ago"].gt(0))
    result = agg[FINAL_COLUMNS].sort_values(
        ["month", "commodity", "price_type", "market", "governorate"]
    ).reset_index(drop=True)
    result["median_price"] = result["median_price"].round(4)
    result["yoy_pct"] = result["yoy_pct"].round(4)
    log.info("transform completed: %d source rows -> %d monthly rows (%s)", len(source), len(result), agg_name)
    return result, rejected
