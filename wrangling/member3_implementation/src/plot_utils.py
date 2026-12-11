"""Member 3: pandas-based figures for the complete project submission."""
from __future__ import annotations

import logging
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

log = logging.getLogger("pipeline")


def _save(ax, path: Path, title: str, xlabel: str, ylabel: str) -> None:
    ax.set_title(title)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.figure.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    ax.figure.savefig(path, dpi=160, bbox_inches="tight")
    plt.close(ax.figure)


def _commodity_match(values: pd.Series, token: str) -> pd.Series:
    return values.astype("string").str.casefold().str.contains(token.casefold(), na=False)


def build_figures(
    final_df: pd.DataFrame,
    merged_df: pd.DataFrame,
    raw_df: pd.DataFrame,
    clean_df: pd.DataFrame,
    figures_dir: str | Path,
) -> dict[str, str]:
    """Write six pipeline figures and return a 1–2 sentence finding for each."""
    out = Path(figures_dir)
    out.mkdir(parents=True, exist_ok=True)
    findings: dict[str, str] = {}

    # A. Retail wheat flour and rice. Reindex only for plotting so absent months render as gaps.
    line_data = final_df[final_df["price_type"].astype("string").str.casefold().eq("retail")].copy()
    wheat = line_data[_commodity_match(line_data["commodity"], "flour")]
    rice = line_data[_commodity_match(line_data["commodity"], "rice")]
    selected = pd.concat([wheat, rice], ignore_index=True)
    ax = None
    if selected.empty:
        pd.Series(dtype=float).plot.line(ax=None, figsize=(10, 5))
        ax = plt.gca()
        ax.text(0.5, 0.5, "No wheat flour or rice retail rows in the selected window", ha="center", va="center", transform=ax.transAxes)
    else:
        selected["month_period"] = pd.PeriodIndex(selected["month"], freq="M")
        all_months = pd.period_range(selected["month_period"].min(), selected["month_period"].max(), freq="M")
        plot = selected.pivot_table(index="month_period", columns="commodity", values="median_price", aggfunc="median").reindex(all_months)
        plot.index = plot.index.to_timestamp().tz_localize("UTC")
        ax = plot.plot.line(figsize=(10, 5), marker=".")
    _save(ax, out / "fig_wheat_rice_prices.png", "Wheat flour and rice retail prices over time", "Month (UTC)", "Median price (EGP per standard unit)")
    if selected.empty:
        findings["fig_wheat_rice_prices.png"] = "No wheat flour or rice retail observations were present in the configured date window. The chart leaves the data absent rather than fabricating prices."
    else:
        latest = selected.sort_values("month").groupby("commodity").tail(1).set_index("commodity")["median_price"]
        findings["fig_wheat_rice_prices.png"] = "The lines show monthly median retail prices for wheat flour and rice. Missing months are kept as visible gaps, and the latest plotted levels are " + "; ".join(f"{k}: {v:.2f}" for k, v in latest.items()) + "."

    # B. Distribution before and after conversion, using row_id to pair source and cleaned rows.
    before = raw_df[["row_id", "series_name", "price", "unit"]].copy()
    after = clean_df[["row_id", "commodity", "price_std", "std_unit"]].copy()
    paired = before.merge(after, on="row_id", how="inner", validate="one_to_one")
    flour = paired[_commodity_match(paired["commodity"], "flour")].copy()
    if flour.empty:
        chosen = paired.groupby("commodity", sort=True).head(1)["commodity"].iloc[0] if not paired.empty else None
        sample = paired[paired["commodity"].eq(chosen)] if chosen else paired
        label = str(chosen) if chosen else "No matched rows"
    else:
        sample, label = flour, "Wheat flour"
    distributions = pd.DataFrame({
        "Source price\n(original unit)": pd.to_numeric(sample["price"], errors="coerce"),
        "Standardized price\n(EGP per standard unit)": pd.to_numeric(sample["price_std"], errors="coerce"),
    })
    ax = distributions.plot.box(figsize=(8, 5), grid=True)
    _save(ax, out / "fig_price_before_after.png", f"Price distribution before and after unit conversion — {label}", "Processing stage", "Price (EGP; unit noted in series/unit fields)")
    findings["fig_price_before_after.png"] = f"The paired box plots use {len(sample)} {label} observations matched by row_id. The raw and standardized values are shown together to make the unit conversion effect visible; their units are identified in the source and standard-unit columns."

    # C. Latest YoY by commodity, sorted for readable comparison.
    yoy = final_df.dropna(subset=["yoy_pct"]).copy()
    if yoy.empty:
        latest_yoy = pd.Series(dtype=float)
    else:
        newest = yoy["month"].max()
        latest_yoy = (yoy[yoy["month"].eq(newest)].groupby("commodity")["yoy_pct"].median().sort_values())
    ax = latest_yoy.plot.barh(figsize=(9, max(4, 0.45 * max(len(latest_yoy), 1))))
    _save(ax, out / "fig_yoy_latest.png", "Year-over-year price change by commodity — latest month", "Change from the same month a year earlier (%)", "Commodity (sorted)")
    findings["fig_yoy_latest.png"] = (f"The chart compares median year-over-year changes for {yoy['month'].max()} across {len(latest_yoy)} commodities; "
        f"{latest_yoy.idxmax()} has the highest change at {latest_yoy.max():.1f}%." if len(latest_yoy) else "No month has a valid observation from twelve months earlier, so year-over-year change is unavailable in this snapshot.")

    # Common figure 1: missing share, with corresponding raw and cleaned fields side-by-side.
    raw_fields = {"date": "date", "price": "price", "series_name": "series_name", "unit": "unit", "currency": "currency"}
    clean_fields = {"date": "date", "price": "price_std", "series_name": "commodity", "unit": "std_unit"}
    miss = {}
    for name, col in raw_fields.items():
        miss[f"Raw · {name}"] = float(raw_df[col].isna().mean() * 100) if col in raw_df else 0.0
    for name, col in clean_fields.items():
        if col in clean_df:
            miss[f"Clean · {name}"] = float(clean_df[col].isna().mean() * 100)
    miss_series = pd.Series(miss).sort_values()
    ax = miss_series.plot.barh(figsize=(9, 5))
    _save(ax, out / "fig_missing.png", "Share of missing values before and after cleaning", "Missing values (%)", "Field and stage")
    highest = miss_series.idxmax() if len(miss_series) else "none"
    findings["fig_missing.png"] = f"Missingness is shown for equivalent source and cleaned fields; the highest displayed share is {miss_series.max():.1f}% for {highest}. Cleaned prices retain missing values only where the source policy allows them."

    # Common figure 2: numeric distribution before/after cleaning for one commodity.
    if flour.empty:
        numeric_sample = sample
        numeric_label = label
    else:
        numeric_sample = flour
        numeric_label = "Wheat flour"
    numeric = pd.DataFrame({
        "Before cleaning": pd.to_numeric(numeric_sample["price"], errors="coerce"),
        "After cleaning / standard unit": pd.to_numeric(numeric_sample["price_std"], errors="coerce"),
    })
    ax = numeric.plot.box(figsize=(8, 5), grid=True)
    _save(ax, out / "fig_numeric_before_after.png", f"Numeric price distribution before and after cleaning — {numeric_label}", "Processing stage", "Price (EGP; source and standard units noted)")
    findings["fig_numeric_before_after.png"] = f"For {numeric_label}, the box plot compares source prices with retained standardized prices across {len(numeric_sample)} matched rows. Cleaning keeps extreme observations flagged rather than silently deleting them."

    # Common figure 3: classify the price rows by governorate-merge result.
    gov = merged_df["governorate"].astype("string").str.strip()
    classes = pd.Series({
        "Matched governorate": int((gov.notna() & gov.ne("") & gov.str.casefold().ne("national")).sum()),
        "National series": int(gov.str.casefold().eq("national").sum()),
        "Unmatched": int((gov.isna() | gov.eq("")).sum()),
    }).sort_values(ascending=False)
    ax = classes.plot.bar(figsize=(8, 5))
    _save(ax, out / "fig_merge_matches.png", "Price rows by governorate match result", "Match outcome", "Rows")
    findings["fig_merge_matches.png"] = f"Of {len(merged_df)} merged price rows, {classes.get('Matched governorate', 0)} match a governorate, {classes.get('National series', 0)} remain national, and {classes.get('Unmatched', 0)} have no match."

    log.info("saved %d figures to %s", len(findings), out)
    return findings


def save_visualization_notes(findings: dict[str, str], path: str | Path) -> None:
    lines = ["# Visualization notes", ""]
    for filename, finding in findings.items():
        lines.extend([f"## {filename}", "", finding, ""])
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(lines), encoding="utf-8")
