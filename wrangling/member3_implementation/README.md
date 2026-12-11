# Original Member 3 draft package (superseded)

The maintained implementation is now integrated into the repository's root
`src/`, `config.yaml`, `README.md` and `schedule.md`. Run `python -m src.pipeline`
from the root `wrangling/` directory. This folder preserves the earlier draft;
do not apply its old configuration or pipeline over the integrated version.

# Egyptian Food Price Monitor — data wrangling

## 1. Question

The dataset summarizes monthly prices for food commodities reported in Egypt and compares them with annual inflation and the EGP/US$ exchange rate. It is intended to help families and NGOs spot changes in reported prices.

## 2. Sources

The project uses saved FAO FPMA price snapshots, World Bank indicator API pages and the cached governorate table. See [`reports/source_evaluation.md`](reports/source_evaluation.md) for the source scoring, limitations and fallback notes.

## 3. How to run

From this directory, install the pinned packages:

```bash
pip install -r requirements.txt
python -m src.pipeline
```

Run Member 1 and Member 2 first to create `data/interim/merged.csv`, then run the Member 3 pipeline. Member 3 reads that saved input and creates the monthly table, validation report, figures, final dataset and data dictionary. The Member 3 pipeline does not run or import notebooks. To refresh the merged file with the current notebook setup, run Member 1, then Member 2, then Member 1 again. The team needs to expose those upstream stages as callable modules before the whole project can meet the plan's one-command requirement.

To rerun only the transformation after changing the aggregation function:

```bash
python -m src.pipeline --stage transform --aggregation mean
```

The default aggregation is the median. The current personal twist is a temporary `Rice` filter for trial runs; replace it with the instructor's assigned value before submission.

## 4. Row counts

The pipeline writes current row counts and reconciliation details in `reports/validation_report.md`. Member 1 and Member 2 source counts are documented in `reports/row_counts_member1.md` and `reports/row_counts_member2.md`.

## 5. Key cleaning decisions

Member 2's cleaning choices and missing-value policy are recorded in `reports/readme_member2.md` and `reports/missing_value_policy.md`. Cleaning changes and rejected rows are retained in `reports/cleaning_changelog.csv` and `data/rejected/`.

## 6. Figures

Each pipeline figure is saved under `reports/figures/`. Its data-derived finding is written in [`reports/visualization_notes.md`](reports/visualization_notes.md). The six figures are: wheat flour and rice prices over time, before/after unit conversion, latest year-over-year change, missing values before/after cleaning, price distribution before/after cleaning, and governorate merge outcomes.

## 7. Limitations

- The dataset only includes the markets, commodities and months present in the saved FAO snapshot. Missing months stay missing and appear as gaps in time plots.
- Inflation and exchange rates are annual indicators repeated across months in the same year. Recent unpublished World Bank values remain missing.
- Governorate attribution depends on the reviewed market-name mapping. National averages are labelled `national`.
- A monthly median or mean describes reported observations; it does not explain why prices changed or measure every household's actual spending.

## 8. Team roles

| Member | Owned work | Main files |
|---|---|---|
| Member 1 | Raw files, profiling, World Bank API and integration | `member1_wrangling.ipynb`, `data/interim/merged.csv` |
| Member 2 | Governorate scraping, text features, cleaning and rejected rows | `member2_wrangling.ipynb`, `src/clean.py`, `src/scrape.py`, `src/text_features.py` |
| Member 3 | Dates, monthly transformation, validation, figures and publishing | `src/transform.py`, `src/validate.py`, `src/plot_utils.py`, `src/pipeline.py` |

The generated README includes the latest validation status and row counts.
