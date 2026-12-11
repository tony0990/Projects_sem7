# Member 3 integration notes

The maintained runner is `python -m src.pipeline` from `wrangling/`. The earlier
`member3_implementation/` package is retained as a superseded draft. No existing
Member 1/2 notebook, source module, test, raw file, intermediate table, report or
figure was replaced. The original root README is copied to
`reports/readme_member1_original.md`; the root README now assembles all roles.

## Reproducing the pipeline

Install `requirements.txt` in a Python 3.10+ virtual environment and run the
command. The offline adapters expose Member 1's original cache-reading and join
contracts, and call Member 2's existing `parse_governorates()` and `clean()`.
They never execute notebooks. Regenerated upstream files are isolated under
`data/interim/pipeline/`, allowing direct comparison to the original interim
files. Reports for that run are under `reports/pipeline/`.

The published Rice category means exactly `Rice (packaged)` and
`Rice (unpackaged)`, as listed in config. The all-commodity monthly table is
`data/interim/monthly.csv` (context figures); the selected candidate is
`data/interim/monthly_selected.csv`. Publication occurs only after successful
validation. `--stage transform --aggregation mean` writes candidates only;
subsequent validation/figures/publication read the saved run settings. Rebuild
figures after any change before publishing. A failed validation never replaces
the last successful published dataset.

## Trace three final rows

1. Select a final row's month, commodity, price type, market and governorate.
2. Select that key in `data/final/food_prices_monthly_lineage.csv` to obtain every
   contributing row ID, raw filename, source ID, date and standardized price.
3. Find the source ID inside that raw JSON file's `datapoints`. Its hash is in
   the untouched manifest and is checked before ingestion.
4. Join row ID to `data/interim/pipeline/row_cleaning_audit.csv`. It records the
   steps evaluated, rejection/retention outcome, whether the numeric price
   changed and whether an extreme was flagged. Detailed aggregate rules and
   examples are in `reports/pipeline/cleaning_changelog.csv`.

Raw = clean + cleaning rejects is checked using disjoint row-ID sets. Selected
contributors + scope exclusions + invalid-date rejects = merged input is
checked separately, so the Rice filter is never silently mistaken for data loss.

## Defense

- **Q4:** median resists an extreme observation; mean uses every magnitude.
  Actual snapshot groups have one observation each, so neither price nor YoY
  changes. The test example `[10,20,90]` produces median 20 and mean 40, and
  changes the following year's YoY accordingly.
- **Q6:** the line plot uses the monthly table to define one point per series
  per month, then reindexes to a complete UTC monthly calendar. Missing months
  remain NaN gaps. Context prices include wheat flour and both rice variants;
  published prices and the latest-month YoY figure use only Rice.

The schedule is documentation only; no Windows task is installed by the runner.
