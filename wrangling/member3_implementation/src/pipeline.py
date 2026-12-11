"""Member 3's offline transformation, validation, figures and publishing pipeline.

Run from the wrangling directory with ``python -m src.pipeline`` after Members 1
and 2 have produced the agreed ``data/interim/merged.csv`` input. This module
does not execute or import team notebooks.
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import pandas as pd
import yaml

from src.logging_setup import configure_logging
from src.plot_utils import build_figures, save_visualization_notes
from src.transform import FINAL_COLUMNS, transform
from src.validate import save_report, validate

ROOT = Path(__file__).resolve().parents[1]
log = logging.getLogger("pipeline")


def load_config() -> dict:
    with (ROOT / "config.yaml").open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def resolve_paths(cfg: dict) -> dict[str, Path]:
    return {name: (ROOT / value).resolve() for name, value in cfg["paths"].items()}


def _read_csv(path: Path, required: bool = True) -> pd.DataFrame:
    if not path.exists():
        if required:
            raise FileNotFoundError(f"required pipeline input is missing: {path}")
        return pd.DataFrame()
    return pd.read_csv(path, dtype={"row_id": "string", "date": "string"})


def run_transform(cfg: dict, paths: dict[str, Path]) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    merged = _read_csv(paths["interim"] / "merged.csv")
    monthly, invalid = transform(
        merged,
        cfg,
        paths["rejected"] / "rejected_invalid_dates.csv",
    )
    paths["final"].mkdir(parents=True, exist_ok=True)
    target = paths["final"] / "food_prices_monthly.csv"
    monthly.to_csv(target, index=False)
    log.info("wrote %d monthly rows to %s", len(monthly), target)
    return monthly, merged, invalid


def run_validation(cfg: dict, paths: dict[str, Path], monthly: pd.DataFrame, merged: pd.DataFrame, invalid: pd.DataFrame) -> pd.DataFrame:
    raw = _read_csv(paths["interim"] / "fao_prices.csv", required=False)
    clean = _read_csv(paths["interim"] / "prices_clean.csv", required=False)
    report = validate(monthly, merged, cfg, invalid, raw_df=raw if not raw.empty else None,
                       clean_df=clean if not clean.empty else None, rejected_dir=paths["rejected"])
    save_report(report, paths["reports"] / "validation_report.csv")
    return report


def run_figures(paths: dict[str, Path], monthly: pd.DataFrame, merged: pd.DataFrame) -> dict[str, str]:
    raw = _read_csv(paths["interim"] / "fao_prices.csv")
    clean = _read_csv(paths["interim"] / "prices_clean.csv")
    findings = build_figures(monthly, merged, raw, clean, paths["figures"])
    save_visualization_notes(findings, paths["reports"] / "visualization_notes.md")
    return findings


def publish_readme(cfg: dict, paths: dict[str, Path], monthly: pd.DataFrame, report: pd.DataFrame, findings: dict[str, str]) -> None:
    raw_path = paths["interim"] / "fao_prices.csv"
    merged_path = paths["interim"] / "merged.csv"
    clean_path = paths["interim"] / "prices_clean.csv"
    raw_rows = len(_read_csv(raw_path, required=False))
    merged_rows = len(_read_csv(merged_path, required=False))
    clean_rows = len(_read_csv(clean_path, required=False))
    rejected_rows = 0
    for file in paths["rejected"].glob("rejected_*.csv"):
        rejected_rows += len(_read_csv(file, required=False))
    passed = int(report["passed"].sum()) if len(report) else 0
    figure_lines = []
    for filename, finding in findings.items():
        figure_lines.extend([f"### `{filename}`", "", f"![{filename}](reports/figures/{filename})", "", finding, ""])
    team2 = paths["reports"] / "readme_member2.md"
    section5 = team2.read_text(encoding="utf-8") if team2.exists() else "Key cleaning decisions are documented in `reports/missing_value_policy.md` and `reports/cleaning_changelog.csv`."
    if "## 5." in section5:
        section5 = section5[section5.index("## 5."):]
    else:
        section5 = "## 5. Key cleaning decisions\n\n" + section5
    twist = cfg.get("personal_twist", {}) or {}
    twist_summary = f"`{twist.get('type')}: {twist.get('value')}`"
    if twist.get("type") == "commodity" and str(twist.get("value", "")).casefold() == "rice":
        twist_summary += " (temporary trial value; replace with the instructor's assignment before submission)"
    text = f"""# Egyptian Food Price Monitor — data wrangling

## 1. Question

This dataset summarizes monthly Egyptian food prices and compares them with annual inflation and the EGP/US$ exchange rate. It helps families and NGOs spot price changes in staple and other tracked food categories.

## 2. Sources

See [`reports/source_evaluation.md`](reports/source_evaluation.md) for the source scoring, limitations and fallback notes. The inputs are the saved FAO price snapshots, World Bank indicator pages and the cached governorate table.

## 3. How to run

Install the pinned packages with `pip install -r requirements.txt`, then run from this directory:

```bash
python -m src.pipeline
```

Run the Member 1 and Member 2 stages first to refresh `data/interim/merged.csv`, then run this Member 3 pipeline. It reads the saved merged input, creates the monthly table, validation report and six figures, and publishes the final CSV and data dictionary. This command does not execute notebooks or download data. To rerun only the transformation after changing the aggregation setting, use `python -m src.pipeline --stage transform --aggregation mean`.

## 4. Row counts

| Stage | Rows |
|---|---:|
| FAO interim input | {raw_rows} |
| Clean prices | {clean_rows} |
| Merged with governorate and World Bank indicators | {merged_rows} |
| Rejected rows across cleaning and date parsing | {rejected_rows} |
| Final monthly dataset | {len(monthly)} |

The monthly dataset can combine multiple observations into one group. Row-level cleaning reconciliation is reported in `reports/row_counts_member2.md`; transformation rejects are written to `data/rejected/rejected_invalid_dates.csv`.

{section5}

## 6. Figures

""" + "\n".join(figure_lines) + f"""
## 7. Limitations

- Monthly prices are available only for series published in the saved FAO snapshot; absent months are kept as gaps.
- Inflation and exchange rates are annual World Bank indicators, so the same yearly value accompanies each monthly observation in that year. Unpublished recent-year values remain missing.
- Governorate matches depend on the reviewed market-name mapping. National averages remain labelled `national`.
- A median or mean describes the available reported prices; it does not explain why prices changed or represent every household's actual spending.
- Personal twist used for this run: {twist_summary}.

## 8. Team roles

| Member | Owned work | Main files |
|---|---|---|
| Member 1 | Raw files, source profiling, World Bank API and integration | `member1_wrangling.ipynb`, `data/interim/merged.csv` |
| Member 2 | Governorate scraping, text features, cleaning and rejected rows | `member2_wrangling.ipynb`, `src/clean.py`, `src/scrape.py`, `src/text_features.py` |
| Member 3 | Dates, monthly transformation, validation, figures and publishing | `src/transform.py`, `src/validate.py`, `src/plot_utils.py`, `src/pipeline.py` |

Validation status: **{passed}/{len(report)} checks passed**. Full details are in `reports/validation_report.md`.
"""
    (ROOT / "README.md").write_text(text, encoding="utf-8")


def publish_dictionary(path: Path) -> None:
    rows = [
        ("month", "string", "YYYY-MM, UTC month", "Calendar month of source observation", "FAO price date"),
        ("commodity", "string", "—", "Food commodity name", "FAO series name"),
        ("price_type", "string", "—", "Retail or wholesale series; kept separate", "FAO series name"),
        ("market", "string", "—", "Market label from the source", "FAO series name"),
        ("governorate", "string", "—", "Matched governorate or national", "Member 2 governorate mapping"),
        ("median_price", "float", "EGP per standard unit", "Monthly median or configured mean of standardized prices", "FAO FPMA"),
        ("yoy_pct", "float", "%", "Change from the same series 12 calendar months earlier", "FAO FPMA; calculated"),
        ("inflation_pct", "float", "% per year", "World Bank annual consumer-price inflation", "World Bank FP.CPI.TOTL.ZG"),
        ("usd_egp", "float", "EGP per US$", "World Bank annual official exchange rate", "World Bank PA.NUS.FCRF"),
    ]
    pd.DataFrame(rows, columns=["column", "type", "unit", "meaning", "source"]).to_csv(path, index=False)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the Egyptian Food Price Monitor offline pipeline")
    parser.add_argument("--stage", choices=["all", "transform", "validate", "figures", "publish"], default="all")
    parser.add_argument("--aggregation", choices=["median", "mean"], help="Override transformation.aggregation for this run")
    args = parser.parse_args(argv)

    cfg = load_config()
    paths = resolve_paths(cfg)
    configure_logging(paths["logs"] / "pipeline.log", cfg.get("logging", {}).get("level", "INFO"))
    if args.aggregation:
        cfg.setdefault("transformation", {})["aggregation"] = args.aggregation
    log.info("pipeline start: stage=%s aggregation=%s", args.stage, cfg["transformation"]["aggregation"])

    monthly, merged, invalid = run_transform(cfg, paths)
    if args.stage in {"all", "validate", "figures", "publish"}:
        report = run_validation(cfg, paths, monthly, merged, invalid)
    else:
        report_path = paths["reports"] / "validation_report.csv"
        report = _read_csv(report_path, required=False)
    findings = {}
    if args.stage in {"all", "figures", "publish"}:
        findings = run_figures(paths, monthly, merged)
    elif args.stage == "publish":
        findings = {}
    if args.stage in {"all", "publish"}:
        publish_dictionary(paths["final"] / "data_dictionary.csv")
        publish_readme(cfg, paths, monthly, report, findings)
        schedule = """# Monthly refresh schedule

Run on the first day of each month after the new source snapshots have been reviewed:

```text
Task Scheduler: monthly, day 1, run `python -m src.pipeline` from the wrangling directory
```

The pipeline uses saved raw snapshots and runs offline. If a stage fails, keep its log in `logs/pipeline.log`, fix the underlying issue, and rerun the complete command; the raw hash check runs before ingestion. Do not turn on downloads or scraping as part of an automatic refresh without reviewing the source and updating the manifest.
"""
        (ROOT / "schedule.md").write_text(schedule, encoding="utf-8")
        log.info("published README, schedule and data dictionary")

    failures = int((~report["passed"].astype(bool)).sum()) if len(report) and "passed" in report else 0
    log.info("pipeline finished with %d failed validation checks", failures)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
