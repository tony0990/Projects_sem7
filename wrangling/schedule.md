# Monthly refresh and retry plan

The refresh runs automatically with GitHub Actions:
[`.github/workflows/wrangling-monthly-refresh.yml`](../.github/workflows/wrangling-monthly-refresh.yml).
Its last result is shown by the badge at the top of `README.md`.

## When

- **Day 5 of every month at 06:00 UTC** (08:00 Cairo time, 09:00 in Cairo summer time). FAO has
  published the previous month's prices by then.
- **On demand:** Actions tab → *Monthly data refresh* → *Run workflow*.
- Only one refresh runs at a time; a second start waits for the first to finish.

## What one run does

1. Installs the pinned `requirements.txt` on a clean Ubuntu machine with Python 3.10.
2. `python -m src.pipeline --stage download`: downloads the FAO catalog, the 16 Egypt price series and
   every World Bank page into **new dated raw files** and adds them to `data/raw/MANIFEST.csv` with
   their SHA-256. Older snapshots are never edited or overwritten. Wikipedia is not downloaded again:
   the governorate list rarely changes, and the cached page is reused (ethical scraping).
3. Moves `transformation.date_end` in `config.yaml` to the last day of the previous month, so the
   newly published month enters the dataset.
4. `python -m src.pipeline`: hash check of every raw file, cleaning, joins, transformation, the
   19 validation checks, figures and publishing. The pipeline reads the newest snapshot.
5. `python -m pytest`: the tests. They are pinned to the December 2026 reference snapshot, so they
   check the code, while the validation checks in step 4 check the new data.
6. Commits `config.yaml`, `data/`, `reports/`, `logs/` and `README.md` as
   *"Monthly data refresh YYYY-MM"* and pushes it, **only if every step passed**.

## Retries and failures

- Every HTTP request has a 30 s timeout and up to 4 tries, waiting 2, 4 and 8 s between them
  (`http` in `config.yaml`), with a 1 s pause between requests to the same site.
- If any step still fails (a source is down, a hash differs, a validation check fails, a test fails),
  **nothing is committed**: the last published dataset and README stay as they were. The workflow
  opens an issue named *"Monthly data refresh failed"* with a link to the failed run (or comments on
  the open one).
- To recover: read the failed step's log on the Actions tab, fix the cause, then run the workflow
  again by hand. Never bypass a failed hash or validation check.
- If a source stops working for good, follow the backup plan in `reports/source_evaluation.md`.

## Running it on your own computer instead

From `wrangling/`, with internet access:

```bash
python -m src.pipeline --stage download
python -m src.pipeline
python -m pytest
```

Then set `transformation.date_end` in `config.yaml` to the last complete month before the second
command if the new month should be published.
