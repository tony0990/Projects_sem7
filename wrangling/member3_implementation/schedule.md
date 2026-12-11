# Monthly refresh schedule

Run on the first day of each month after reviewing the source snapshots. With the current notebook setup, refresh the merged input by running Member 1, then Member 2, then Member 1 again; run the Member 3 command afterward:

```text
Task Scheduler: monthly, day 1; run `python -m src.pipeline` from the wrangling directory
```

The Member 3 pipeline works offline from the saved `merged.csv` file and does not execute notebooks. If a stage fails, keep the details in `logs/pipeline.log`, fix the issue, then rerun the Member 3 command. The current Member 1 and Member 2 notebooks are upstream steps; expose them as callable modules before configuring a true end-to-end one-command refresh. Do not enable downloads or scraping for an automatic task without reviewing the source and updating the manifest.
