# Source evaluation (M1-01, M1-16)

Stage 1 — **Discovery**: compare the reliability, readability, cleanliness and longevity of the three sources and record why each was chosen.

Scores are 1 (poor) to 5 (excellent).

| Source | Type | Reliability | Readability | Cleanliness | Longevity | Owner |
|---|---|---|---|---|---|---|
| FAO FPMA Egypt domestic price series | Public JSON API behind the FPMA tool | 5 | 3 | 3 | 4 | Member 1 (read), Member 2 (clean) |
| World Bank indicators API (inflation, exchange rate) | Public REST API (v2), paged JSON | 5 | 4 | 4 | 5 | Member 1 |
| Wikipedia "Subdivisions of Egypt" governorates table | Scraped HTML page (cached) | 3 | 3 | 2 | 4 | Member 2 |

## FAO FPMA — Egypt domestic prices

- **What it holds:** monthly retail prices for Egypt staples (wheat flour, wheat, rice packaged/unpackaged, sugar, cottonseed oil, plus vegetables, meat, milk, eggs). One series per market × commodity × price type.
- **Reliability (5):** published by FAO's Global Information and Early Warning System (GIEWS); every series carries the name of the original collector in its `source_name` field.
- **Readability (3):** the API is not documented; the series catalog is global (≈4,800 series, the country filter in the URL is ignored), so we filter Egypt ourselves. Prices are nested under `datapoints` in a second endpoint, one call per series.
- **Cleanliness (3):** different units per series (`Kg`, `Liter`, `1 unit`), series start and end at different dates, missing months inside series, two series stopped in 2022.
- **Longevity (4):** FPMA has run since 2009; the API path changed once already (`/v4/price_module/` now redirects to `/v4/global/price_module/`), so we follow redirects.
- **Why chosen:** it is the source named in the brief and the reference for staple food prices in Egypt.

### Source switch: the FPMA "file export" cannot be fetched by code

The brief describes the FPMA data as "exported as a file" with description rows above the header. We checked the FPMA tool: its *Export* button builds the CSV/XLSX **inside the browser** from table data it already loaded (the tool's JavaScript calls a client-side CSV/XLSX writer). There is no public file URL to download, so the export cannot be fetched by code as the grading rule requires ("All 3 sources fetched by code from their public links").

Decision: we fetch the **same data from the public JSON API that the tool itself calls** (catalog + one price call per Egypt series) and save every response untouched in `data/raw/`. The defects the brief lists are still there (one series per market/commodity/price type, different units, missing months), except the description rows above the header, which only exist in the browser-made file. FAOSTAT consumer price indices were **not** added: the 16 Egypt series already cover the five staples except bread.

Note on coverage: all 16 Egypt series in FPMA are `National Average` retail series. There are no city markets, so the market → governorate merge gives "national" for every row (see the integration report).

## World Bank indicators API

- **What it holds:** yearly Egypt inflation (`FP.CPI.TOTL.ZG`, annual %) and official exchange rate (`PA.NUS.FCRF`, EGP per US$).
- **Reliability (5):** World Development Indicators, compiled from IMF and national statistics.
- **Readability (4):** documented v2 API; answers are `[metadata, records]` with the value nested inside each record; results split over pages (`page`, `pages`, `per_page`, `total`).
- **Cleanliness (4):** empty values (`null`) are possible for recent years; the current year (2026) is not published yet, so the newest FAO prices cannot get a yearly value.
- **Longevity (5):** the v2 API has been stable for over a decade.
- **Why chosen:** the brief names it; it is the standard free source for yearly macro indicators and has no login.

## Wikipedia "Subdivisions of Egypt"

- **What it holds:** the list of 27 governorates with population.
- **Reliability (3):** community-edited, but the figures cite CAPMAS.
- **Readability (3):** an HTML table; needs a polite cached scraper.
- **Cleanliness (2):** footnote markers, populations written with commas, governorate names spelled differently from FAO market names.
- **Longevity (4):** the page has existed for many years; the table layout may change, so the cached snapshot is what the pipeline reads.
- **Why chosen:** the brief names it; it gives the governorate list that markets are matched against.

## Dead-source plan (M1-16)

If a source stops working, we switch to an equivalent source with the same kinds of defects, document the switch here, and register the new raw files in `data/raw/MANIFEST.csv`.

| If this stops working | Switch to | Same kinds of defects |
|---|---|---|
| FAO FPMA API | WFP VAM Egypt food prices on HDX: `https://data.humdata.org/dataset/wfp-food-prices-for-egypt` (CSV download) | one series per market × commodity × price type, different units, missing months |
| World Bank indicators API | World Bank bulk CSV download of the same indicators (`https://api.worldbank.org/v2/en/indicator/FP.CPI.TOTL.ZG?downloadformat=csv`), which has description rows above the header | nested/wide layout, empty recent years |
| Wikipedia page (Member 2) | CAPMAS governorate population tables | different spellings, numbers with commas |

The pipeline never needs the live sources at the defense: it runs from the saved raw files, after the hash check.
