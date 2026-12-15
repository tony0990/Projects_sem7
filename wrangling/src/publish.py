"""Assemble the team README while keeping the owners' original evidence files."""
from pathlib import Path

import pandas as pd

from src.transform import FINAL_COLUMNS


def publish(root, paths, cfg, monthly, report, findings, raw, clean, wb, gov, lineage, exclusions):
    final = paths['final']
    final.mkdir(parents=True, exist_ok=True)
    for name, frame in [('food_prices_monthly.csv', monthly[FINAL_COLUMNS]),
                        ('food_prices_monthly_lineage.csv', lineage)]:
        temp = final / (name + '.tmp')
        frame.to_csv(temp, index=False)
        temp.replace(final / name)
    dictionary = [
        ('month', 'string', 'YYYY-MM (UTC)', 'Calendar month of source observation', 'FAO price date'),
        ('commodity', 'string', 'not applicable', 'Source commodity within selected Rice category', 'FAO catalog'),
        ('price_type', 'string', 'not applicable', 'Retail and wholesale kept separate', 'FAO catalog'),
        ('market', 'string', 'not applicable', 'Source market label', 'FAO catalog'),
        ('governorate', 'string', 'not applicable', 'Matched governorate or national', 'Wikipedia and market mapping'),
        ('median_price', 'float', '; '.join(sorted({cfg['commodity_standard_units'][c] for c in monthly['commodity']})), f'Monthly {cfg["transformation"]["aggregation"]}; column name retained for agreed schema', 'FAO standardized prices'),
        ('yoy_pct', 'float', '%', 'Change from exactly twelve calendar months earlier; absent comparison is missing', 'Monthly prices, calculated'),
        ('inflation_pct', 'float', '% per year', 'Annual inflation; repeated within the year', 'World Bank FP.CPI.TOTL.ZG'),
        ('usd_egp', 'float', 'EGP per USD', 'Annual official exchange rate; repeated within the year', 'World Bank PA.NUS.FCRF'),
    ]
    pd.DataFrame(dictionary, columns=['column', 'type', 'unit', 'meaning', 'source']).to_csv(final / 'data_dictionary.csv', index=False)
    figure_cells = [f'<td><img src="reports/figures/{name}" width="330" alt="{name}"><br>{finding}</td>' for name, finding in findings.items()]
    figure_text = '<table>\n' + '\n'.join('<tr>' + ''.join(figure_cells[i:i+2]) + '</tr>' for i in range(0, len(figure_cells), 2)) + '\n</table>'
    rows = f'''| Source / stage | Raw records | Clean rows | Rejected | Published role |
|---|---:|---:|---:|---|
| FAO prices | {len(raw)} | {len(clean)} | {len(raw)-len(clean)} | Observations aggregated below |
| World Bank | {len(wb)*2} | {len(wb)} annual rows | 0 | Two annual indicators joined by year |
| Wikipedia | {len(gov)} governorates | {len(gov)} | 0 | Market reference; national stays national |
| Monthly Rice output | — | {len(monthly)} | — | {len(lineage)} contributing price observations |
| Transformation scope exclusions | — | {len(exclusions)} | — | Outside date window or Rice category; saved separately |'''
    text = f'''# Egyptian Food Price Monitor — data wrangling

[![Monthly data refresh](https://github.com/tony0990/Projects_sem7/actions/workflows/wrangling-monthly-refresh.yml/badge.svg)](https://github.com/tony0990/Projects_sem7/actions/workflows/wrangling-monthly-refresh.yml)

## 1. Question

How do monthly Egyptian food prices change relative to annual inflation and the EGP/USD exchange rate?
The published dataset selects **Rice**, including packaged and unpackaged rice; context figures retain wheat flour and other commodities.

## 2. Sources

| Source | Contents | Defects / acquisition |
|---|---|---|
| FAO FPMA | 16 monthly Egyptian price series | Different units, missing months; saved public API snapshots |
| World Bank | Annual inflation and EGP/USD, 2010–2025 | Paginated, nested values, unavailable recent year; cached API pages |
| Wikipedia | 27 governorates and population | Footnotes, commas, spelling variants; Member 2's ethical cached scraper |

Reliability, cleanliness and fallback decisions: [`reports/source_evaluation.md`](reports/source_evaluation.md). Original detailed source and row-count descriptions: [`reports/readme_member1_original.md`](reports/readme_member1_original.md).

## 3. How to run

Python 3.10+; install with `python -m pip install -r requirements.txt`. No API keys are needed for the offline pipeline. From `wrangling/` run:

```bash
python -m src.pipeline
```

The command checks every raw hash, reads the saved FAO/World Bank/Wikipedia snapshots, calls Member 2's unchanged cleaning code, integrates, transforms, validates, generates six figures and publishes. No notebook or network connection is required; [`revision/project_workflow.ipynb`](revision/project_workflow.ipynb) walks through every stage with its code, outputs and the defense answers (also as [Markdown](revision/project_workflow.md) and [PDF](revision/project_workflow.pdf)). Original Member 1 and Member 2 files remain in place; regenerated upstream outputs are isolated in `data/interim/pipeline/` and `reports/pipeline/`.

For Q4: `python -m src.pipeline --stage transform --aggregation mean` reruns transformation from saved merged data without publishing. `--stage validate`, `figures` and `publish` then use those saved settings; run the full command to restore median. Upstream stages `hash`, `ingest`, `clean` and `integrate` can also run separately.

Downloads are never run by the default command. With internet access, `python -m src.pipeline --stage download` fetches new dated FAO and World Bank snapshots (timeouts, retries, every API page) and registers them in `data/raw/MANIFEST.csv`; Wikipedia is fetched once by `python -m src.scrape`. For the examiner's 10-record sample, `python -m src.pipeline --sample 10` runs only the download step into `data/raw/sample/`, which the pipeline never reads.

**Automatic monthly refresh.** The GitHub Actions workflow [`.github/workflows/wrangling-monthly-refresh.yml`](../.github/workflows/wrangling-monthly-refresh.yml) runs on day 5 of every month (and on demand from the Actions tab): it downloads new FAO and World Bank snapshots, moves the date window to the last complete month, runs this pipeline and the tests, and commits the new snapshot only if every hash and validation check passed. A failed run commits nothing and opens an issue. The badge at the top shows the last result; details in [`schedule.md`](schedule.md).

## 4. Row counts

{rows}

Raw FAO identities = cleaned identities + cleaning rejected identities. Cleaned identities = selected contributing identities + scope exclusions + invalid-date rejects. Monthly aggregation may combine observations, so final rows are reconciled through `data/final/food_prices_monthly_lineage.csv`, not an assumed one-to-one count. See `reports/validation_report.md` and `reports/pipeline/merge_counts.csv`. Current validation: **{int(report.passed.sum())}/{len(report)} passed**.

## 5. Key cleaning decisions

Member 2's full explanation is preserved in [`reports/readme_member2.md`](reports/readme_member2.md).

1. Reject empty/non-positive prices with a reason; filling them would invent observations.
2. Keep missing months as gaps; do not interpolate.
3. Include price type in keys so retail and wholesale never mix.
4. Use one configured unit per commodity; kg, litre and unit cannot be converted without evidence.
5. Deduplicate by market, commodity, price type and date; keep the lowest row ID and retain rejected duplicates.
6. Flag IQR extremes (factor 1.5) without deleting them; a high price is not automatically an error.
7. Fuzzy scores at least 0.9 accept automatically; 0.75–0.9 require human review to avoid false locations.
8. Keep national averages national; do not assign an invented governorate.

## 6. Figures

All six figures below are generated by the command with pandas plotting. Full-size images and findings are also in `reports/visualization_notes.md`. The original team figures are preserved under their existing names.

{figure_text}

## 7. Limitations

- Saved data cover only source series and observed months. Gaps stay missing; no prices are invented. All current market series are national averages.
- Annual World Bank values repeat within a year. 2026 values are unavailable in this snapshot and remain missing; this is checked against the saved reference.
- Rice is the user-selected category, mapped explicitly in `config.yaml` to packaged and unpackaged rice. This setting is not presented as independent evidence of instructor approval.
- The current source has one observation per monthly series, so switching median to mean changes no actual rows; synthetic tests demonstrate when they differ.
- Prices per kg, litre and unit remain distinct; this dataset cannot infer household budgets, causes of price changes or local governorate prices.
- Only public saved source data are processed; the offline command performs no login or live scraping. The monthly refresh and retry procedure is in `schedule.md`.

## 8. Team roles

| Member | Responsibilities | Files |
|---|---|---|
| 1 | Files, profiling, World Bank API, integration | `member1_wrangling.ipynb`; original reports retained; callable equivalents in `src/hash_check.py`, `ingest_files.py`, `ingest_api.py`, `integrate.py` |
| 2 | Cached scraping, text, cleaning, unit conversions, rejected records | `member2_wrangling.ipynb`, unchanged `src/scrape.py`, `src/text_features.py`, `src/clean.py`, original tests and reports |
| 3 | Config, shared UTC logs, dates, monthly transformation, validation, figures, orchestration, publishing | `src/transform.py`, `src/validate.py`, `src/plot_utils.py`, `src/pipeline.py`, `src/publish.py`, `src/logging_setup.py` |

Member 3 defense questions are Q4 (median/mean) and Q6 (monthly chart and gaps). A final row joins to its contributing raw records through the lineage CSV, including raw filename, source ID and per-row cleaning audit reference. The original Member 1 README is retained in `reports/readme_member1_original.md`.
'''
    (root / 'README.md').write_text(text, encoding='utf-8')
