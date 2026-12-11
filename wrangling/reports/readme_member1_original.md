# Egyptian Food Price Monitor — data wrangling

Member 1's work (Roles 1 + 2: files, profiling, API and integration) is in **[`member1_wrangling.ipynb`](member1_wrangling.ipynb)**. Every section of that notebook says which of the six wrangling stages it belongs to and which plan task (M1-xx) it delivers.

Run: `pip install -r requirements.txt`, open the notebook, *Run All*. It works offline from `data/raw/` (after checking every file against `data/raw/MANIFEST.csv`). Set `DOWNLOAD = True` to fetch new dated snapshots, or `SAMPLE = 10` for the examiner's 10-record download.

Sections 1, 3, 5, 6, 7 and 8 are written by Members 2 and 3.

## 2. Sources

Full scoring (reliability, readability, cleanliness, longevity), the reasons for each choice and the dead-source plan: [`reports/source_evaluation.md`](reports/source_evaluation.md).

| Source | What it contains | Main defects | How we get it |
|---|---|---|---|
| **FAO FPMA** Egypt domestic prices | 16 monthly retail price series (national averages), 2015-01 to 2026-10: wheat flour, wheat, rice, sugar, cottonseed oil, vegetables, meat, milk, eggs | one series per market × commodity × price type; different units (`Kg`, `Liter`, `1 unit`); 47 missing months inside 13 of the 16 series; 2 series stopped in 2022 | Public JSON API behind the FPMA tool. The tool's *Export* file is built in the browser and has no download URL, so it can't be fetched by code. See the source switch note in the source evaluation. |
| **World Bank indicators API** | Egypt yearly inflation (`FP.CPI.TOTL.ZG`, %) and official exchange rate (`PA.NUS.FCRF`, EGP per US$), 2010–2025 | split over pages (2 pages per indicator at 10 per page); value nested in each record; latest year (2026) not published yet | Paged REST API with timeouts and retries; every page saved as raw JSON |
| **Wikipedia** "Subdivisions of Egypt" (Member 2) | 27 governorates with population | footnote markers; populations with commas; names spelled differently from market names | Polite cached scraper (Member 2) |

## 4. Row counts

Numbers come from the notebook ([`reports/row_counts_member1.md`](reports/row_counts_member1.md)), run on the 2026-12-07 snapshot.

| Source | Raw files | Raw rows | Interim file | Interim rows | Rejected rows | Final rows |
|---|---|---|---|---|---|---|
| FAO FPMA prices | 16 JSON (+ 1 catalog) | 1,594 datapoints | `fao_prices.csv` | 1,594 | *Member 2* | *Member 3* |
| World Bank API | 4 JSON pages | 32 records (16 years × 2 indicators) | `wb_indicators.csv` | 16 (one per year) | 0 | joined by year |
| Wikipedia governorates | *Member 2* | *Member 2* | `governorates.csv` | *Member 2* | *Member 2* | joined by market |
| Merged | — | — | `merged.csv` | 1,594 | — | — |

How they reconcile:
- Each FAO raw datapoint is one row of `fao_prices.csv` (1,594 = 1,594, asserted in the notebook).
- Each World Bank raw record is one cell of `wb_indicators.csv` (32 = 16 years × 2 indicators, asserted).
- Merging never adds or loses price rows (1,594 before and after each merge, asserted). In the main merge, 1,464 price rows match a World Bank year. The other 130 rows are from 2026, which has no World Bank value yet; they are kept with the value missing. 5 World Bank years (2010–2014) have no prices. See [`reports/integration_report.md`](reports/integration_report.md).
- Rule for the final table: **raw rows = final rows + rejected rows**. Members 2 and 3 fill in the rejected and final columns once cleaning and transformation run.
