# Apply the Member 3 implementation

This package is laid out as the contents of the repository's `wrangling/` directory.

1. Extract the package.
2. Copy its `src/` files into `Projects_sem7/wrangling/src/`.
3. Replace `config.yaml`, `README.md`, and `requirements.txt` in `Projects_sem7/wrangling/`.
4. Copy `schedule.md` and `data/final/data_dictionary.csv` into the matching `wrangling/` paths.
5. From `wrangling/`, install requirements and run `python -m src.pipeline`.

The Member 3 pipeline reads `data/interim/merged.csv` and performs transformation, validation, plotting and publishing. It does not execute or import notebooks. The current `personal_twist` is temporarily set to the Rice commodity as a trial; replace it with the instructor's assigned value before submission. The full project one-command requirement still needs Members 1 and 2 to expose their upstream notebook stages as callable modules.
