# Monthly refresh and retry plan

This is a plan, not an installed Windows task. Run on day 1 of each month at
09:00 Africa/Cairo after reviewing and registering new source snapshots.

In Windows Task Scheduler, create a monthly task:

- Program: the absolute path to your project virtual environment's `python.exe`.
- Arguments: `-m src.pipeline`.
- Start in: `D:\github\Projects_sem7\wrangling` (update if the checkout moves).
- Trigger: monthly, day 1, 09:00; use the machine's Africa/Cairo time zone.
- Settings: restart after failure every 15 minutes, at most 3 attempts; do not
  start another instance while a run is active. Enable running a missed task
  when the machine next becomes available.

The offline task first verifies the raw manifest, then rebuilds from the cached
snapshots without downloads or notebooks. A monthly run does not itself fetch
new prices. To refresh sources, use the existing Member 1 download and Member 2
ethical cache procedures, review the new dated files and manifest, then run the
command. Raw files are never edited or overwritten by this runner.

Every failed run returns exit code 1 and writes UTC details to
`logs/pipeline.log`. Validation failure prevents replacement of the published
dataset and README. After the retry limit, inspect the log, fix the cause, and
rerun; do not bypass a failed hash or validation check. The last successful
publication remains available until a successful new publication.
