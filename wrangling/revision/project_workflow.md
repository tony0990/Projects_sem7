> Markdown export of [`project_workflow.ipynb`](project_workflow.ipynb), with every code cell and the output it produced when run on 2026-12-15 22:40 UTC. Paths in the text are relative to the `wrangling/` folder.

# Egyptian Food Price Monitor — project workflow

**Data Wrangling · Project 1 · whole-team notebook**

This notebook walks through the **entire project** end to end, in the order of the course's six data wrangling stages: **Discovery → Integration → Cleaning → Transformation → Validation → Publishing**. For every section it says:

- which **stage** it belongs to and which **member** owns it,
- which **plan tasks** (M1-xx, M2-xx, M3-xx) and **requirements** it delivers,
- which **files** it reads and writes,
- the **code** that does the work (printed straight from `src/`, so it is always the code that really runs),
- and the **result**, run live from the saved raw data.

**The question.** Families and NGOs need a clean monthly table of staple food prices in Egypt, compared with inflation and the exchange rate, to spot price shocks early. Our published table follows the team's selected category, **Rice** (packaged and unpackaged), joined with yearly inflation and the EGP/USD rate.

### Team

| Member | Roles from the pack | Owns | Defense questions |
|---|---|---|---|
| Member 1 — Anthony Hany Hamdy | Role 1 Files & profiling + Role 2 API & integration | source evaluation, raw snapshots, manifest, hash check, FAO + World Bank ingestion, profiling, merges, integration report | Q1, Q3 |
| Member 2 — Sondos Ahmed | Role 3 Scraping & text + Role 4 Cleaning | ethical Wikipedia scraper, series-name parsing, place normalization, fuzzy matching, cleaning, rejected rows, change log | Q2, Q5 |
| Member 3 — Youstina Emad | Role 5 Dates & transformation + Role 6 Validation & publishing | config, logging, dates in UTC, monthly table, YoY, 6 figures, validation, one-command pipeline, README, final dataset | Q4, Q6 |

### The whole pipeline at a glance

| # | Stage | What happens | Owner | Code | Main output |
|---|---|---|---|---|---|
| 1 | Discovery | Score the 3 sources; profile the raw data | M1 | `reports/source_evaluation.md`, `member1_wrangling.ipynb` | `reports/data_quality_report.md` |
| 2 | Integration (getting data) | Download FAO + World Bank APIs, scrape Wikipedia once, save untouched dated raw files + manifest | M1, M2 | `src/ingest_files.py`, `src/ingest_api.py`, `src/scrape.py` | `data/raw/*`, `data/raw/MANIFEST.csv` |
| 5 | Validation (raw) | Re-hash every raw file against the manifest before reading anything | M1 | `src/hash_check.py` | log lines |
| 2 | Integration (reading) | Read the saved raw files into tidy tables with explicit types | M1, M2 | `src/ingest_files.py`, `src/ingest_api.py`, `src/scrape.py` | `fao_prices.csv`, `wb_indicators.csv`, `governorates.csv` |
| 3 | Cleaning | Parse series names, normalize places, units, duplicates, extremes, rejected rows, change log | M2 | `src/text_features.py`, `src/clean.py` | `prices_clean.csv`, `data/rejected/*`, `cleaning_changelog.csv` |
| 2 | Integration (joining) | Market → governorate, year → World Bank, with cardinality + match checks | M1 | `src/integrate.py` | `merged.csv`, `merge_counts.csv` |
| 4 | Transformation | Explicit UTC dates, Rice selection, monthly median, YoY | M3 | `src/transform.py` | `monthly_selected.csv`, lineage |
| 5 | Validation | 19 pass/fail checks | M3 | `src/validate.py` | `reports/validation_report.md` |
| 6 | Publishing | 6 figures, final dataset, data dictionary, README | M3 | `src/plot_utils.py`, `src/publish.py` | `data/final/*`, `reports/figures/*`, `README.md` |

**One command does all of this offline:** `python -m src.pipeline` (from the `wrangling/` folder). This notebook calls that same command one stage at a time (`--stage …`) so each step can be explained and its output inspected. The notebook only runs the pipeline and displays its outputs; the pipeline itself never imports a notebook.

## 0. Setup
*Supports every stage.* Loads `config.yaml` (all URLs, paths, thresholds, the personal twist and the aggregation function live there, nothing is hard-coded in `src/`) and defines small display helpers:

- `show_code(fn)` prints a function's real source from `src/`,
- `show_md(path)` prints a report's path, then renders it,
- `show_fig(path)` prints a figure's path, then shows it,
- `run(stage)` runs one pipeline stage exactly like `python -m src.pipeline --stage <stage>`, stops the notebook if it fails, **prints the path of every file the stage wrote, and shows the first rows of each one** (`preview(path)`), so every file can be seen as soon as it is made.

All paths are relative to the `wrangling/` folder. The notebook is kept in `wrangling/revision/` and finds the `wrangling/` folder by itself.

```python
import inspect
import json
import os
import random
import re
import sys
from pathlib import Path

import pandas as pd
import yaml
from IPython.display import Image, Markdown, display

# The wrangling/ folder: this notebook lives in wrangling/revision/ and also runs from wrangling/ itself.
ROOT = Path.cwd() if (Path.cwd() / 'src' / 'pipeline.py').exists() else Path.cwd().parent
sys.path.insert(0, str(ROOT))
assert (ROOT / 'src' / 'pipeline.py').exists(), 'open this notebook from wrangling/ or wrangling/revision/'

from src import clean as clean_mod, hash_check as hash_mod, ingest_api, ingest_files, integrate as integrate_mod
from src import pipeline, plot_utils, publish as publish_mod, scrape, text_features, transform as transform_mod, validate as validate_mod

CFG = yaml.safe_load((ROOT / 'config.yaml').read_text(encoding='utf-8'))
P = {k: ROOT / v for k, v in CFG['paths'].items()}
STORE = P['pipeline_interim']          # data/interim/pipeline: files regenerated by the pipeline
pd.set_option('display.max_colwidth', 80)

def rel(path):
    return Path(path).resolve().relative_to(ROOT).as_posix()

def show_code(*fns):
    for fn in fns:
        display(Markdown(f'`{rel(inspect.getsourcefile(fn))}` — `{fn.__name__}()`\n\n````python\n{inspect.getsource(fn).rstrip()}\n````'))

def show_md(path):
    print('Report file:', rel(path))
    text = Path(path).read_text(encoding='utf-8')
    text = re.sub(r'^(#{1,4}) ', r'##\1 ', text, flags=re.M)                # demote headings under this section
    # links in a report are relative to the report's folder; point them from where this notebook is
    text = re.sub(r'\]\((?!https?:|#|/)([^)\s]+)\)',
                  lambda m: '](' + os.path.relpath(Path(path).parent / m.group(1), Path.cwd()).replace(os.sep, '/') + ')', text)
    display(Markdown(text))

def show_fig(path, width=650):
    print('Figure file:', rel(path))
    display(Image(filename=str(path), width=width), metadata={'path': rel(path)})

def output_files():
    return {f: f.stat().st_mtime_ns for d in ('data', 'reports', 'logs') for f in (ROOT / d).rglob('*') if f.is_file()}

def run(*args):
    before = output_files()
    code = pipeline.main(list(args))
    assert code == 0, f'pipeline stage {args} failed; see logs/pipeline.log'
    after = output_files()
    written = sorted(rel(f) for f, t in after.items() if before.get(f) != t)
    print(f'OK: python -m src.pipeline {" ".join(args)}')
    print(f'Output files written ({len(written)}):')
    for f in written:
        print('  ' + f)
    for f in written:
        if not f.endswith(('.log', '.png')):          # figures are shown in section 10
            preview(ROOT / f)

def preview(path, n=3):
    """Show what is inside a file: the first rows of a table, the first lines of anything else."""
    path = Path(path)
    if path.suffix == '.csv':
        df = pd.read_csv(path, dtype=str)
        display(Markdown(f'**`{rel(path)}`** — {len(df):,} rows × {df.shape[1]} columns'))
        if len(df):
            display(df.head(n))
        else:
            print('(no rows) columns:', ', '.join(df.columns))
    else:
        lines = path.read_text(encoding='utf-8').splitlines()
        display(Markdown(f'**`{rel(path)}`** — {len(lines):,} lines; the first ones:'))
        print('\n'.join(line[:160] + (' …' if len(line) > 160 else '') for line in lines[:6]))

def read(path):
    return pd.read_csv(path, dtype={'row_id': str, 'date': str})

print('config sections:', list(CFG))
print('personal twist:', CFG['personal_twist'], '| aggregation:', CFG['transformation']['aggregation'])
```

**Output:**

```text
config sections: ['paths', 'http', 'fao', 'worldbank', 'scrape', 'cleaning', 'personal_twist', 'commodity_categories', 'transformation', 'commodity_standard_units', 'logging']
personal twist: {'type': 'category', 'value': 'Rice'} | aggregation: median
```

## 1. Stage 1 — Discovery: choosing and judging the sources
**Owner:** Member 1 · **Tasks:** M1-01, M1-16 · **Requirement:** *"Discovery: compare the reliability and longevity of the three sources and record why each was chosen."*

**File:** `reports/source_evaluation.md` (written by hand, the only prose report besides the README).

Each source is scored 1–5 on reliability, readability, cleanliness and longevity. Two decisions are recorded there:
1. **FAO source switch.** The FPMA tool's *Export* button builds its file inside the browser, so it has no public link to download by code. We fetch the same data from the public JSON API that the tool itself calls.
2. **Dead-source plan.** If FAO or the World Bank stops working, we switch to an equivalent source with the same kinds of defects (WFP prices on HDX; the World Bank bulk CSV).

```python
show_md(ROOT / 'reports' / 'source_evaluation.md')
```

**Output:**

```text
Report file: reports/source_evaluation.md
```

### Source evaluation (M1-01, M1-16)

Stage 1 — **Discovery**: compare the reliability, readability, cleanliness and longevity of the three sources and record why each was chosen.

Scores are 1 (poor) to 5 (excellent).

| Source | Type | Reliability | Readability | Cleanliness | Longevity | Owner |
|---|---|---|---|---|---|---|
| FAO FPMA Egypt domestic price series | Public JSON API behind the FPMA tool | 5 | 3 | 3 | 4 | Member 1 (read), Member 2 (clean) |
| World Bank indicators API (inflation, exchange rate) | Public REST API (v2), paged JSON | 5 | 4 | 4 | 5 | Member 1 |
| Wikipedia "Subdivisions of Egypt" governorates table | Scraped HTML page (cached) | 3 | 3 | 2 | 4 | Member 2 |

#### FAO FPMA — Egypt domestic prices

- **What it holds:** monthly retail prices for Egypt staples (wheat flour, wheat, rice packaged/unpackaged, sugar, cottonseed oil, plus vegetables, meat, milk, eggs). One series per market × commodity × price type.
- **Reliability (5):** published by FAO's Global Information and Early Warning System (GIEWS); every series carries the name of the original collector in its `source_name` field.
- **Readability (3):** the API is not documented; the series catalog is global (≈4,800 series, the country filter in the URL is ignored), so we filter Egypt ourselves. Prices are nested under `datapoints` in a second endpoint, one call per series.
- **Cleanliness (3):** different units per series (`Kg`, `Liter`, `1 unit`), series start and end at different dates, missing months inside series, two series stopped in 2022.
- **Longevity (4):** FPMA has run since 2009; the API path changed once already (`/v4/price_module/` now redirects to `/v4/global/price_module/`), so we follow redirects.
- **Why chosen:** it is the source named in the brief and the reference for staple food prices in Egypt.

##### Source switch: the FPMA "file export" cannot be fetched by code

The brief describes the FPMA data as "exported as a file" with description rows above the header. We checked the FPMA tool: its *Export* button builds the CSV/XLSX **inside the browser** from table data it already loaded (the tool's JavaScript calls a client-side CSV/XLSX writer). There is no public file URL to download, so the export cannot be fetched by code as the grading rule requires ("All 3 sources fetched by code from their public links").

Decision: we fetch the **same data from the public JSON API that the tool itself calls** (catalog + one price call per Egypt series) and save every response untouched in `data/raw/`. The defects the brief lists are still there (one series per market/commodity/price type, different units, missing months), except the description rows above the header, which only exist in the browser-made file. FAOSTAT consumer price indices were **not** added: the 16 Egypt series already cover the five staples except bread.

Note on coverage: all 16 Egypt series in FPMA are `National Average` retail series. There are no city markets, so the market → governorate merge gives "national" for every row (see the integration report).

#### World Bank indicators API

- **What it holds:** yearly Egypt inflation (`FP.CPI.TOTL.ZG`, annual %) and official exchange rate (`PA.NUS.FCRF`, EGP per US$).
- **Reliability (5):** World Development Indicators, compiled from IMF and national statistics.
- **Readability (4):** documented v2 API; answers are `[metadata, records]` with the value nested inside each record; results split over pages (`page`, `pages`, `per_page`, `total`).
- **Cleanliness (4):** empty values (`null`) are possible for recent years; the current year (2026) is not published yet, so the newest FAO prices cannot get a yearly value.
- **Longevity (5):** the v2 API has been stable for over a decade.
- **Why chosen:** the brief names it; it is the standard free source for yearly macro indicators and has no login.

#### Wikipedia "Subdivisions of Egypt"

- **What it holds:** the list of 27 governorates with population.
- **Reliability (3):** community-edited, but the figures cite CAPMAS.
- **Readability (3):** an HTML table; needs a polite cached scraper.
- **Cleanliness (2):** footnote markers, populations written with commas, governorate names spelled differently from FAO market names.
- **Longevity (4):** the page has existed for many years; the table layout may change, so the cached snapshot is what the pipeline reads.
- **Why chosen:** the brief names it; it gives the governorate list that markets are matched against.

#### Dead-source plan (M1-16)

If a source stops working, we switch to an equivalent source with the same kinds of defects, document the switch here, and register the new raw files in `data/raw/MANIFEST.csv`.

| If this stops working | Switch to | Same kinds of defects |
|---|---|---|
| FAO FPMA API | WFP VAM Egypt food prices on HDX: `https://data.humdata.org/dataset/wfp-food-prices-for-egypt` (CSV download) | one series per market × commodity × price type, different units, missing months |
| World Bank indicators API | World Bank bulk CSV download of the same indicators (`https://api.worldbank.org/v2/en/indicator/FP.CPI.TOTL.ZG?downloadformat=csv`), which has description rows above the header | nested/wide layout, empty recent years |
| Wikipedia page (Member 2) | CAPMAS governorate population tables | different spellings, numbers with commas |

The pipeline never needs the live sources at the defense: it runs from the saved raw files, after the hash check.


## 2. Stage 2 — Integration: getting the data (downloads)
**Owners:** Member 1 (FAO, World Bank), Member 2 (Wikipedia) · **Tasks:** M1-02, M1-04, M1-06, M1-07, M1-09, M2-01 · **Requirements:** *"All 3 sources fetched by code from their public links"*, *"API retries and timeouts"*, *"ethical scraper with cached pages"*.

| Source | Function | What it does |
|---|---|---|
| FAO FPMA | `fetch_fao()` in `src/ingest_files.py` | Downloads the series catalog, keeps the 16 Egypt series, downloads each series' prices as its own raw file |
| World Bank | `fetch_wb()` in `src/ingest_api.py` | Asks for 10 records per page and loops until the last page, saving **every page** |
| Wikipedia | `get_page_html()` in `src/scrape.py` | Checks robots.txt, sends a User-Agent with a contact email, waits ≥ 1 s, downloads **once** into the cache; later runs read only the cache |

All requests go through `_get()`: a **30 s timeout** on every try and up to **4 tries with growing waits** (2, 4, 8 s) between them. Every download is saved **byte for byte** with the UTC date in its name (`save_raw()` never overwrites), and gets one row in `data/raw/MANIFEST.csv` (`file, source_url, retrieved_at_utc, sha256, rows, notes`).

> **Defense Q3 — How does your code know it reached the last page of the World Bank API?** Every answer is `[metadata, records]`; the metadata says `"page": 1, "pages": 2`. The loop reads `pages` from the server's answer and stops after `page == pages` (`while page <= pages`). It never guesses from an empty page; an error answer stops the run.

**These downloads are not run here.** The project runs offline from the saved snapshots (the defense rule: *"runs the pipeline from the saved raw data (offline, no downloads)"*). To refresh the data: `python -m src.pipeline --stage download` (done automatically every month by GitHub Actions, see section 14). The examiner's 10-record sample (M1-09): `python -m src.pipeline --sample 10` (writes to `data/raw/sample/`, never read by the pipeline). Set `RUN_SAMPLE = True` below to try it (needs internet).

```python
show_code(scrape._get, ingest_api.fetch_wb, ingest_files.fetch_fao, hash_mod.save_raw)
```

**Output:**

`src/scrape.py` — `_get()`

````python
def _get(url, cfg, ua):
    """GET with a timeout on every try and growing waits between retries (same policy as Member 1)."""
    h = cfg["http"]
    for attempt in range(1, h["retries"] + 1):
        try:
            r = requests.get(url, timeout=h["timeout_s"], headers={"User-Agent": ua})
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            if attempt == h["retries"]:
                log.error("giving up on %s after %d tries: %s", url, attempt, e)
                raise
            wait = h["backoff_s"] * 2 ** (attempt - 1)
            log.warning("try %d/%d failed for %s (%s); retrying in %ss", attempt, h["retries"], url, e, wait)
            time.sleep(wait)
````

`src/ingest_api.py` — `fetch_wb()`

````python
def fetch_wb(cfg, raw_dir, manifest_path, sample=None):
    """Download every page of every indicator into dated raw files and the manifest.
    sample=N: one N-record page per indicator into raw/sample/, not registered (examiner's sample)."""
    w, raw_dir = cfg['worldbank'], Path(raw_dir)
    out_dir = raw_dir / 'sample' if sample else raw_dir
    today = datetime.now(timezone.utc).strftime('%Y%m%d')
    total = 0
    for key, code in w['indicators'].items():
        page, pages = 1, 1
        while page <= pages:                                   # Q3: stop after the last page
            query = urllib.parse.urlencode({'format': 'json', 'date': w['date_range'],
                                            'per_page': sample or w['per_page'], 'page': page})
            r = _get(w['base_url'].format(indicator=code) + '?' + query, cfg, cfg['http']['user_agent'])
            payload = r.json()
            if len(payload) < 2:                               # API error answer: [{"message": ...}]
                raise RuntimeError(f'World Bank API error for {code}: {payload}')
            meta, records = payload
            pages = 1 if sample else int(meta['pages'])        # number of pages, read from the response
            path = save_raw(r, out_dir / f'wb_{key}_page{page}_{today}.json')
            if not sample:
                register_raw(path, r.url, len(records or []),
                             f"{code} page {meta['page']} of {meta['pages']} (total {meta['total']})", raw_dir, manifest_path)
            log.info('World Bank %s: page %s of %s, %d records', code, meta['page'], meta['pages'], len(records or []))
            total += len(records or [])
            page += 1
            time.sleep(cfg['http']['pause_s'])
    return total
````

`src/ingest_files.py` — `fetch_fao()`

````python
def fetch_fao(cfg, raw_dir, manifest_path, sample=None):
    """Download the FPMA catalog and the prices of every Egypt series into dated raw files.
    The catalog ignores its country filter, so Egypt is filtered here.
    sample=N: only the first N series, into raw/sample/, not registered (examiner's sample)."""
    f, raw_dir, ua = cfg['fao'], Path(raw_dir), cfg['http']['user_agent']
    out_dir = raw_dir / 'sample' if sample else raw_dir
    today = datetime.now(timezone.utc).strftime('%Y%m%d')
    r = _get(f['catalog_url'], cfg, ua)
    catalog = r.json()
    egypt = [s for s in catalog['results'] if s['iso3_country_code'] == f['country_iso3']]
    path = save_raw(r, out_dir / f'fao_catalog_{today}.json')
    if not sample:
        register_raw(path, r.url, len(catalog['results']),
                     f"global FPMA series catalog; {len(egypt)} {f['country_iso3']} series", raw_dir, manifest_path)
    log.info('FAO catalog: %d series worldwide, %d for %s', len(catalog['results']), len(egypt), f['country_iso3'])
    for s in egypt[:sample]:
        time.sleep(cfg['http']['pause_s'])
        r = _get(f['prices_url'].format(uuid=s['uuid']), cfg, ua)
        path = save_raw(r, out_dir / f"fao_prices_{s['uuid'][:8]}_{today}.json")
        if not sample:
            register_raw(path, r.url, len(r.json()['datapoints']),
                         f"{s['market_name']} | {s['commodity_name']} | {s['price_type']} | {s['currency']}/{s['measure_unit_label']}",
                         raw_dir, manifest_path)
    return len(egypt[:sample])
````

`src/hash_check.py` — `save_raw()`

````python
def save_raw(response, path):
    """Write a download byte for byte. An existing raw file is never overwritten (raw is sacred)."""
    path = Path(path)
    if path.exists():
        log.info('raw file exists, kept untouched: %s', path.name)
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(response.content)
    return path
````

```python
show_code(scrape.get_page_html, scrape.allowed_by_robots)
```

**Output:**

`src/scrape.py` — `get_page_html()`

````python
def get_page_html(cfg, raw_dir, manifest_path, parse_rows=None):
    """Return (html_text, source) where source is "cache" or "live".

    Reads the cache when a snapshot exists: the live site is NOT contacted (pack rule).
    Otherwise: check robots.txt, pause, download once, save the bytes untouched, register in manifest.
    """
    prefix = cfg["scrape"]["cache_prefix"]
    cache = cached_pages(raw_dir, prefix)
    if cache:
        cached_file = cache[-1]
        html = cached_file.read_text(encoding="utf-8")

        n_rows = len(parse_governorates(html)) if parse_rows is None else parse_rows

        register_raw(
            cached_file,
            cfg["scrape"]["url"],
            n_rows,
            "Wikipedia governorates page, read from existing cache",
            raw_dir,
            manifest_path
        )

        log.info(
            "Wikipedia page read from cache %s (no request to the live site)",
            cached_file.name
        )
        return html, "cache"

    url, ua = cfg["scrape"]["url"], build_user_agent(cfg)
    parts = urllib.parse.urlsplit(url)
    robots_url = f"{parts.scheme}://{parts.netloc}/robots.txt"
    robots = _get(robots_url, cfg, ua).text
    ok, delay = allowed_by_robots(url, ua, robots)
    if not ok:
        raise PermissionError(f"robots.txt disallows {url} for this User-Agent; not downloading")
    time.sleep(max(1.0, float(cfg["scrape"].get("min_pause_s", 1)), float(delay or 0)))
    r = _get(url, cfg, ua)
    out = Path(raw_dir) / f"{prefix}_{datetime.now(timezone.utc).strftime('%Y%m%d')}.html"
    out.write_bytes(r.content)                                       # untouched bytes
    n_rows = len(parse_governorates(r.text)) if parse_rows is None else parse_rows
    register_raw(out, r.url, n_rows, "Wikipedia governorates page, downloaded once (robots.txt checked)",
                 raw_dir, manifest_path)
    log.info("Wikipedia page downloaded once and cached as %s", out.name)
    return r.text, "live"
````

`src/scrape.py` — `allowed_by_robots()`

````python
def allowed_by_robots(url, ua, robots_text):
    """True if robots.txt lets this User-Agent fetch this URL. Returns (allowed, crawl_delay)."""
    rp = robotparser.RobotFileParser()
    rp.parse(robots_text.splitlines())
    return rp.can_fetch(ua, url), rp.crawl_delay(ua)
````

```python
RUN_SAMPLE = False      # True = examiner's 10-record download sample (needs internet)
if RUN_SAMPLE:
    run('--sample', '10')
manifest = pd.read_csv(P['manifest'])
print(f"{len(manifest)} raw files in the manifest:",
      manifest['file'].str.extract(r'^(fao_catalog|fao_prices|wb_\w+?_page|wikipedia)')[0].value_counts().to_dict())
manifest
```

**Output:**

```text
22 raw files in the manifest: {'fao_prices': 16, 'wb_usd_egp_page': 2, 'wb_inflation_pct_page': 2, 'fao_catalog': 1, 'wikipedia': 1}
```

|  | file | source_url | retrieved_at_utc | sha256 | rows | notes |
|---|---|---|---|---|---|---|
| 0 | fao_catalog_20261207.json | https://fpma.fao.org/giews/v4/global/price_module/api/v1/FpmaSerieDomestic/ | 2026-12-07T12:50:53Z | 8dcce55fc39b1582a079ddb8353f7f3a5d01060fda2deccf9ea91ceb72d15466 | 4843 | global FPMA series catalog; 16 EGY series |
| 1 | fao_prices_08db7bb5_20261207.json | https://fpma.fao.org/giews/v4/global/price_module/api/v1/FpmaSeriePrice/08db... | 2026-12-07T12:50:54Z | 6231df6e562dc56c28707165f39996c624dd9411e6f89d5bfae7549802cd6533 | 141 | National Average \| Sugar \| RETAIL \| EGP/Kg |
| 2 | fao_prices_17177ca0_20261207.json | https://fpma.fao.org/giews/v4/global/price_module/api/v1/FpmaSeriePrice/1717... | 2026-12-07T12:50:56Z | b71497dca7c0fc06fc2a933f710571a53d932c8213141fee0665af063dc705c8 | 85 | National Average \| Cottonseed oil \| RETAIL \| EGP/Liter |
| 3 | fao_prices_2c900c0c_20261207.json | https://fpma.fao.org/giews/v4/global/price_module/api/v1/FpmaSeriePrice/2c90... | 2026-12-07T12:50:57Z | dd0ca2ca7070967eb9f51e5bd3a6f08ea83c08e0bb5dcd54141d1752d8ca2fd7 | 69 | National Average \| Wheat \| RETAIL \| EGP/Kg |
| 4 | fao_prices_2ff19185_20261207.json | https://fpma.fao.org/giews/v4/global/price_module/api/v1/FpmaSeriePrice/2ff1... | 2026-12-07T12:50:59Z | 01328bfe2ad377e77a140a0fc053b3e88cb17ef177534ef425a7a676f52fc11f | 118 | National Average \| Rice (packaged) \| RETAIL \| EGP/Kg |
| 5 | fao_prices_3436eca6_20261207.json | https://fpma.fao.org/giews/v4/global/price_module/api/v1/FpmaSeriePrice/3436... | 2026-12-07T12:51:00Z | 911ba1396ecf3219b140d9dae1b2dd2fdaeb5f44d0eecebdcdb78c5dc2b0add1 | 43 | National Average \| Oranges (Navel) \| RETAIL \| EGP/Kg |
| 6 | fao_prices_3a3f076e_20261207.json | https://fpma.fao.org/giews/v4/global/price_module/api/v1/FpmaSeriePrice/3a3f... | 2026-12-07T12:51:02Z | fc50b3459d8c14f235ef5f6858e394c3918c2897381277ad5c1b4fa050765a7d | 57 | National Average \| Onions \| RETAIL \| EGP/Kg |
| 7 | fao_prices_6b8e500a_20261207.json | https://fpma.fao.org/giews/v4/global/price_module/api/v1/FpmaSeriePrice/6b8e... | 2026-12-07T12:51:03Z | 31145f01826282a3b01f9a5d65c42c33a2f27ab3a2e7164546d39106c1b691c4 | 118 | National Average \| Milk \| RETAIL \| EGP/Liter |
| 8 | fao_prices_7f51ebf1_20261207.json | https://fpma.fao.org/giews/v4/global/price_module/api/v1/FpmaSeriePrice/7f51... | 2026-12-07T12:51:05Z | 3fddbad8f185c7f98cb16585be3acb23a78007052ee9ff78ef9a85d1c0e79990 | 141 | National Average \| Rice (unpackaged) \| RETAIL \| EGP/Kg |
| 9 | fao_prices_835ac6b2_20261207.json | https://fpma.fao.org/giews/v4/global/price_module/api/v1/FpmaSeriePrice/835a... | 2026-12-07T12:51:06Z | d1e7e159d5b4d2447b2f5a87c13efd2a087f2ea9b4dd789d5746c0039a0a7a08 | 117 | National Average \| Chicken \| RETAIL \| EGP/1 unit |
| 10 | fao_prices_9eea3d84_20261207.json | https://fpma.fao.org/giews/v4/global/price_module/api/v1/FpmaSeriePrice/9eea... | 2026-12-07T12:51:08Z | 16ea9863e9606b65970e4b726ad8f1c2d6b8fc8b4b4f33805389a145249445c4 | 141 | National Average \| Wheat (flour) \| RETAIL \| EGP/Kg |
| 11 | fao_prices_adc06a33_20261207.json | https://fpma.fao.org/giews/v4/global/price_module/api/v1/FpmaSeriePrice/adc0... | 2026-12-07T12:51:09Z | bc863561657a9f64405f0cbbfc63fdfab58bc0e34ee06c03a598439ad55d4b0d | 140 | National Average \| Potatoes \| RETAIL \| EGP/Kg |
| 12 | fao_prices_b259603c_20261207.json | https://fpma.fao.org/giews/v4/global/price_module/api/v1/FpmaSeriePrice/b259... | 2026-12-07T12:51:11Z | 32474d425d8bb0027379dc564300eb0257d4ce572022c38058b9d082c808c83f | 140 | National Average \| Tomatoes \| RETAIL \| EGP/Kg |
| 13 | fao_prices_c24cdc43_20261207.json | https://fpma.fao.org/giews/v4/global/price_module/api/v1/FpmaSeriePrice/c24c... | 2026-12-07T12:51:12Z | 8b61b1bccab7348fc36863f0f08129658ead558479e413bfc486d73cdf419286 | 132 | National Average \| Beef meat \| RETAIL \| EGP/Kg |
| 14 | fao_prices_d674c1f6_20261207.json | https://fpma.fao.org/giews/v4/global/price_module/api/v1/FpmaSeriePrice/d674... | 2026-12-07T12:51:14Z | da1d2a87884d030355f73f4cc10be2b9068b676d395aec78587cf341779710b8 | 69 | National Average \| Bananas \| RETAIL \| EGP/Kg |
| 15 | fao_prices_ec7666d0_20261207.json | https://fpma.fao.org/giews/v4/global/price_module/api/v1/FpmaSeriePrice/ec76... | 2026-12-07T12:51:15Z | 4cad2e70e4f864b0aa5e958e856ef32da4e1c6eec21624e1d20cf1c49888f881 | 69 | National Average \| Eggs \| RETAIL \| EGP/1 unit |
| 16 | fao_prices_f8ae2351_20261207.json | https://fpma.fao.org/giews/v4/global/price_module/api/v1/FpmaSeriePrice/f8ae... | 2026-12-07T12:51:17Z | 89b0c3a3268c4a5205a73ca0d178f7a6375e9eea6d2ba7c111ab15cb53dfcd73 | 14 | National Average \| Fish (Tilapia) \| RETAIL \| EGP/Kg |
| 17 | wb_inflation_pct_page1_20261207.json | https://api.worldbank.org/v2/country/EGY/indicator/FP.CPI.TOTL.ZG?format=jso... | 2026-12-07T12:51:18Z | bc1f0fb70c031c31e193b2a42a8b595749401e4d7e9f8e23dd562a1b5987d515 | 10 | FP.CPI.TOTL.ZG page 1 of 2 (total 16) |
| 18 | wb_inflation_pct_page2_20261207.json | https://api.worldbank.org/v2/country/EGY/indicator/FP.CPI.TOTL.ZG?format=jso... | 2026-12-07T12:51:19Z | eb58bb82219196fd362102140bef5fcc4330ae22dbb38ac816a4ded577de12f1 | 6 | FP.CPI.TOTL.ZG page 2 of 2 (total 16) |
| 19 | wb_usd_egp_page1_20261207.json | https://api.worldbank.org/v2/country/EGY/indicator/PA.NUS.FCRF?format=json&d... | 2026-12-07T12:51:21Z | efa5ba788287cc49c42d500b1fec9d664b93dbcffedd2fcca693d207b6582e42 | 10 | PA.NUS.FCRF page 1 of 2 (total 16) |
| 20 | wb_usd_egp_page2_20261207.json | https://api.worldbank.org/v2/country/EGY/indicator/PA.NUS.FCRF?format=json&d... | 2026-12-07T12:51:23Z | e64ae4c516b41f6cd373bf86d06ebc74b29b63f224da0f7a276682710fa3fb7a | 6 | PA.NUS.FCRF page 2 of 2 (total 16) |
| 21 | wikipedia_subdivisions_20261209.html | https://en.wikipedia.org/wiki/Subdivisions_of_Egypt | 2026-12-09T02:48:03Z | f7cd860d7e1d29433b854283d32172b33378e1445e28bd7fcc5ba8d3a3e5f2f1 | 27 | Wikipedia governorates page, read from existing cache |

### 2b. What is inside each raw file
The first records of **every** raw file in the manifest, exactly as it was downloaded, before any cleaning. This is the data each later stage starts from:
- **FAO catalog**: one entry per price series in the world; we keep the Egypt ones.
- **FAO price files**: one per Egypt series, a list of `datapoints` (FAO id, price, date, …).
- **World Bank pages**: `[metadata, records]`; the value is nested inside each record (`indicator.id`, `date`, `value`).
- **Wikipedia page**: HTML; shown here as the governorate table that `parse_governorates()` reads from it.

```python
for row in manifest.itertuples():
    path = P['raw'] / row.file
    display(Markdown(f'**`{rel(path)}`** — {row.rows} records · retrieved {row.retrieved_at_utc} · {row.notes}'))
    if path.suffix == '.html':
        html = path.read_text(encoding='utf-8')
        print(f'HTML page of {len(html):,} characters; the table it holds, as read by parse_governorates():')
        display(scrape.parse_governorates(html).head(3))
        continue
    data = json.loads(path.read_text(encoding='utf-8'))
    if row.file.startswith('fao_catalog'):
        catalog = pd.DataFrame(data['results'])
        print(f"{len(catalog):,} series worldwide; the first Egypt ones:")
        display(catalog[catalog['iso3_country_code'] == 'EGY'][['uuid', 'market_name', 'commodity_name', 'price_type', 'currency', 'measure_unit_label']].head(3))
    elif row.file.startswith('fao_prices'):
        print(f"series {data['uuid']}: {len(data['datapoints'])} monthly datapoints; the first ones:")
        display(pd.DataFrame(data['datapoints']).head(3))
    else:
        meta, records = data
        print('page metadata:', meta)
        display(pd.json_normalize(records).head(3))
```

**Output:**

**`data/raw/fao_catalog_20261207.json`** — 4843 records · retrieved 2026-12-07T12:50:53Z · global FPMA series catalog; 16 EGY series

```text
4,843 series worldwide; the first Egypt ones:
```

|  | uuid | market_name | commodity_name | price_type | currency | measure_unit_label |
|---|---|---|---|---|---|---|
| 1229 | 08db7bb5-3790-4429-8072-608c9b07715c | National Average | Sugar | RETAIL | EGP | Kg |
| 1230 | 17177ca0-ebc5-42ee-8b6f-87add5d2b4f8 | National Average | Cottonseed oil | RETAIL | EGP | Liter |
| 1231 | 2c900c0c-a3ce-4ea4-ab96-c7bc9b34b579 | National Average | Wheat | RETAIL | EGP | Kg |

**`data/raw/fao_prices_08db7bb5_20261207.json`** — 141 records · retrieved 2026-12-07T12:50:54Z · National Average | Sugar | RETAIL | EGP/Kg

```text
series 08db7bb5-3790-4429-8072-608c9b07715c: 141 monthly datapoints; the first ones:
```

|  | id | price_value | price_value_real | price_value_dollar | conversion_factor | date | periodicity | comment |
|---|---|---|---|---|---|---|---|---|
| 0 | 11558299 | 39.97 | 4.8 | 0.74 | 1.0 | 2026-10-01 | monthly |  |
| 1 | 11558298 | 39.26 | 4.75 | 0.76 | 1.0 | 2026-09-01 | monthly |  |
| 2 | 11309838 | 39.29 | 4.82 | 0.78 | 1.0 | 2026-08-01 | monthly |  |

**`data/raw/fao_prices_17177ca0_20261207.json`** — 85 records · retrieved 2026-12-07T12:50:56Z · National Average | Cottonseed oil | RETAIL | EGP/Liter

```text
series 17177ca0-ebc5-42ee-8b6f-87add5d2b4f8: 85 monthly datapoints; the first ones:
```

|  | id | price_value | price_value_real | price_value_dollar | conversion_factor | date | periodicity | comment |
|---|---|---|---|---|---|---|---|---|
| 0 | 1647383 | 30.05 | 7.87 | 1.49 |  | 2022-10-01 | monthly |  |
| 1 | 1636955 | 28.96 | 7.78 | 1.5 |  | 2022-09-01 | monthly |  |
| 2 | 1626176 | 27.71 | 7.56 | 1.45 |  | 2022-08-01 | monthly |  |

**`data/raw/fao_prices_2c900c0c_20261207.json`** — 69 records · retrieved 2026-12-07T12:50:57Z · National Average | Wheat | RETAIL | EGP/Kg

```text
series 2c900c0c-a3ce-4ea4-ab96-c7bc9b34b579: 69 monthly datapoints; the first ones:
```

|  | id | price_value | price_value_real | price_value_dollar | conversion_factor | date | periodicity | comment |
|---|---|---|---|---|---|---|---|---|
| 0 | 11558287 | 29.64 | 3.56 | 0.55 | 1.0 | 2026-10-01 | monthly |  |
| 1 | 11558286 | 29.58 | 3.58 | 0.57 | 1.0 | 2026-09-01 | monthly |  |
| 2 | 11309826 | 29.44 | 3.61 | 0.58 | 1.0 | 2026-08-01 | monthly |  |

**`data/raw/fao_prices_2ff19185_20261207.json`** — 118 records · retrieved 2026-12-07T12:50:59Z · National Average | Rice (packaged) | RETAIL | EGP/Kg

```text
series 2ff19185-2b1d-4640-97e9-d99164621010: 118 monthly datapoints; the first ones:
```

|  | id | price_value | price_value_real | price_value_dollar | conversion_factor | date | periodicity | comment |
|---|---|---|---|---|---|---|---|---|
| 0 | 11558296 | 39.07 | 4.69 | 0.73 | 1.0 | 2026-10-01 | monthly |  |
| 1 | 11558295 | 38.88 | 4.7 | 0.75 | 1.0 | 2026-09-01 | monthly |  |
| 2 | 11309835 | 38.85 | 4.76 | 0.77 | 1.0 | 2026-08-01 | monthly |  |

**`data/raw/fao_prices_3436eca6_20261207.json`** — 43 records · retrieved 2026-12-07T12:51:00Z · National Average | Oranges (Navel) | RETAIL | EGP/Kg

```text
series 3436eca6-8976-4128-b68c-64edeeac5dbb: 43 monthly datapoints; the first ones:
```

|  | id | price_value | price_value_real | price_value_dollar | conversion_factor | date | periodicity | comment |
|---|---|---|---|---|---|---|---|---|
| 0 | 6059523 | 28.37 | 4.05 | 0.56 | 1.0 | 2025-04-01 | monthly |  |
| 1 | 6059547 | 25.76 | 3.72 | 0.51 | 1.0 | 2025-03-01 | monthly |  |
| 2 | 6059571 | 19.85 | 2.92 | 0.39 | 1.0 | 2025-02-01 | monthly |  |

**`data/raw/fao_prices_3a3f076e_20261207.json`** — 57 records · retrieved 2026-12-07T12:51:02Z · National Average | Onions | RETAIL | EGP/Kg

```text
series 3a3f076e-08eb-4ae7-b9db-2f93b8269dff: 57 monthly datapoints; the first ones:
```

|  | id | price_value | price_value_real | price_value_dollar | conversion_factor | date | periodicity | comment |
|---|---|---|---|---|---|---|---|---|
| 0 | 11558314 | 19.98 | 2.4 | 0.37 | 1.0 | 2026-10-01 | monthly |  |
| 1 | 11558313 | 17.58 | 2.13 | 0.34 | 1.0 | 2026-09-01 | monthly |  |
| 2 | 11309853 | 15.75 | 1.93 | 0.31 | 1.0 | 2026-08-01 | monthly |  |

**`data/raw/fao_prices_6b8e500a_20261207.json`** — 118 records · retrieved 2026-12-07T12:51:03Z · National Average | Milk | RETAIL | EGP/Liter

```text
series 6b8e500a-e2a6-4d5f-8774-d100d78f68c8: 118 monthly datapoints; the first ones:
```

|  | id | price_value | price_value_real | price_value_dollar | conversion_factor | date | periodicity | comment |
|---|---|---|---|---|---|---|---|---|
| 0 | 11558302 | 36.38 | 4.37 | 0.68 |  | 2026-10-01 | monthly |  |
| 1 | 11558301 | 35.94 | 4.35 | 0.7 |  | 2026-09-01 | monthly |  |
| 2 | 11309841 | 35.93 | 4.4 | 0.71 |  | 2026-08-01 | monthly |  |

**`data/raw/fao_prices_7f51ebf1_20261207.json`** — 141 records · retrieved 2026-12-07T12:51:05Z · National Average | Rice (unpackaged) | RETAIL | EGP/Kg

```text
series 7f51ebf1-1842-44f0-b021-4202826df612: 141 monthly datapoints; the first ones:
```

|  | id | price_value | price_value_real | price_value_dollar | conversion_factor | date | periodicity | comment |
|---|---|---|---|---|---|---|---|---|
| 0 | 11558293 | 29.71 | 3.57 | 0.55 | 1.0 | 2026-10-01 | monthly |  |
| 1 | 11558292 | 29.62 | 3.58 | 0.57 | 1.0 | 2026-09-01 | monthly |  |
| 2 | 11309832 | 29.75 | 3.65 | 0.59 | 1.0 | 2026-08-01 | monthly |  |

**`data/raw/fao_prices_835ac6b2_20261207.json`** — 117 records · retrieved 2026-12-07T12:51:06Z · National Average | Chicken | RETAIL | EGP/1 unit

```text
series 835ac6b2-93bb-4aed-b0d1-40aca692b73b: 117 monthly datapoints; the first ones:
```

|  | id | price_value | price_value_real | price_value_dollar | conversion_factor | date | periodicity | comment |
|---|---|---|---|---|---|---|---|---|
| 0 | 11558308 | 139.48 | 16.76 | 2.59 |  | 2026-10-01 | monthly |  |
| 1 | 11558307 | 133.96 | 16.21 | 2.6 |  | 2026-09-01 | monthly |  |
| 2 | 11309847 | 129.57 | 15.88 | 2.57 |  | 2026-08-01 | monthly |  |

**`data/raw/fao_prices_9eea3d84_20261207.json`** — 141 records · retrieved 2026-12-07T12:51:08Z · National Average | Wheat (flour) | RETAIL | EGP/Kg

```text
series 9eea3d84-d1d2-42a1-a13c-2706feff1dbc: 141 monthly datapoints; the first ones:
```

|  | id | price_value | price_value_real | price_value_dollar | conversion_factor | date | periodicity | comment |
|---|---|---|---|---|---|---|---|---|
| 0 | 11558290 | 24.18 | 2.91 | 0.45 | 1.0 | 2026-10-01 | monthly |  |
| 1 | 11558289 | 23.91 | 2.89 | 0.46 | 1.0 | 2026-09-01 | monthly |  |
| 2 | 11309829 | 23.66 | 2.9 | 0.47 | 1.0 | 2026-08-01 | monthly |  |

**`data/raw/fao_prices_adc06a33_20261207.json`** — 140 records · retrieved 2026-12-07T12:51:09Z · National Average | Potatoes | RETAIL | EGP/Kg

```text
series adc06a33-3e54-4fae-af95-7d8c2d8417db: 140 monthly datapoints; the first ones:
```

|  | id | price_value | price_value_real | price_value_dollar | conversion_factor | date | periodicity | comment |
|---|---|---|---|---|---|---|---|---|
| 0 | 11558317 | 24.65 | 2.96 | 0.46 | 1.0 | 2026-10-01 | monthly |  |
| 1 | 11558316 | 24.4 | 2.95 | 0.47 | 1.0 | 2026-09-01 | monthly |  |
| 2 | 11309856 | 22.05 | 2.7 | 0.44 | 1.0 | 2026-08-01 | monthly |  |

**`data/raw/fao_prices_b259603c_20261207.json`** — 140 records · retrieved 2026-12-07T12:51:11Z · National Average | Tomatoes | RETAIL | EGP/Kg

```text
series b259603c-1b4b-40d2-925d-5ca0057288df: 140 monthly datapoints; the first ones:
```

|  | id | price_value | price_value_real | price_value_dollar | conversion_factor | date | periodicity | comment |
|---|---|---|---|---|---|---|---|---|
| 0 | 11558320 | 21.67 | 2.6 | 0.4 | 1.0 | 2026-10-01 | monthly |  |
| 1 | 11558319 | 24.94 | 3.02 | 0.48 | 1.0 | 2026-09-01 | monthly |  |
| 2 | 11309859 | 17.06 | 2.09 | 0.34 | 1.0 | 2026-08-01 | monthly |  |

**`data/raw/fao_prices_c24cdc43_20261207.json`** — 132 records · retrieved 2026-12-07T12:51:12Z · National Average | Beef meat | RETAIL | EGP/Kg

```text
series c24cdc43-fea8-4c00-aab2-13b5050c0a74: 132 monthly datapoints; the first ones:
```

|  | id | price_value | price_value_real | price_value_dollar | conversion_factor | date | periodicity | comment |
|---|---|---|---|---|---|---|---|---|
| 0 | 11558305 | 453.04 | 54.44 | 8.42 | 1.0 | 2026-10-01 | monthly |  |
| 1 | 11558304 | 450.26 | 54.49 | 8.74 | 1.0 | 2026-09-01 | monthly |  |
| 2 | 11309844 | 448.84 | 55.03 | 8.91 | 1.0 | 2026-08-01 | monthly |  |

**`data/raw/fao_prices_d674c1f6_20261207.json`** — 69 records · retrieved 2026-12-07T12:51:14Z · National Average | Bananas | RETAIL | EGP/Kg

```text
series d674c1f6-6be4-409a-b3eb-e540cf29caf4: 69 monthly datapoints; the first ones:
```

|  | id | price_value | price_value_real | price_value_dollar | conversion_factor | date | periodicity | comment |
|---|---|---|---|---|---|---|---|---|
| 0 | 11558323 | 40.7 | 4.89 | 0.76 | 1.0 | 2026-10-01 | monthly |  |
| 1 | 11558322 | 40.37 | 4.89 | 0.78 | 1.0 | 2026-09-01 | monthly |  |
| 2 | 11309862 | 39.21 | 4.81 | 0.78 | 1.0 | 2026-08-01 | monthly |  |

**`data/raw/fao_prices_ec7666d0_20261207.json`** — 69 records · retrieved 2026-12-07T12:51:15Z · National Average | Eggs | RETAIL | EGP/1 unit

```text
series ec7666d0-75f7-4199-a9d4-5fa9cdd4f7ef: 69 monthly datapoints; the first ones:
```

|  | id | price_value | price_value_real | price_value_dollar | conversion_factor | date | periodicity | comment |
|---|---|---|---|---|---|---|---|---|
| 0 | 11558311 | 4.44 | 0.53 | 0.08 |  | 2026-10-01 | monthly |  |
| 1 | 11558310 | 4.08 | 0.49 | 0.08 |  | 2026-09-01 | monthly |  |
| 2 | 11309850 | 4.08 | 0.5 | 0.08 |  | 2026-08-01 | monthly |  |

**`data/raw/fao_prices_f8ae2351_20261207.json`** — 14 records · retrieved 2026-12-07T12:51:17Z · National Average | Fish (Tilapia) | RETAIL | EGP/Kg

```text
series f8ae2351-3608-40af-bfa2-cfa7cdb9f4e2: 14 monthly datapoints; the first ones:
```

|  | id | price_value | price_value_real | price_value_dollar | conversion_factor | date | periodicity | comment |
|---|---|---|---|---|---|---|---|---|
| 0 | 6065598 | 37.15 | 10.45 | 2.23 | 1.0 | 2022-04-01 | monthly |  |
| 1 | 6070740 | 31.96 | 9.28 | 2.04 | 1.0 | 2022-03-01 | monthly |  |
| 2 | 6070741 | 29.81 | 8.85 | 1.9 | 1.0 | 2022-02-01 | monthly |  |

**`data/raw/wb_inflation_pct_page1_20261207.json`** — 10 records · retrieved 2026-12-07T12:51:18Z · FP.CPI.TOTL.ZG page 1 of 2 (total 16)

```text
page metadata: {'page': 1, 'pages': 2, 'per_page': 10, 'total': 16, 'sourceid': '2', 'lastupdated': '2026-11-11'}
```

|  | countryiso3code | date | value | unit | obs_status | decimal | indicator.id | indicator.value | country.id | country.value |
|---|---|---|---|---|---|---|---|---|---|---|
| 0 | EGY | 2025 | 14.073514 |  |  | 1 | FP.CPI.TOTL.ZG | Inflation, consumer prices (annual %) | EG | Egypt, Arab Rep. |
| 1 | EGY | 2024 | 28.27059 |  |  | 1 | FP.CPI.TOTL.ZG | Inflation, consumer prices (annual %) | EG | Egypt, Arab Rep. |
| 2 | EGY | 2023 | 33.884776 |  |  | 1 | FP.CPI.TOTL.ZG | Inflation, consumer prices (annual %) | EG | Egypt, Arab Rep. |

**`data/raw/wb_inflation_pct_page2_20261207.json`** — 6 records · retrieved 2026-12-07T12:51:19Z · FP.CPI.TOTL.ZG page 2 of 2 (total 16)

```text
page metadata: {'page': 2, 'pages': 2, 'per_page': 10, 'total': 16, 'sourceid': '2', 'lastupdated': '2026-11-11'}
```

|  | countryiso3code | date | value | unit | obs_status | decimal | indicator.id | indicator.value | country.id | country.value |
|---|---|---|---|---|---|---|---|---|---|---|
| 0 | EGY | 2015 | 10.37049 |  |  | 1 | FP.CPI.TOTL.ZG | Inflation, consumer prices (annual %) | EG | Egypt, Arab Rep. |
| 1 | EGY | 2014 | 10.070215 |  |  | 1 | FP.CPI.TOTL.ZG | Inflation, consumer prices (annual %) | EG | Egypt, Arab Rep. |
| 2 | EGY | 2013 | 9.46972 |  |  | 1 | FP.CPI.TOTL.ZG | Inflation, consumer prices (annual %) | EG | Egypt, Arab Rep. |

**`data/raw/wb_usd_egp_page1_20261207.json`** — 10 records · retrieved 2026-12-07T12:51:21Z · PA.NUS.FCRF page 1 of 2 (total 16)

```text
page metadata: {'page': 1, 'pages': 2, 'per_page': 10, 'total': 16, 'sourceid': '2', 'lastupdated': '2026-11-11'}
```

|  | countryiso3code | date | value | unit | obs_status | decimal | indicator.id | indicator.value | country.id | country.value |
|---|---|---|---|---|---|---|---|---|---|---|
| 0 | EGY | 2025 | 49.227756 |  |  | 2 | PA.NUS.FCRF | Official exchange rate (LCU per US$, period average) | EG | Egypt, Arab Rep. |
| 1 | EGY | 2024 | 45.29926 |  |  | 2 | PA.NUS.FCRF | Official exchange rate (LCU per US$, period average) | EG | Egypt, Arab Rep. |
| 2 | EGY | 2023 | 30.626414 |  |  | 2 | PA.NUS.FCRF | Official exchange rate (LCU per US$, period average) | EG | Egypt, Arab Rep. |

**`data/raw/wb_usd_egp_page2_20261207.json`** — 6 records · retrieved 2026-12-07T12:51:23Z · PA.NUS.FCRF page 2 of 2 (total 16)

```text
page metadata: {'page': 2, 'pages': 2, 'per_page': 10, 'total': 16, 'sourceid': '2', 'lastupdated': '2026-11-11'}
```

|  | countryiso3code | date | value | unit | obs_status | decimal | indicator.id | indicator.value | country.id | country.value |
|---|---|---|---|---|---|---|---|---|---|---|
| 0 | EGY | 2015 | 7.691258 |  |  | 2 | PA.NUS.FCRF | Official exchange rate (LCU per US$, period average) | EG | Egypt, Arab Rep. |
| 1 | EGY | 2014 | 7.077609 |  |  | 2 | PA.NUS.FCRF | Official exchange rate (LCU per US$, period average) | EG | Egypt, Arab Rep. |
| 2 | EGY | 2013 | 6.870325 |  |  | 2 | PA.NUS.FCRF | Official exchange rate (LCU per US$, period average) | EG | Egypt, Arab Rep. |

**`data/raw/wikipedia_subdivisions_20261209.html`** — 27 records · retrieved 2026-12-09T02:48:03Z · Wikipedia governorates page, read from existing cache

```text
HTML page of 509,457 characters; the table it holds, as read by parse_governorates():
```

|  | governorate | governorate_norm | population |
|---|---|---|---|
| 0 | Alexandria | alexandria | 5703824 |
| 1 | Aswan | aswan | 1698201 |
| 2 | Asyut | asyut | 5071485 |

## 3. Stage 5 — Validation of the raw data: the hash check
**Owner:** Member 1 · **Task:** M1-05 · **Requirement:** *"Raw is sacred. Raw files must match the hashes in the manifest; the instructor re-hashes 2 files at the defense."*

**Reads:** `data/raw/MANIFEST.csv` and every file it lists. **Writes:** one log line per file in `logs/pipeline.log`.

Before anything reads the raw data, every file is re-hashed (SHA-256) and compared with the manifest. If one byte changed, or a file is missing, or a manifest path tries to point outside `data/raw/`, the run stops. A `.gitattributes` rule (`data/raw/** -text`) stops git from changing line endings, so the hashes also hold in a fresh clone on Windows.

```python
show_code(hash_mod.hash_check)
run('--stage', 'hash')
```

**Output:**

`src/hash_check.py` — `hash_check()`

````python
def hash_check(raw_dir, manifest_path):
    raw_dir = Path(raw_dir).resolve()
    manifest = pd.read_csv(manifest_path, dtype=str)
    if manifest.empty or manifest['file'].duplicated().any():
        raise ValueError('Manifest must contain unique, non-empty file entries')
    for row in manifest.itertuples(index=False):
        path = (raw_dir / row.file).resolve()
        if not path.is_relative_to(raw_dir):
            raise ValueError(f'Manifest path escapes raw directory: {row.file}')
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != row.sha256:
            raise ValueError(f'Raw hash check failed: {row.file}')
        log.info('hash check OK %s', row.file)
    log.info('hash check passed for %d raw files', len(manifest))
    return manifest
````

```text
2026-12-15T22:39:05Z INFO src.pipeline: pipeline start: hash aggregation=median twist={'type': 'category', 'value': 'Rice'}
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_catalog_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_08db7bb5_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_17177ca0_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_2c900c0c_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_2ff19185_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_3436eca6_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_3a3f076e_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_6b8e500a_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_7f51ebf1_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_835ac6b2_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_9eea3d84_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_adc06a33_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_b259603c_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_c24cdc43_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_d674c1f6_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_ec7666d0_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_f8ae2351_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK wb_inflation_pct_page1_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK wb_inflation_pct_page2_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK wb_usd_egp_page1_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK wb_usd_egp_page2_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK wikipedia_subdivisions_20261209.html
2026-12-15T22:39:05Z INFO src.hash_check: hash check passed for 22 raw files
```

```text
OK: python -m src.pipeline --stage hash
Output files written (1):
  logs/pipeline.log
```

Re-hashing two files by hand, exactly as the instructor does at the defense:

```python
import hashlib
for name in manifest['file'].sample(2, random_state=7):
    actual = hashlib.sha256((P['raw'] / name).read_bytes()).hexdigest()
    expected = manifest.loc[manifest['file'] == name, 'sha256'].item()
    print(f'{name}: {"MATCH" if actual == expected else "DIFFERENT"}  {actual[:16]}…')
```

**Output:**

```text
fao_prices_08db7bb5_20261207.json: MATCH  6231df6e562dc56c…
fao_prices_3436eca6_20261207.json: MATCH  911ba1396ecf3219…
```

## 4. Stage 2 — Integration: reading the raw files
**Owners:** Member 1 (FAO, World Bank), Member 2 (Wikipedia table) · **Tasks:** M1-03, M1-08, M2-02 · **Requirement:** *"Ingestion: read the price export while skipping the description rows … collect every API page until the last one"*.

| Reads | Function | Writes (`data/interim/pipeline/`) | Columns |
|---|---|---|---|
| `fao_catalog_*.json`, `fao_prices_*.json` | `ingest_files()` | `fao_prices.csv`, `raw_provenance.csv` | row_id, series_name, date, price, unit, currency |
| `wb_*_page*.json` | `ingest_api()` | `wb_indicators.csv` | country, year, inflation_pct, usd_egp |
| `wikipedia_subdivisions_*.html` | `parse_governorates()` | `governorates.csv` | governorate, governorate_norm, population |

Why it is written this way:
- **`row_id = "fao-<FAO datapoint id>"`**: unique and stable, so any final row can be traced back to its raw record.
- **Explicit types**: `price` is cast to a number, `date` stays text until Member 3 parses it with an explicit format.
- **World Bank**: the values are nested inside each record, so they are flattened, then the two indicators become columns. The reader also checks that every page from 1 to `pages` is present and no year repeats.
- **Wikipedia**: footnote markers are stripped and `"9,539,673"` becomes an integer.

> **Defense Q1 — Why skip the description rows at the top of the price export, and what goes wrong with column types if you don't?** A file export puts description lines (title, source, date) above the real header. Read as is, pandas takes the first description line as the header and the real header becomes a data row; the price column then mixes text and numbers, so pandas makes it `object` (text): averages fail and dates don't parse. The fix is `skiprows=`/`header=` plus explicit `dtype`. Our FAO data comes from the JSON API, so we go straight to the `datapoints` field and still cast `price` explicitly.

```python
show_code(ingest_files.ingest_files, ingest_api.ingest_api)
```

**Output:**

`src/ingest_files.py` — `ingest_files()`

````python
def ingest_files(cfg, raw_dir, manifest):
    catalog = json.loads(latest_raw(manifest, raw_dir, 'fao_catalog_')[0].read_text(encoding='utf-8'))
    meta = pd.DataFrame([r for r in catalog['results'] if r['iso3_country_code'] == cfg['fao']['country_iso3']])
    meta['series_name'] = (meta['country_name'] + ', ' + meta['market_name'] + ', ' + meta['commodity_name']
                           + ', ' + meta['price_type'].str.title() + ' (' + meta['currency'] + '/' + meta['measure_unit_label'] + ')')
    rows, origins = [], []
    for path in latest_raw(manifest, raw_dir, 'fao_prices_'):
        payload = json.loads(path.read_text(encoding='utf-8'))
        for dp in payload['datapoints']:
            row_id = 'fao-' + str(dp['id'])
            rows.append({'row_id': row_id, 'series_uuid': payload['uuid'], 'date': dp['date'], 'price': dp['price_value']})
            origins.append({'row_id': row_id, 'raw_file': path.name, 'source_id': str(dp['id']), 'series_uuid': payload['uuid']})
    fao = pd.DataFrame(rows).merge(meta[['uuid', 'series_name', 'currency', 'measure_unit_label']],
                                  left_on='series_uuid', right_on='uuid', how='left', validate='many_to_one')
    if fao['series_name'].isna().any() or not fao['row_id'].is_unique:
        raise ValueError('Price snapshots have duplicate IDs or unknown catalog series')
    fao = fao.rename(columns={'measure_unit_label': 'unit'})
    fao['price'] = pd.to_numeric(fao['price'], errors='coerce').astype(float)
    fao = fao[['row_id', 'series_name', 'date', 'price', 'unit', 'currency', 'series_uuid']].sort_values(['series_name', 'date']).reset_index(drop=True)
    page = latest_raw(manifest, raw_dir, cfg['scrape']['cache_prefix'] + '_')[-1]
    gov = parse_governorates(page.read_text(encoding='utf-8'))
    log.info('cached ingestion: FAO=%d governorates=%d; no network requests', len(fao), len(gov))
    return fao, gov, pd.DataFrame(origins)
````

`src/ingest_api.py` — `ingest_api()`

````python
def ingest_api(cfg, raw_dir, manifest):
    records = []
    for key in cfg['worldbank']['indicators']:
        pages, expected = set(), None
        for path in latest_raw(manifest, raw_dir, f'wb_{key}_page'):
            meta, rows = json.loads(path.read_text(encoding='utf-8'))
            if expected is not None and expected != int(meta['pages']):
                raise ValueError(f'Inconsistent page counts for {key}')
            expected = int(meta['pages'])
            page = int(meta['page'])
            if page in pages:
                raise ValueError(f'Duplicate World Bank page: {key} {page}')
            pages.add(page)
            for row in rows or []:
                if row['countryiso3code'] != cfg['fao']['country_iso3']:
                    raise ValueError('World Bank cache contains a different country')
                records.append({'country': row['countryiso3code'], 'year': int(row['date']), 'indicator': key, 'value': row['value']})
        if pages != set(range(1, expected + 1)):
            raise ValueError(f'Missing cached World Bank page for {key}')
        log.info('World Bank %s: checked all %d saved pages', key, expected)
    data = pd.DataFrame(records)
    if data.duplicated(['country', 'year', 'indicator']).any():
        raise ValueError('Duplicate World Bank year/indicator')
    result = data.pivot(index=['country', 'year'], columns='indicator', values='value').reset_index().rename_axis(columns=None)
    return result[['country', 'year', 'inflation_pct', 'usd_egp']].sort_values('year').reset_index(drop=True)
````

```python
show_code(scrape.parse_governorates)
```

**Output:**

`src/scrape.py` — `parse_governorates()`

````python
def parse_governorates(html):
    """
    Parse governorates and population from Wikipedia-style tables.

    Supports:
    - Multi-row headers and colspan attributes.
    - Data rows whose first cell is either <td> or <th scope="row">.
    - Footnotes, commas, and Arabic text handled by _clean_cell().
    - Missing population values such as an em dash.
    """
    soup = BeautifulSoup(html, "lxml")

    for table in soup.find_all("table"):
        trs = table.find_all("tr")

        for header_idx, header in enumerate(trs):
            cells = header.find_all(["th", "td"], recursive=False)

            if not cells:
                continue

            # Find the logical column positions, accounting for colspan.
            heads = []
            logical_col = 0

            for cell in cells:
                heading = re.sub(
                    r"\s+",
                    " ",
                    _clean_cell(cell, drop_arabic=False)
                ).lower().strip()

                heads.append((logical_col, heading))

                try:
                    colspan = int(cell.get("colspan", 1))
                except (ValueError, TypeError):
                    colspan = 1

                logical_col += max(1, colspan)

            governorate_idx = next(
                (
                    idx for idx, heading in heads
                    if heading == "name" or "governorate" in heading
                ),
                None
            )

            population_idx = next(
                (
                    idx for idx, heading in heads
                    if "population" in heading
                ),
                None
            )

            if governorate_idx is None or population_idx is None:
                continue

            rows = []

            for tr in trs[header_idx + 1:]:
                row_cells = tr.find_all(
                    ["td", "th"],
                    recursive=False
                )

                if not row_cells:
                    continue

                # Skip secondary header rows, but keep data rows
                # whose first cell is <th scope="row">.
                is_secondary_header = all(
                    cell.name == "th" and cell.get("scope") != "row"
                    for cell in row_cells
                )

                if is_secondary_header:
                    continue

                if len(row_cells) <= max(
                    governorate_idx,
                    population_idx
                ):
                    continue

                name = _clean_cell(row_cells[governorate_idx])
                population_text = _clean_cell(
                    row_cells[population_idx]
                )

                if not name or re.fullmatch(
                    r"(?i)total|egypt|name|governorate|km",
                    name
                ):
                    continue

                population = to_int(population_text)

                rows.append({
                    "governorate": name,
                    "governorate_norm": normalize_place(name),
                    "population": population
                })

            if rows:
                df = pd.DataFrame(rows)

                df["population"] = pd.array(
                    df["population"],
                    dtype="Int64"
                )

                if df["governorate_norm"].duplicated().any():
                    duplicates = df.loc[
                        df["governorate_norm"].duplicated(keep=False),
                        "governorate"
                    ].tolist()

                    raise ValueError(
                        "Two governorates normalize to the same key: "
                        f"{duplicates}"
                    )

                return df

    raise ValueError(
        "no table with recognizable governorate and population "
        "columns was found."
    )
````

```python
run('--stage', 'ingest')
fao = read(STORE / 'fao_prices.csv'); wb = read(STORE / 'wb_indicators.csv'); gov = read(STORE / 'governorates.csv')
print('fao_prices:', fao.shape, '| price dtype:', fao['price'].dtype, '| series:', fao['series_name'].nunique())
print('wb_indicators:', wb.shape, '| years', wb['year'].min(), '-', wb['year'].max())
print('governorates:', gov.shape)
```

**Output:**

```text
2026-12-15T22:39:05Z INFO src.pipeline: pipeline start: ingest aggregation=median twist={'type': 'category', 'value': 'Rice'}
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_catalog_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_08db7bb5_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_17177ca0_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_2c900c0c_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_2ff19185_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_3436eca6_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_3a3f076e_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_6b8e500a_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_7f51ebf1_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_835ac6b2_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_9eea3d84_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_adc06a33_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_b259603c_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_c24cdc43_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_d674c1f6_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_ec7666d0_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK fao_prices_f8ae2351_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK wb_inflation_pct_page1_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK wb_inflation_pct_page2_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK wb_usd_egp_page1_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK wb_usd_egp_page2_20261207.json
2026-12-15T22:39:05Z INFO src.hash_check: hash check OK wikipedia_subdivisions_20261209.html
2026-12-15T22:39:05Z INFO src.hash_check: hash check passed for 22 raw files
2026-12-15T22:39:06Z INFO src.ingest_files: cached ingestion: FAO=1594 governorates=27; no network requests
2026-12-15T22:39:06Z INFO src.ingest_api: World Bank inflation_pct: checked all 2 saved pages
2026-12-15T22:39:06Z INFO src.ingest_api: World Bank usd_egp: checked all 2 saved pages
```

```text
OK: python -m src.pipeline --stage ingest
Output files written (5):
  data/interim/pipeline/fao_prices.csv
  data/interim/pipeline/governorates.csv
  data/interim/pipeline/raw_provenance.csv
  data/interim/pipeline/wb_indicators.csv
  logs/pipeline.log
```

**`data/interim/pipeline/fao_prices.csv`** — 1,594 rows × 7 columns

|  | row_id | series_name | date | price | unit | currency | series_uuid |
|---|---|---|---|---|---|---|---|
| 0 | fao-6070904 | Egypt, National Average, Bananas, Retail (EGP/Kg) | 2020-10-01 | 14.62 | Kg | EGP | d674c1f6-6be4-409a-b3eb-e540cf29caf4 |
| 1 | fao-6070868 | Egypt, National Average, Bananas, Retail (EGP/Kg) | 2020-11-01 | 13.79 | Kg | EGP | d674c1f6-6be4-409a-b3eb-e540cf29caf4 |
| 2 | fao-6070906 | Egypt, National Average, Bananas, Retail (EGP/Kg) | 2020-12-01 | 12.26 | Kg | EGP | d674c1f6-6be4-409a-b3eb-e540cf29caf4 |

**`data/interim/pipeline/governorates.csv`** — 27 rows × 3 columns

|  | governorate | governorate_norm | population |
|---|---|---|---|
| 0 | Alexandria | alexandria | 5703824 |
| 1 | Aswan | aswan | 1698201 |
| 2 | Asyut | asyut | 5071485 |

**`data/interim/pipeline/raw_provenance.csv`** — 1,594 rows × 4 columns

|  | row_id | raw_file | source_id | series_uuid |
|---|---|---|---|---|
| 0 | fao-11558299 | fao_prices_08db7bb5_20261207.json | 11558299 | 08db7bb5-3790-4429-8072-608c9b07715c |
| 1 | fao-11558298 | fao_prices_08db7bb5_20261207.json | 11558298 | 08db7bb5-3790-4429-8072-608c9b07715c |
| 2 | fao-11309838 | fao_prices_08db7bb5_20261207.json | 11309838 | 08db7bb5-3790-4429-8072-608c9b07715c |

**`data/interim/pipeline/wb_indicators.csv`** — 16 rows × 4 columns

|  | country | year | inflation_pct | usd_egp |
|---|---|---|---|---|
| 0 | EGY | 2010 | 11.2651882653185 | 5.6219429176105 |
| 1 | EGY | 2011 | 10.0649259874818 | 5.93282765151515 |
| 2 | EGY | 2012 | 7.11172943343082 | 6.05605833333333 |

```text
fao_prices: (1594, 7) | price dtype: float64 | series: 16
wb_indicators: (16, 4) | years 2010 - 2025
governorates: (27, 3)
```

## 5. Stage 1 — Discovery: profiling with real numbers
**Owner:** Member 1 · **Task:** M1-10 · **Requirement:** *"data_quality_report.md — profiling: missingness, duplicates, ranges, plots"*, *"Quality report with real numbers"*.

**Written by:** `member1_wrangling.ipynb` → `reports/data_quality_report.md` + `fig_profile_missing_months.png`, `fig_profile_wb_indicators.png`.

The numbers below are recomputed here from the ingested tables, so they can be checked against the report.

```python
fao_dates = pd.to_datetime(fao['date'], format='%Y-%m-%d')
per_series = (fao.assign(month=fao_dates.dt.to_period('M')).groupby('series_name')['month']
              .agg(first='min', last='max', months_with_price='nunique'))
per_series['missing_months'] = [(l - f).n + 1 for f, l in zip(per_series['first'], per_series['last'])] - per_series['months_with_price']
profile = pd.DataFrame({
    'rows': [len(fao), len(wb), len(gov)],
    'missing cells': [int(fao.isna().sum().sum()), int(wb.isna().sum().sum()), int(gov.isna().sum().sum())],
    'duplicate rows': [int(fao.duplicated().sum()), int(wb.duplicated().sum()), int(gov.duplicated().sum())],
}, index=['FAO prices', 'World Bank', 'Wikipedia governorates'])
display(profile)
print(f"FAO: {int(per_series['missing_months'].sum())} missing months inside {int((per_series['missing_months'] > 0).sum())} of {len(per_series)} series;",
      'units:', fao['unit'].value_counts().to_dict(), '| price range', fao['price'].min(), '-', fao['price'].max())
show_fig(P['figures'] / 'fig_profile_missing_months.png')
```

**Output:**

|  | rows | missing cells | duplicate rows |
|---|---|---|---|
| FAO prices | 1594 | 0 | 0 |
| World Bank | 16 | 0 | 0 |
| Wikipedia governorates | 27 | 0 | 0 |

```text
FAO: 47 missing months inside 13 of 16 series; units: {'Kg': 1205, 'Liter': 203, '1 unit': 186} | price range 1.56 - 453.04
Figure file: reports/figures/fig_profile_missing_months.png
```

![fig_profile_missing_months.png](../reports/figures/fig_profile_missing_months.png)

## 6. Stage 3 — Cleaning
**Owner:** Member 2 · **Tasks:** M2-03 … M2-14 · **Requirements:** *"convert every price to one unit per commodity, flag extreme prices per commodity, keep retail and wholesale series apart"*, *"split each series name into market, commodity and price type; normalize place names"*, *"Rejected is not deleted"*.

**Reads:** `fao_prices.csv`, `governorates.csv`. **Writes:** `prices_clean.csv`, `data/rejected/rejected_*.csv` (each with a `reject_reason`), `cleaning_changelog.csv`, `series_breakdown.csv`, `unit_conversion.csv`, `market_match_review.csv`, `row_cleaning_audit.csv`.

### 6a. Text features (`src/text_features.py`)
- `parse_series_name()` splits `"Egypt, National Average, Wheat (flour), Retail (EGP/Kg)"` with one regular expression. The commodity is matched **lazily up to `", Retail ("`**, so brackets and commas inside it don't break the split. A name that doesn't fit raises an error, so the row is rejected with a reason instead of guessed.
- `normalize_place()` lowercases, removes footnotes, the word "Governorate", `Al-`/`El-` prefixes and Arabic marks, and unifies known spellings (`Fayoum` → `faiyum`).
- `fuzzy_match()` scores names with `difflib`: ≥ 0.90 is accepted automatically, 0.75–0.90 goes to a person to review, lower is no match.

> **Defense Q2 — How did you split a series name? Show one that was hard.** `Egypt, National Average, Wheat (flour), Retail (EGP/Kg)`: a naive `split("(")` cuts at "(flour)". The regex anchors on the price type and the `(CUR/unit)` block at the end, so the commodity keeps its brackets. `"Eggs … (EGP/1 unit)"` is another hard case (a space and a digit in the unit).

```python
show_code(text_features.parse_series_name, text_features.normalize_place, text_features.fuzzy_match)
for name in ['Egypt, National Average, Wheat (flour), Retail (EGP/Kg)', 'Egypt, National Average, Eggs, Retail (EGP/1 unit)']:
    print(name, '->', text_features.parse_series_name(name))
for place in ['Al-Fayoum Governorate', 'El Minya', 'Kafr El Sheikh[3]']:
    print(repr(place), '->', repr(text_features.normalize_place(place)))
```

**Output:**

`src/text_features.py` — `parse_series_name()`

````python
def parse_series_name(name):
    """Split a series name into its parts. Raises ValueError when the pattern does not fit,
    so the caller can reject the row with a reason instead of guessing."""
    m = SERIES_RE.match(str(name))
    if not m:
        raise ValueError(f"series name does not match the pattern: {name!r}")
    d = {k: re.sub(r"\s+", " ", v).strip() for k, v in m.groupdict().items()}
    d["price_type"] = d["price_type"].title()      # Retail / Wholesale
    d["currency"] = d["currency"].upper()
    return d
````

`src/text_features.py` — `normalize_place()`

````python
def normalize_place(text):
    """Key used to match a market name to a governorate name.

    lowercase -> accents/Arabic marks removed -> footnote markers [1] removed ->
    the word "Governorate" removed -> leading "Al-"/"El-" removed from every word ->
    punctuation to spaces -> known spelling variants unified.
    """
    if text is None or (isinstance(text, float) and math.isnan(text)):
        return ""
    s = normalize_arabic(text).casefold()
    s = re.sub(r"[\u2010-\u2015\u2212]", "-", s)                   # every dash type -> "-"
    s = re.sub(r"\[[^\]]*\]", " ", s)                              # footnote markers
    s = re.sub(r"\bgovernorate\b|محافظه", " ", s)
    s = re.sub(r"\b(?:al|el)[\s\-]+(?=\w)", "", s)                 # Al-Minya, El Minya -> minya
    s = re.sub(r"(?<!\w)ال(?=\w)", "", s)                          # Arabic definite article
    s = re.sub(r"[^\w\s]|_", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return SPELLING.get(s, s)
````

`src/text_features.py` — `fuzzy_match()`

````python
def fuzzy_match(name_norm, candidates, threshold=0.90, review_low=0.75):
    """Best candidate for an already-normalized name.

    Returns (best_candidate, score, status) with status
      "match"     score >= threshold      (accepted automatically)
      "review"    review_low <= score     (a person decides; saved in market_match_review.csv)
      "no_match"  below review_low
    An exact match always scores 1.0.
    """
    best, score = None, 0.0
    for c in candidates:
        s = 1.0 if c == name_norm else similarity(name_norm, c)
        if s > score:
            best, score = c, s
    if best is None or score < review_low:
        return best, round(score, 3), "no_match"
    return best, round(score, 3), ("match" if score >= threshold else "review")
````

```text
Egypt, National Average, Wheat (flour), Retail (EGP/Kg) -> {'country': 'Egypt', 'market': 'National Average', 'commodity': 'Wheat (flour)', 'price_type': 'Retail', 'currency': 'EGP', 'unit': 'Kg'}
Egypt, National Average, Eggs, Retail (EGP/1 unit) -> {'country': 'Egypt', 'market': 'National Average', 'commodity': 'Eggs', 'price_type': 'Retail', 'currency': 'EGP', 'unit': '1 unit'}
'Al-Fayoum Governorate' -> 'faiyum'
'El Minya' -> 'minya'
'Kafr El Sheikh[3]' -> 'kafr sheikh'
```

### 6b. The cleaning steps (`src/clean.py`)
In order: parse names → reject missing / non-positive prices and missing dates → normalize and fuzzy-match markets → one standard unit per commodity (rows without a conversion rule are rejected) → remove duplicates on **(market, commodity, price_type, date)** → flag extreme prices with the IQR rule (factor 1.5 from config) **without deleting them**. Every step writes a line to the change log; the function ends with `assert raw rows == clean rows + rejected rows`.

> **Defense Q5 — Why keep retail and wholesale prices in separate series?** They are different prices of the same good (a wholesale price is the trader's price, retail is the shopper's). Mixed in one series, a month with only wholesale data looks like a price drop. That is why `price_type` is part of every key (`KEY` in `clean.py`): dedup, extremes and the monthly table never mix them.

```python
show_code(clean_mod.clean)
```

**Output:**

`src/clean.py` — `clean()`

````python
def clean(fao, cfg, gov=None, previous_review=None):
    """Run every cleaning step on the FAO table. See the module docstring for the outputs."""
    c = cfg["cleaning"]
    raw_cols = list(fao.columns)
    raw_rows = len(fao)
    assert fao["row_id"].is_unique, "row_id must be unique at ingestion (M2-14)"
    df = fao.copy()
    rejected, changes = {}, []

    def note(step, column, rule, affected, before="", after=""):
        changes.append({"step": step, "column": column, "rule": rule, "rows_affected": int(affected),
                        "before_example": before, "after_example": after})
        log.info("clean %-22s %-12s rows affected: %d", step, column, affected)

    # 1. parse series names (M2-03) ------------------------------------------------------------
    parsed, series_rows = {}, []
    for name in sorted(df["series_name"].dropna().unique()):
        try:
            p = parse_series_name(name)
            parsed[name] = p
            series_rows.append({"series_name": name, **p, "parse_ok": True, "hard_case": is_hard_series(p)})
        except ValueError:
            series_rows.append({"series_name": name, "parse_ok": False, "hard_case": True})
    series_table = pd.DataFrame(series_rows)
    ok = df["series_name"].isin(parsed)
    df = _reject(df, ~ok, "unparsed_series", "series name does not match the pattern", rejected, raw_cols)
    note("parse_series_name", "series_name", "split into country, market, commodity, price_type, currency, unit",
         int((~ok).sum()), df["series_name"].iloc[0] if len(df) else "",
         str(parsed[df["series_name"].iloc[0]]) if len(df) else "")
    for col in ["market", "commodity", "price_type", "currency", "unit"]:
        df[col + "_p"] = df["series_name"].map(lambda s, col=col: parsed[s][col])

    # 2. missing values (written policy: reject, never fill) ----------------------------------
    df["price"] = pd.to_numeric(df["price"], errors="coerce")
    n_before = len(df)
    df = _reject(df, df["price"].isna(), "missing_values", "missing price", rejected, raw_cols)
    note("missing_price", "price", "row with no numeric price is rejected, not filled", n_before - len(df))
    n_before = len(df)
    df = _reject(df, df["price"] <= 0, "missing_values", "non-positive price", rejected, raw_cols)
    note("non_positive_price", "price", "price <= 0 is rejected", n_before - len(df))
    n_before = len(df)
    df = _reject(df, df["date"].isna() | (df["date"].astype("string").str.strip() == ""),
                 "missing_values", "missing date", rejected, raw_cols)
    note("missing_date", "date", "row with no date cannot be placed in a month and is rejected", n_before - len(df))

    # 3. text normalisation + matching market names to governorates (M2-04, M2-06) ---------------
    df["market"] = df["market_p"]
    df["market_norm"] = df["market"].map(normalize_place)
    df["commodity"] = df["commodity_p"]
    df["price_type"] = df["price_type_p"]                       # "Retail" / "Wholesale" kept apart
    changed = df["market"].str.casefold() != df["market_norm"]
    note("normalize_place", "market_norm", "lowercase, drop Al-/El-/Governorate, unify spellings (counts rows whose key differs from the lowercased name)",
         changed.sum(), df["market"].iloc[0] if len(df) else "", df["market_norm"].iloc[0] if len(df) else "")
    match_review = match_markets(df["market_norm"], gov, c["fuzzy_threshold"], c["fuzzy_review_low"], previous_review)
    accepted = {}
    for _, r in match_review.iterrows():
        if r["reviewer_decision"].strip().lower() == "accept" and r["best_candidate"]:
            accepted[r["market_norm"]] = r["best_candidate"]            # a person said yes
        elif r["status"] == "match":
            accepted[r["market_norm"]] = r["best_candidate"]            # score >= threshold
    remap = df["market_norm"].map(accepted)
    n_remap = int((remap.notna() & (remap != df["market_norm"])).sum())
    ex = next(((k, v) for k, v in accepted.items() if k != v), ("", ""))
    df["market_norm"] = remap.fillna(df["market_norm"])
    note("fuzzy_match_market", "market_norm", f"similarity >= {c['fuzzy_threshold']} (or reviewed 'accept') "
         "-> governorate key", n_remap, ex[0], ex[1])

    # 4. one standard unit per commodity (M2-07) --------------------------------------------------
    rules = {k: tuple(v) for k, v in c["unit_rules"].items()}
    bad_unit = ~df["unit_p"].isin(rules) | (df["currency_p"] != c["allowed_currency"])
    n_before = len(df)
    df = _reject(df, bad_unit, "bad_unit", "no conversion rule for this unit or currency", rejected, raw_cols)
    note("reject_no_rule", "unit", f"unit not in unit_rules or currency != {c['allowed_currency']}", n_before - len(df))
    df["factor"] = df["unit_p"].map(lambda u: rules[u][1])
    df["std_unit"] = df["currency_p"] + "/" + df["unit_p"].map(lambda u: rules[u][0])
    df["price_std"] = (df["price"] * df["factor"]).round(4)
    unit_table = (df.groupby(["commodity", "unit_p", "currency_p", "std_unit", "factor"], as_index=False)
                  .size().rename(columns={"unit_p": "source_unit", "currency_p": "currency", "size": "rows"}))
    moved = df["factor"] != 1
    note("convert_units", "price_std", "price_std = price x factor from unit_rules", moved.sum(),
         "n/a: every source unit already equals its standard unit" if not moved.any() else "",
         "")

    # 5. duplicates: same market, commodity, price type and date (M2-11) ---------------------------
    df = df.sort_values(KEY + ["row_id"]).reset_index(drop=True)
    dup = df.duplicated(KEY, keep="first")
    kept = df.groupby(KEY)["row_id"].transform("first")
    n_before = len(df)
    df = _reject(df, dup, "duplicates", "duplicate of " + kept.astype(str), rejected, raw_cols)
    note("deduplicate", "row", "same " + "+".join(KEY) + ": keep the lowest row_id, reject the rest",
         n_before - len(df))

    # 6. extreme prices: flag, never delete (M2-08) --------------------------------------------------
    q1 = df.groupby(GROUP)["price_std"].transform(lambda s: s.quantile(0.25))
    q3 = df.groupby(GROUP)["price_std"].transform(lambda s: s.quantile(0.75))
    k = c["iqr_factor"]
    df["is_extreme"] = (df["price_std"] < q1 - k * (q3 - q1)) | (df["price_std"] > q3 + k * (q3 - q1))
    first = df[df["is_extreme"]].head(1)
    note("flag_extreme", "is_extreme", f"outside [Q1 - {k}*IQR, Q3 + {k}*IQR] per {' + '.join(GROUP)}; flagged only",
         df["is_extreme"].sum(), f"{first['price_std'].iloc[0]} {first['std_unit'].iloc[0]}" if len(first) else "",
         "is_extreme = True" if len(first) else "")

    # 7. result + reconciliation -------------------------------------------------------------------
    prices = df[CLEAN_COLS].sort_values(["market_norm", "commodity", "price_type", "date"]).reset_index(drop=True)
    rej = {}
    for bucket in ["unparsed_series", "missing_values", "bad_unit", "duplicates"]:      # always the same four files
        parts = rejected.get(bucket)
        rej[bucket] = (pd.concat(parts, ignore_index=True) if parts
                       else pd.DataFrame(columns=raw_cols + ["reject_reason"]))
    n_rej = sum(len(v) for v in rej.values())
    assert raw_rows == len(prices) + n_rej, f"raw {raw_rows} != clean {len(prices)} + rejected {n_rej}"
    assert prices["row_id"].is_unique
    assert not prices.duplicated(KEY).any()
    log.info("clean done: raw %d = clean %d + rejected %d", raw_rows, len(prices), n_rej)
    return CleanResult(prices, rej, pd.DataFrame(changes), series_table, unit_table, match_review, raw_rows)
````

```python
run('--stage', 'clean')
prices_clean = read(STORE / 'prices_clean.csv')
rejected = {p.stem: len(read(p)) for p in sorted((STORE / 'rejected').glob('*.csv'))}
print(f'raw {len(fao)} = clean {len(prices_clean)} + rejected {sum(rejected.values())}  ->', rejected)
print('extreme prices flagged (kept):', int(prices_clean['is_extreme'].astype(str).eq('True').sum()))
display(read(P['pipeline_reports'] / 'cleaning_changelog.csv'))
display(read(STORE / 'unit_conversion.csv'))
display(read(STORE / 'market_match_review.csv'))
```

**Output:**

```text
2026-12-15T22:39:06Z INFO src.pipeline: pipeline start: clean aggregation=median twist={'type': 'category', 'value': 'Rice'}
2026-12-15T22:39:06Z INFO member2: clean parse_series_name      series_name  rows affected: 0
2026-12-15T22:39:06Z INFO member2: clean missing_price          price        rows affected: 0
2026-12-15T22:39:06Z INFO member2: clean non_positive_price     price        rows affected: 0
2026-12-15T22:39:06Z INFO member2: clean missing_date           date         rows affected: 0
2026-12-15T22:39:06Z INFO member2: clean normalize_place        market_norm  rows affected: 0
2026-12-15T22:39:06Z INFO member2: clean fuzzy_match_market     market_norm  rows affected: 0
2026-12-15T22:39:06Z INFO member2: clean reject_no_rule         unit         rows affected: 0
2026-12-15T22:39:06Z INFO member2: clean convert_units          price_std    rows affected: 0
2026-12-15T22:39:06Z INFO member2: clean deduplicate            row          rows affected: 0
2026-12-15T22:39:06Z INFO member2: clean flag_extreme           is_extreme   rows affected: 54
2026-12-15T22:39:06Z INFO member2: clean done: raw 1594 = clean 1594 + rejected 0
```

```text
OK: python -m src.pipeline --stage clean
Output files written (11):
  data/interim/pipeline/market_match_review.csv
  data/interim/pipeline/prices_clean.csv
  data/interim/pipeline/rejected/rejected_bad_unit.csv
  data/interim/pipeline/rejected/rejected_duplicates.csv
  data/interim/pipeline/rejected/rejected_missing_values.csv
  data/interim/pipeline/rejected/rejected_unparsed_series.csv
  data/interim/pipeline/row_cleaning_audit.csv
  data/interim/pipeline/series_breakdown.csv
  data/interim/pipeline/unit_conversion.csv
  logs/pipeline.log
  reports/pipeline/cleaning_changelog.csv
```

**`data/interim/pipeline/market_match_review.csv`** — 1 rows × 6 columns

|  | market_norm | best_candidate | score | status | auto_decision | reviewer_decision |
|---|---|---|---|---|---|---|
| 0 | national average |  |  | national | national (no governorate) |  |

**`data/interim/pipeline/prices_clean.csv`** — 1,594 rows × 9 columns

|  | row_id | market | market_norm | commodity | price_type | date | price_std | std_unit | is_extreme |
|---|---|---|---|---|---|---|---|---|---|
| 0 | fao-6070904 | National Average | national average | Bananas | Retail | 2020-10-01 | 14.62 | EGP/kg | False |
| 1 | fao-6070868 | National Average | national average | Bananas | Retail | 2020-11-01 | 13.79 | EGP/kg | False |
| 2 | fao-6070906 | National Average | national average | Bananas | Retail | 2020-12-01 | 12.26 | EGP/kg | False |

**`data/interim/pipeline/rejected/rejected_bad_unit.csv`** — 0 rows × 8 columns

```text
(no rows) columns: row_id, series_name, date, price, unit, currency, series_uuid, reject_reason
```

**`data/interim/pipeline/rejected/rejected_duplicates.csv`** — 0 rows × 8 columns

```text
(no rows) columns: row_id, series_name, date, price, unit, currency, series_uuid, reject_reason
```

**`data/interim/pipeline/rejected/rejected_missing_values.csv`** — 0 rows × 8 columns

```text
(no rows) columns: row_id, series_name, date, price, unit, currency, series_uuid, reject_reason
```

**`data/interim/pipeline/rejected/rejected_unparsed_series.csv`** — 0 rows × 8 columns

```text
(no rows) columns: row_id, series_name, date, price, unit, currency, series_uuid, reject_reason
```

**`data/interim/pipeline/row_cleaning_audit.csv`** — 1,594 rows × 6 columns

|  | row_id | steps_evaluated | outcome | price_changed | extreme_flagged | changelog |
|---|---|---|---|---|---|---|
| 0 | fao-6070904 | parse_series_name\|missing_price\|non_positive_price\|missing_date\|normalize_pl... | retained | False | False | reports/pipeline/cleaning_changelog.csv |
| 1 | fao-6070868 | parse_series_name\|missing_price\|non_positive_price\|missing_date\|normalize_pl... | retained | False | False | reports/pipeline/cleaning_changelog.csv |
| 2 | fao-6070906 | parse_series_name\|missing_price\|non_positive_price\|missing_date\|normalize_pl... | retained | False | False | reports/pipeline/cleaning_changelog.csv |

**`data/interim/pipeline/series_breakdown.csv`** — 16 rows × 9 columns

|  | series_name | country | market | commodity | price_type | currency | unit | parse_ok | hard_case |
|---|---|---|---|---|---|---|---|---|---|
| 0 | Egypt, National Average, Bananas, Retail (EGP/Kg) | Egypt | National Average | Bananas | Retail | EGP | Kg | True | False |
| 1 | Egypt, National Average, Beef meat, Retail (EGP/Kg) | Egypt | National Average | Beef meat | Retail | EGP | Kg | True | False |
| 2 | Egypt, National Average, Chicken, Retail (EGP/1 unit) | Egypt | National Average | Chicken | Retail | EGP | 1 unit | True | True |

**`data/interim/pipeline/unit_conversion.csv`** — 16 rows × 6 columns

|  | commodity | source_unit | currency | std_unit | factor | rows |
|---|---|---|---|---|---|---|
| 0 | Bananas | Kg | EGP | EGP/kg | 1.0 | 69 |
| 1 | Beef meat | Kg | EGP | EGP/kg | 1.0 | 132 |
| 2 | Chicken | 1 unit | EGP | EGP/unit | 1.0 | 117 |

**`reports/pipeline/cleaning_changelog.csv`** — 10 rows × 6 columns

|  | step | column | rule | rows_affected | before_example | after_example |
|---|---|---|---|---|---|---|
| 0 | parse_series_name | series_name | split into country, market, commodity, price_type, currency, unit | 0 | Egypt, National Average, Bananas, Retail (EGP/Kg) | {'country': 'Egypt', 'market': 'National Average', 'commodity': 'Bananas', '... |
| 1 | missing_price | price | row with no numeric price is rejected, not filled | 0 |  |  |
| 2 | non_positive_price | price | price <= 0 is rejected | 0 |  |  |

```text
raw 1594 = clean 1594 + rejected 0  -> {'rejected_bad_unit': 0, 'rejected_duplicates': 0, 'rejected_missing_values': 0, 'rejected_unparsed_series': 0}
extreme prices flagged (kept): 54
```

|  | step | column | rule | rows_affected | before_example | after_example |
|---|---|---|---|---|---|---|
| 0 | parse_series_name | series_name | split into country, market, commodity, price_type, currency, unit | 0 | Egypt, National Average, Bananas, Retail (EGP/Kg) | {'country': 'Egypt', 'market': 'National Average', 'commodity': 'Bananas', '... |
| 1 | missing_price | price | row with no numeric price is rejected, not filled | 0 |  |  |
| 2 | non_positive_price | price | price <= 0 is rejected | 0 |  |  |
| 3 | missing_date | date | row with no date cannot be placed in a month and is rejected | 0 |  |  |
| 4 | normalize_place | market_norm | lowercase, drop Al-/El-/Governorate, unify spellings (counts rows whose key ... | 0 | National Average | national average |
| 5 | fuzzy_match_market | market_norm | similarity >= 0.9 (or reviewed 'accept') -> governorate key | 0 |  |  |
| 6 | reject_no_rule | unit | unit not in unit_rules or currency != EGP | 0 |  |  |
| 7 | convert_units | price_std | price_std = price x factor from unit_rules | 0 | n/a: every source unit already equals its standard unit |  |
| 8 | deduplicate | row | same market_norm+commodity+price_type+date: keep the lowest row_id, reject t... | 0 |  |  |
| 9 | flag_extreme | is_extreme | outside [Q1 - 1.5*IQR, Q3 + 1.5*IQR] per commodity + price_type; flagged only | 54 | 10.78 EGP/L | is_extreme = True |

|  | commodity | source_unit | currency | std_unit | factor | rows |
|---|---|---|---|---|---|---|
| 0 | Bananas | Kg | EGP | EGP/kg | 1.0 | 69 |
| 1 | Beef meat | Kg | EGP | EGP/kg | 1.0 | 132 |
| 2 | Chicken | 1 unit | EGP | EGP/unit | 1.0 | 117 |
| 3 | Cottonseed oil | Liter | EGP | EGP/L | 1.0 | 85 |
| 4 | Eggs | 1 unit | EGP | EGP/unit | 1.0 | 69 |
| 5 | Fish (Tilapia) | Kg | EGP | EGP/kg | 1.0 | 14 |
| 6 | Milk | Liter | EGP | EGP/L | 1.0 | 118 |
| 7 | Onions | Kg | EGP | EGP/kg | 1.0 | 57 |
| 8 | Oranges (Navel) | Kg | EGP | EGP/kg | 1.0 | 43 |
| 9 | Potatoes | Kg | EGP | EGP/kg | 1.0 | 140 |
| 10 | Rice (packaged) | Kg | EGP | EGP/kg | 1.0 | 118 |
| 11 | Rice (unpackaged) | Kg | EGP | EGP/kg | 1.0 | 141 |
| 12 | Sugar | Kg | EGP | EGP/kg | 1.0 | 141 |
| 13 | Tomatoes | Kg | EGP | EGP/kg | 1.0 | 140 |
| 14 | Wheat | Kg | EGP | EGP/kg | 1.0 | 69 |
| 15 | Wheat (flour) | Kg | EGP | EGP/kg | 1.0 | 141 |

|  | market_norm | best_candidate | score | status | auto_decision | reviewer_decision |
|---|---|---|---|---|---|---|
| 0 | national average |  |  | national | national (no governorate) |  |

**Missing-value policy (M2-10):** empty or non-positive prices are rejected with a reason and never filled; **missing months stay missing** (47 months across 13 series), because a filled gap would invent prices exactly where the source had none.

```python
show_md(ROOT / 'reports' / 'missing_value_policy.md')
```

**Output:**

```text
Report file: reports/missing_value_policy.md
```

### Missing-value policy (M2-10)

Stage 3 — **Cleaning**. Generated by `member2_wrangling.ipynb`; do not edit by hand. Generated: 2026-12-09 00:37 UTC

There are two kinds of missing data in the FAO prices, and they get different treatment.

| Kind | What it is in this snapshot | Policy | Why |
|---|---|---|---|
| **Empty value** (a row whose price or date is empty, or not above zero) | 0 rows | **Rejected** to `data/rejected/rejected_missing_values.csv` with a `reject_reason`; never filled | A made-up price looks like a real observation and would feed the median and the year-over-year change. The row stays traceable. |
| **Missing month** (the series simply has no row for a month between its first and last observation) | **47** months across **13** of 16 series (share of expected months: 2.9%) | **Left missing.** Not interpolated, not carried forward | A gap is not an observation. Filling it would invent prices in exactly the months where the source had none. The monthly table keeps the gap and the line chart shows it as a break (Defense Q6). |
| **Series that stopped** (last observation long before the latest month) | Cottonseed oil (last 2022-10), Fish (Tilapia) (last 2022-04), Oranges (Navel) (last 2025-04) | **Kept as they are**; nothing is extended | Their last real month is the last month we know. |
| **World Bank empty values** | handled by Member 1 (kept as missing, counted in the log) | unchanged | Recent years are published late. |

What is dropped, and only that: unparseable series names, missing/non-positive prices, missing dates, units/currencies without a conversion rule, and duplicates. All are saved in `data/rejected/` (current counts: {'unparsed_series': 0, 'missing_values': 0, 'bad_unit': 0, 'duplicates': 0}).


## 7. Stage 2 — Integration: joining the sources
**Owner:** Member 1 · **Tasks:** M1-11, M1-12, M1-13, M1-14 · **Requirements:** *"attach a governorate to each market (national series stay "national") and attach yearly inflation and the exchange rate by year"*, *"Every merge checks key cardinality and match counts, with row counts before and after"*.

**Reads:** `prices_clean.csv`, `governorates.csv`, `wb_indicators.csv`. **Writes:** `merged.csv`, `reports/pipeline/merge_counts.csv`, `reports/pipeline/integration_report.md`.

| Merge | Key | Check | Why |
|---|---|---|---|
| 1. market → governorate | `market_norm = governorate_norm` | `validate="many_to_one"` | A governorate listed twice would multiply price rows; pandas raises instead |
| 2. year → World Bank (main) | `year = year` | `validate="many_to_one"`, `indicator=True`, row counts asserted | Counts rows found in both, only prices, only World Bank |

National-average series get governorate `"national"`. The function raises an error if the number of price rows changes.

```python
show_code(integrate_mod.integrate)
run('--stage', 'integrate')
merged = read(STORE / 'merged.csv')
print('merged.csv:', merged.shape, '| governorate values:', merged['governorate'].value_counts().to_dict())
print('years without World Bank data:', sorted(merged.loc[merged['inflation_pct'].isna(), 'year'].unique()))
show_fig(P['figures'] / 'fig_m3_merge_matches.png', width=600)
```

**Output:**

`src/integrate.py` — `integrate()`

````python
def integrate(prices, gov, wb, date_formats):
    from src.transform import parse_dates

    first = prices.merge(gov[['governorate', 'governorate_norm']], left_on='market_norm', right_on='governorate_norm',
                         how='left', validate='many_to_one', indicator=True)
    national = first['market_norm'].str.contains('national', na=False)
    first.loc[national, 'governorate'] = 'national'
    matched = first['_merge'].eq('both')
    counts = [{'merge': 'market -> governorate', 'before': len(prices), 'right_rows': len(gov), 'after': len(first),
               'both': int(matched.sum()), 'left_only': int((~matched).sum()),
               'right_only': int((~gov['governorate_norm'].isin(prices['market_norm'])).sum()), 'cardinality': 'many_to_one'}]
    dates, _ = parse_dates(first['date'], date_formats)
    first['year'] = dates.dt.year.astype('Int64')
    first = first.drop(columns=['_merge', 'governorate_norm'])
    joined = first.merge(wb[['year', 'inflation_pct', 'usd_egp']], on='year', how='outer', validate='many_to_one', indicator=True)
    main = joined['_merge'].value_counts()
    result = joined.loc[joined['_merge'].ne('right_only')].drop(columns='_merge')
    counts.append({'merge': 'year -> World Bank (main)', 'before': len(first), 'right_rows': len(wb), 'after': len(result),
                   'both': int(main.get('both', 0)), 'left_only': int(main.get('left_only', 0)),
                   'right_only': int(main.get('right_only', 0)), 'cardinality': 'many_to_one'})
    if len(prices) != len(result):
        raise ValueError('Integration changed the number of price rows')
    for c in counts:
        log.info('merge %s: %d -> %d; both=%d left_only=%d right_only=%d', c['merge'], c['before'], c['after'], c['both'], c['left_only'], c['right_only'])
    return result.sort_values(['market_norm', 'commodity', 'price_type', 'date']).reset_index(drop=True), pd.DataFrame(counts)
````

```text
2026-12-15T22:39:06Z INFO src.pipeline: pipeline start: integrate aggregation=median twist={'type': 'category', 'value': 'Rice'}
2026-12-15T22:39:06Z INFO src.integrate: merge market -> governorate: 1594 -> 1594; both=0 left_only=1594 right_only=27
2026-12-15T22:39:06Z INFO src.integrate: merge year -> World Bank (main): 1594 -> 1594; both=1464 left_only=130 right_only=5
```

```text
OK: python -m src.pipeline --stage integrate
Output files written (4):
  data/interim/pipeline/merged.csv
  logs/pipeline.log
  reports/pipeline/integration_report.md
  reports/pipeline/merge_counts.csv
```

**`data/interim/pipeline/merged.csv`** — 1,594 rows × 13 columns

|  | row_id | market | market_norm | commodity | price_type | date | price_std | std_unit | is_extreme | governorate | year | inflation_pct | usd_egp |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | fao-6070904 | National Average | national average | Bananas | Retail | 2020-10-01 | 14.62 | EGP/kg | False | national | 2020 | 5.04493288977538 | 15.7591729166666 |
| 1 | fao-6070868 | National Average | national average | Bananas | Retail | 2020-11-01 | 13.79 | EGP/kg | False | national | 2020 | 5.04493288977538 | 15.7591729166666 |
| 2 | fao-6070906 | National Average | national average | Bananas | Retail | 2020-12-01 | 12.26 | EGP/kg | False | national | 2020 | 5.04493288977538 | 15.7591729166666 |

**`reports/pipeline/integration_report.md`** — 10 lines; the first ones:

```text
# Offline integration run

Both joins check many_to_one cardinality. Original Member 1 integration report is preserved.

merge,before,right_rows,after,both,left_only,right_only,cardinality
```

**`reports/pipeline/merge_counts.csv`** — 2 rows × 8 columns

|  | merge | before | right_rows | after | both | left_only | right_only | cardinality |
|---|---|---|---|---|---|---|---|---|
| 0 | market -> governorate | 1594 | 27 | 1594 | 0 | 1594 | 27 | many_to_one |
| 1 | year -> World Bank (main) | 1594 | 16 | 1594 | 1464 | 130 | 5 | many_to_one |

```text
merged.csv: (1594, 13) | governorate values: {'national': 1594}
years without World Bank data: [np.int64(2026)]
Figure file: reports/figures/fig_m3_merge_matches.png
```

![fig_m3_merge_matches.png](../reports/figures/fig_m3_merge_matches.png)

**Result:** every FAO Egypt series is a *National Average*, so all 1,594 rows get `"national"` (no city market exists to match). In the main merge, **1,464** rows match a World Bank year; **130** rows from 2026 have no World Bank value yet (kept, left empty); **5** World Bank years (2010–2014) have no prices. Member 1's full integration report:

```python
show_md(ROOT / 'reports' / 'integration_report.md')
```

**Output:**

```text
Report file: reports/integration_report.md
```

### Integration report (M1-13)

Stage 2 — **Integration**. Generated by `member1_wrangling.ipynb`; do not edit by hand.

Generated: 2026-12-09 03:16 UTC

#### Inputs

- Prices: data/interim/prices_clean.csv (Member 2) — 1594 rows
- Governorates: data/interim/governorates.csv (Member 2) — 27 rows
- World Bank: data/interim/wb_indicators.csv — 16 rows (years 2010–2025)

#### Merges: keys, cardinality, row counts

| merge | left | right | keys | cardinality | rows_left_before | rows_right | rows_after |
|---|---|---|---|---|---|---|---|
| 1. market -> governorate | prices | governorates | market_norm = governorate_norm | many_to_one (checked) | 1594 | 27 | 1594 |
| 2. year -> World Bank (main) | prices + governorate | wb_indicators | year = year | many_to_one (checked) | 1594 | 16 | 1594 |

#### Match counts

| merge | rows_both | rows_left_only | rows_right_only | keys_left | keys_matched | keys_national | keys_unmatched |
|---|---|---|---|---|---|---|---|
| 1. market -> governorate | 0 | 1594 | n/a (left merge) | 1 | 0 | 1 | 0 |
| 2. year -> World Bank (main) | 1464 | 130 | 5 | 12 | 11 | n/a | 1 |

- `rows_both`: price rows that found a partner; `rows_left_only`: price rows with no partner (kept, value left missing);
  `rows_right_only`: rows of the right table nobody used (counted, not kept).

#### Unmatched

- Markets not matched to a governorate and not national: none
- Price years with no World Bank row: [2026] (130 price rows keep `inflation_pct`/`usd_egp` missing)
- World Bank years with no price rows: [2010, 2011, 2012, 2013, 2014]

#### Notes

- Every FPMA Egypt series is a `National Average`, so every price row gets governorate `national`.
- `validate="many_to_one"` raised no error: each governorate and each World Bank year appears once on the right.

![merge matches](../reports/figures/fig_merge_matches.png)


## 8. Stage 4 — Transformation: the monthly table
**Owner:** Member 3 · **Tasks:** M3-04, M3-05, M3-06 · **Requirements:** *"turn dates into months and build a month × commodity table using the median price, plus the year-over-year change"*, *"Explicit date formats converted to UTC with invalid dates logged"*, *"tidy reshaping"*.

**Reads:** `merged.csv`. **Writes:** `data/interim/monthly_selected.csv` (Rice), `data/interim/monthly.csv` (all commodities, for context figures), `monthly_lineage.csv`, `transform_exclusions.csv`, `data/rejected/rejected_invalid_dates.csv`.

1. `parse_dates()` tries **only** the formats in `config.yaml` (`%Y-%m-%d`), converts to **UTC**, and logs every date that fails; failed rows go to `rejected_invalid_dates.csv`.
2. Rows outside the date window or outside the **personal twist** (category *Rice*) are saved to `transform_exclusions.csv` with a reason, not dropped silently.
3. Rows are grouped by **market, governorate, commodity, price_type, month** and aggregated with `transformation.aggregation` (median).
4. **YoY** = this month vs **exactly 12 calendar months earlier** (a merge on month + 12, not a shift by row count, so a missing month can't fake a comparison).

```python
show_code(transform_mod.parse_dates, transform_mod.transform)
```

**Output:**

`src/transform.py` — `parse_dates()`

````python
def parse_dates(values, formats):
    parsed = pd.Series(pd.NaT, index=values.index, dtype='datetime64[ns, UTC]')
    text = values.astype('string').str.strip()
    for fmt in formats:
        pending = parsed.isna() & text.notna() & text.ne('')
        parsed.loc[pending] = pd.to_datetime(text.loc[pending], format=fmt, errors='coerce', utc=True, exact=True)
    return parsed, parsed.isna()
````

`src/transform.py` — `transform()`

````python
def transform(source, cfg, invalid_dates_path=None, *, apply_twist=True):
    required = {'row_id', 'date', 'price_std', 'std_unit', 'inflation_pct', 'usd_egp', *GROUP_KEYS}
    if missing := required - set(source):
        raise ValueError(f'Missing transform columns: {sorted(missing)}')
    settings = cfg['transformation']
    aggregation = settings['aggregation']
    if aggregation not in {'median', 'mean'}:
        raise ValueError('aggregation must be median or mean')
    work = source.copy()
    dates, invalid = parse_dates(work['date'], settings['date_formats'])
    rejected = work.loc[invalid].copy()
    rejected['reject_reason'] = 'date did not match configured explicit formats'
    for row in rejected.itertuples():
        log.warning('invalid date row_id=%s value=%s', row.row_id, row.date)
    if invalid_dates_path is not None:
        path = Path(invalid_dates_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        rejected.to_csv(path, index=False)
    work = work.loc[~invalid].copy()
    dates = dates.loc[~invalid]
    start = pd.Timestamp(settings['date_start'], tz='UTC')
    end = pd.Timestamp(settings['date_end'], tz='UTC') + pd.Timedelta(days=1)
    if start >= end:
        raise ValueError('Date window starts after it ends')
    in_window = dates.ge(start) & dates.lt(end)
    selected = twist_mask(work, cfg, dates) if apply_twist else pd.Series(True, index=work.index)
    excluded = work.loc[~(in_window & selected)].copy()
    excluded['exclusion_reason'] = np.where(~in_window.loc[excluded.index], 'outside configured date window', 'outside personal twist')
    work = work.loc[in_window & selected].copy()
    work['month'] = dates.loc[work.index].dt.tz_localize(None).dt.to_period('M').astype(str)
    work['price_std'] = pd.to_numeric(work['price_std'], errors='coerce')
    if not np.isfinite(work['price_std']).all() or work['price_std'].le(0).any():
        raise ValueError('Transform input contains non-positive or non-finite prices')
    if work.groupby(GROUP_KEYS, dropna=False)['std_unit'].nunique(dropna=False).gt(1).any():
        raise ValueError('A series mixes standard units')
    key = GROUP_KEYS + ['month']
    agg = work.groupby(key, dropna=False).agg(median_price=('price_std', aggregation),
            inflation_pct=('inflation_pct', 'first'), usd_egp=('usd_egp', 'first')).reset_index()
    previous = agg[key + ['median_price']].copy()
    previous['month'] = (pd.PeriodIndex(previous['month'], freq='M') + 12).astype(str)
    previous = previous.rename(columns={'median_price': '_previous'})
    agg = agg.merge(previous, on=key, how='left', validate='one_to_one')
    agg['yoy_pct'] = ((agg['median_price'] / agg['_previous'] - 1) * 100).where(agg['_previous'].gt(0))
    result = agg[FINAL_COLUMNS].sort_values(['month', 'commodity', 'price_type', 'market', 'governorate']).reset_index(drop=True)
    result[['median_price', 'yoy_pct']] = result[['median_price', 'yoy_pct']].round(4)
    result.attrs['lineage'] = work[key + ['row_id', 'date', 'price_std', 'std_unit']].reset_index(drop=True)
    result.attrs['exclusions'] = excluded.reset_index(drop=True)
    log.info('transform %s: source=%d monthly=%d date_rejects=%d scope_exclusions=%d', aggregation, len(source), len(result), len(rejected), len(excluded))
    return result, rejected
````

```python
run('--stage', 'transform')
monthly = read(P['interim'] / 'monthly_selected.csv')
exclusions = read(STORE / 'transform_exclusions.csv')
print('monthly Rice table:', monthly.shape, '| months', monthly['month'].min(), '-', monthly['month'].max())
print('exclusions:', exclusions['exclusion_reason'].value_counts().to_dict(),
      '| invalid dates:', len(read(P['rejected'] / 'rejected_invalid_dates.csv')))
display(monthly.tail(5))
```

**Output:**

```text
2026-12-15T22:39:06Z INFO src.pipeline: pipeline start: transform aggregation=median twist={'type': 'category', 'value': 'Rice'}
2026-12-15T22:39:06Z INFO src.transform: transform median: source=1594 monthly=259 date_rejects=0 scope_exclusions=1335
2026-12-15T22:39:06Z INFO src.transform: transform median: source=1594 monthly=1594 date_rejects=0 scope_exclusions=0
```

```text
OK: python -m src.pipeline --stage transform
Output files written (7):
  data/interim/monthly.csv
  data/interim/monthly_selected.csv
  data/interim/pipeline/monthly_lineage.csv
  data/interim/pipeline/run_config.json
  data/interim/pipeline/transform_exclusions.csv
  data/rejected/rejected_invalid_dates.csv
  logs/pipeline.log
```

**`data/interim/monthly.csv`** — 1,594 rows × 9 columns

|  | month | commodity | price_type | market | governorate | median_price | yoy_pct | inflation_pct | usd_egp |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 2015-01 | Potatoes | Retail | National Average | national | 2.9 |  | 10.370490343517 | 7.69125833333333 |
| 1 | 2015-01 | Rice (unpackaged) | Retail | National Average | national | 3.9 |  | 10.370490343517 | 7.69125833333333 |
| 2 | 2015-01 | Sugar | Retail | National Average | national | 5.5 |  | 10.370490343517 | 7.69125833333333 |

**`data/interim/monthly_selected.csv`** — 259 rows × 9 columns

|  | month | commodity | price_type | market | governorate | median_price | yoy_pct | inflation_pct | usd_egp |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 2015-01 | Rice (unpackaged) | Retail | National Average | national | 3.9 |  | 10.370490343517 | 7.69125833333333 |
| 1 | 2015-02 | Rice (unpackaged) | Retail | National Average | national | 3.9 |  | 10.370490343517 | 7.69125833333333 |
| 2 | 2015-04 | Rice (unpackaged) | Retail | National Average | national | 4.0 |  | 10.370490343517 | 7.69125833333333 |

**`data/interim/pipeline/monthly_lineage.csv`** — 259 rows × 13 columns

|  | market | governorate | commodity | price_type | month | row_id | date | price_std | std_unit | raw_file | source_id | series_uuid | cleaning_audit |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | National Average | national | Rice (packaged) | Retail | 2017-01 | fao-1135924 | 2017-01-01 | 11.0 | EGP/kg | fao_prices_2ff19185_20261207.json | 1135924 | 2ff19185-2b1d-4640-97e9-d99164621010 | data/interim/pipeline/row_cleaning_audit.csv |
| 1 | National Average | national | Rice (packaged) | Retail | 2017-02 | fao-1135925 | 2017-02-01 | 11.0 | EGP/kg | fao_prices_2ff19185_20261207.json | 1135925 | 2ff19185-2b1d-4640-97e9-d99164621010 | data/interim/pipeline/row_cleaning_audit.csv |
| 2 | National Average | national | Rice (packaged) | Retail | 2017-03 | fao-1135926 | 2017-03-01 | 10.25 | EGP/kg | fao_prices_2ff19185_20261207.json | 1135926 | 2ff19185-2b1d-4640-97e9-d99164621010 | data/interim/pipeline/row_cleaning_audit.csv |

**`data/interim/pipeline/run_config.json`** — 110 lines; the first ones:

```text
{
  "paths": {
    "raw": "data/raw",
    "interim": "data/interim",
    "reports": "reports",
    "figures": "reports/figures",
```

**`data/interim/pipeline/transform_exclusions.csv`** — 1,335 rows × 14 columns

|  | row_id | market | market_norm | commodity | price_type | date | price_std | std_unit | is_extreme | governorate | year | inflation_pct | usd_egp | exclusion_reason |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | fao-6070904 | National Average | national average | Bananas | Retail | 2020-10-01 | 14.62 | EGP/kg | False | national | 2020 | 5.04493288977538 | 15.7591729166666 | outside personal twist |
| 1 | fao-6070868 | National Average | national average | Bananas | Retail | 2020-11-01 | 13.79 | EGP/kg | False | national | 2020 | 5.04493288977538 | 15.7591729166666 | outside personal twist |
| 2 | fao-6070906 | National Average | national average | Bananas | Retail | 2020-12-01 | 12.26 | EGP/kg | False | national | 2020 | 5.04493288977538 | 15.7591729166666 | outside personal twist |

**`data/rejected/rejected_invalid_dates.csv`** — 0 rows × 14 columns

```text
(no rows) columns: row_id, market, market_norm, commodity, price_type, date, price_std, std_unit, is_extreme, governorate, year, inflation_pct, usd_egp, reject_reason
monthly Rice table: (259, 9) | months 2015-01 - 2026-10
exclusions: {'outside personal twist': 1335} | invalid dates: 0
```

|  | month | commodity | price_type | market | governorate | median_price | yoy_pct | inflation_pct | usd_egp |
|---|---|---|---|---|---|---|---|---|---|
| 254 | 2026-08 | Rice (unpackaged) | Retail | National Average | national | 29.75 | 2.1635 |  |  |
| 255 | 2026-09 | Rice (packaged) | Retail | National Average | national | 38.88 | 0.5431 |  |  |
| 256 | 2026-09 | Rice (unpackaged) | Retail | National Average | national | 29.62 | 1.752 |  |  |
| 257 | 2026-10 | Rice (packaged) | Retail | National Average | national | 39.07 | 1.4015 |  |  |
| 258 | 2026-10 | Rice (unpackaged) | Retail | National Average | national | 29.71 | 2.5898 |  |  |

> **Defense Q4 — Your table uses the median price, not the mean. Switch it and explain which rows change.** The setting is `transformation.aggregation` in `config.yaml`; one stage can be re-run from saved data with `python -m src.pipeline --stage transform --aggregation mean`. Median and mean differ **only when a (series, month) group has 2+ observations**. FAO publishes one national value per series per month, so in this snapshot **no row changes**; the cell below proves it on the real data, then shows a small example where they do differ.

```python
merged_df = read(STORE / 'merged.csv')
med, _ = transform_mod.transform(merged_df, CFG)
mean_cfg = json.loads(json.dumps(CFG)); mean_cfg['transformation']['aggregation'] = 'mean'
mean, _ = transform_mod.transform(merged_df, mean_cfg)
group_size = int(med.attrs['lineage'].groupby(['commodity', 'price_type', 'market', 'month']).size().max())
med.attrs, mean.attrs = {}, {}          # transform() keeps lineage tables in .attrs; drop them before merging
both = med.merge(mean, on=['month', 'commodity', 'price_type', 'market', 'governorate'], suffixes=('_median', '_mean'))
print('rows whose price changes when switching median -> mean:', int((both['median_price_median'] - both['median_price_mean']).abs().gt(1e-9).sum()), 'of', len(both))
print('largest group size (observations per series-month):', group_size)

demo = merged_df[merged_df['commodity'] == 'Rice (packaged)'].head(1).copy()
demo = pd.concat([demo.assign(row_id=f'demo-{i}', price_std=p) for i, p in enumerate([10.0, 11.0, 30.0])], ignore_index=True)
print('example month with prices 10, 11, 30 -> median', transform_mod.transform(demo, CFG)[0]['median_price'].item(),
      '| mean', transform_mod.transform(demo, mean_cfg)[0]['median_price'].item(), '(the outlier pulls the mean)')
```

**Output:**

```text
2026-12-15T22:39:07Z INFO src.transform: transform median: source=1594 monthly=259 date_rejects=0 scope_exclusions=1335
2026-12-15T22:39:07Z INFO src.transform: transform mean: source=1594 monthly=259 date_rejects=0 scope_exclusions=1335
2026-12-15T22:39:07Z INFO src.transform: transform median: source=3 monthly=1 date_rejects=0 scope_exclusions=0
2026-12-15T22:39:07Z INFO src.transform: transform mean: source=3 monthly=1 date_rejects=0 scope_exclusions=0
```

```text
rows whose price changes when switching median -> mean: 0 of 259
largest group size (observations per series-month): 1
example month with prices 10, 11, 30 -> median 11.0 | mean 17.0 (the outlier pulls the mean)
```

## 9. Stage 5 — Validation
**Owner:** Member 3 · **Task:** M3-12 · **Requirements:** *"prices above zero, months inside the configured window, and every market either matched to a governorate or marked national"*, *"at least 8 validation checks with a pass/fail report"*.

**Writes:** `reports/validation_report.md` and `.csv` (`check, passed, failing_rows, detail`). If any check fails, the pipeline stops and **nothing is published**. The checks are independent re-computations, not re-reads: for example YoY is recomputed with its own lookup, and monthly prices are recomputed from the lineage.

```python
show_code(validate_mod.validate)
run('--stage', 'validate')
report = pd.read_csv(P['reports'] / 'validation_report.csv')
print(f'{int(report.passed.sum())}/{len(report)} checks passed')
report
```

**Output:**

`src/validate.py` — `validate()`

````python
def validate(final_df, merged_df, cfg, invalid_dates, raw_df=None, clean_df=None,
             rejected_dir=None, *, gov_df, wb_df, lineage, exclusions):
    checks = []

    def check(name, bad, detail):
        n = int(bad) if isinstance(bad, (int, np.integer)) else int(pd.Series(bad).fillna(True).sum())
        checks.append({'check': name, 'passed': n == 0, 'failing_rows': n, 'detail': detail})

    key = ['month', 'commodity', 'price_type', 'market']
    check('final dataset is not empty', int(final_df.empty), f'rows={len(final_df)}')
    prices = pd.to_numeric(final_df['median_price'], errors='coerce')
    check('prices are finite and greater than zero', ~(np.isfinite(prices) & prices.gt(0)), 'No NaN, infinity, zero or negative prices')
    periods = pd.to_datetime(final_df['month'], format='%Y-%m', errors='coerce', utc=True)
    start = pd.Timestamp(cfg['transformation']['date_start']).to_period('M').to_timestamp().tz_localize('UTC')
    end = pd.Timestamp(cfg['transformation']['date_end']).to_period('M').to_timestamp().tz_localize('UTC')
    check('months are valid and inside configured window', periods.isna() | periods.lt(start) | periods.gt(end), f'{start:%Y-%m} through {end:%Y-%m}')
    check('monthly series keys are unique', final_df.duplicated(key, keep=False), ', '.join(key))
    allowed = set(gov_df['governorate']) | {'national'}
    check('governorates occur in the reference list or are national', ~final_df['governorate'].isin(allowed) | final_df['market'].isna(), 'Reference: parsed cached Wikipedia table')
    expected_gov = merged_df[['market', 'governorate']].drop_duplicates()
    conflicting = expected_gov['market'].duplicated(keep=False).sum()
    known = set(expected_gov.itertuples(index=False, name=None))
    check('market to governorate attribution agrees with integration', int(conflicting) + sum((r.market, r.governorate) not in known for r in final_df.itertuples()), 'Market attribution must match checked integration')
    units = merged_df['commodity'].map(cfg['commodity_standard_units'])
    check('units equal the configured standard for each commodity', units.isna() | merged_df['std_unit'].ne(units), 'One expected unit per commodity; unknown commodities require config update')
    yoy = pd.to_numeric(final_df['yoy_pct'], errors='coerce')
    settings = cfg['transformation']
    check('YoY is finite and within configured bounds', final_df['yoy_pct'].notna() & (~np.isfinite(yoy) | yoy.lt(settings['yoy_min_pct']) | yoy.gt(settings['yoy_max_pct'])), 'Missing comparison months remain blank')
    lookup = {tuple(getattr(r, c) for c in GROUP_KEYS) + (r.month,): r.median_price for r in final_df.itertuples()}
    bad_yoy = 0
    for row in final_df.itertuples():
        prev = lookup.get(tuple(getattr(row, c) for c in GROUP_KEYS) + (str(pd.Period(row.month, freq='M') - 12),))
        expected = (row.median_price / prev - 1) * 100 if prev and prev > 0 else np.nan
        bad_yoy += not np.isclose(row.yoy_pct, expected, atol=.002, rtol=0, equal_nan=True)
    check('YoY uses exactly twelve calendar months', bad_yoy, 'Independent lookup; no shifting by observation count')
    dates, bad_dates = parse_dates(merged_df['date'], settings['date_formats'])
    expected_ids = set(merged_df.loc[bad_dates, 'row_id'].astype(str))
    actual_ids = set(invalid_dates['row_id'].astype(str))
    check('invalid dates are retained with reasons', len(expected_ids ^ actual_ids) + int(invalid_dates['reject_reason'].isna().sum()), 'Explicit configured formats; row IDs match rejected date records')

    for name, data, years in [('merged', merged_df, pd.to_numeric(merged_df['year'], errors='coerce')),
                              ('monthly', final_df, periods.dt.year)]:
        for indicator in cfg['worldbank']['indicators']:
            expected = years.map(wb_df.set_index('year')[indicator])
            observed = pd.to_numeric(data[indicator], errors='coerce')
            check(f'{name}: {indicator} matches World Bank reference', ~np.isclose(observed, expected, equal_nan=True), 'Published values must match; unavailable years stay missing')
    check('personal twist is applied', ~twist_mask(final_df, cfg), str(cfg.get('personal_twist')))
    rejects = []
    if rejected_dir:
        for name in ['unparsed_series', 'missing_values', 'bad_unit', 'duplicates']:
            p = Path(rejected_dir) / f'rejected_{name}.csv'
            if p.exists():
                rejects.append(pd.read_csv(p, dtype={'row_id': str}))
    rejected = pd.concat(rejects, ignore_index=True) if rejects else pd.DataFrame(columns=['row_id', 'reject_reason'])
    raw_ids = set(raw_df['row_id'].astype(str)) if raw_df is not None else set()
    clean_ids = set(clean_df['row_id'].astype(str)) if clean_df is not None else set(merged_df['row_id'].astype(str))
    rej_ids = set(rejected['row_id'].astype(str))
    check('raw identities reconcile with clean and rejected rows', len(raw_ids ^ (clean_ids | rej_ids)) + len(clean_ids & rej_ids) + int(rejected['row_id'].duplicated().sum()), 'Disjoint row ID sets, not just counts')
    selected_ids = set(lineage['row_id'].astype(str))
    excluded_ids = set(exclusions['row_id'].astype(str))
    merged_ids = set(merged_df['row_id'].astype(str))
    overlaps = len(selected_ids & excluded_ids) + len(selected_ids & actual_ids) + len(excluded_ids & actual_ids)
    check('transformation accounts for every input identity', len(merged_ids ^ (selected_ids | excluded_ids | actual_ids)) + overlaps + int(lineage['row_id'].duplicated().sum()), f'input={len(merged_df)}, selected observations={len(lineage)}, exclusions={len(exclusions)}, date rejects={len(invalid_dates)}')
    expected_keys = set(tuple(r) for r in final_df[GROUP_KEYS + ['month']].itertuples(index=False, name=None))
    lineage_keys = set(tuple(r) for r in lineage[GROUP_KEYS + ['month']].itertuples(index=False, name=None))
    check('every final row has raw row lineage', len(expected_keys ^ lineage_keys), f'{len(lineage)} contributing observations mapped to {len(final_df)} monthly rows')
    selected = merged_df.loc[merged_df['row_id'].astype(str).isin(selected_ids)].copy()
    selected['month'] = dates.loc[selected.index].dt.strftime('%Y-%m')
    expected = selected.groupby(GROUP_KEYS + ['month'], dropna=False)['price_std'].agg(settings['aggregation']).rename('expected_price').reset_index()
    comparison = final_df.merge(expected, on=GROUP_KEYS + ['month'], how='outer', indicator=True, validate='one_to_one')
    check('monthly prices reconcile with contributing observations', comparison['_merge'].ne('both') | ~np.isclose(comparison['median_price'], comparison['expected_price'], atol=.000051, rtol=0, equal_nan=False), f'aggregation={settings["aggregation"]}')
    return pd.DataFrame(checks)
````

```text
2026-12-15T22:39:07Z INFO src.pipeline: pipeline start: validate aggregation=median twist={'type': 'category', 'value': 'Rice'}
2026-12-15T22:39:07Z INFO src.pipeline: validation: 19/19 passed
```

```text
OK: python -m src.pipeline --stage validate
Output files written (3):
  logs/pipeline.log
  reports/validation_report.csv
  reports/validation_report.md
```

**`reports/validation_report.csv`** — 19 rows × 4 columns

|  | check | passed | failing_rows | detail |
|---|---|---|---|---|
| 0 | final dataset is not empty | True | 0 | rows=259 |
| 1 | prices are finite and greater than zero | True | 0 | No NaN, infinity, zero or negative prices |
| 2 | months are valid and inside configured window | True | 0 | 2015-01 through 2026-10 |

**`reports/validation_report.md`** — 25 lines; the first ones:

```text
# Validation report

Passed 19/19 checks.

| Check | passed | failing_rows | Detail |
|---|---|---:|---|
19/19 checks passed
```

|  | check | passed | failing_rows | detail |
|---|---|---|---|---|
| 0 | final dataset is not empty | True | 0 | rows=259 |
| 1 | prices are finite and greater than zero | True | 0 | No NaN, infinity, zero or negative prices |
| 2 | months are valid and inside configured window | True | 0 | 2015-01 through 2026-10 |
| 3 | monthly series keys are unique | True | 0 | month, commodity, price_type, market |
| 4 | governorates occur in the reference list or are national | True | 0 | Reference: parsed cached Wikipedia table |
| 5 | market to governorate attribution agrees with integration | True | 0 | Market attribution must match checked integration |
| 6 | units equal the configured standard for each commodity | True | 0 | One expected unit per commodity; unknown commodities require config update |
| 7 | YoY is finite and within configured bounds | True | 0 | Missing comparison months remain blank |
| 8 | YoY uses exactly twelve calendar months | True | 0 | Independent lookup; no shifting by observation count |
| 9 | invalid dates are retained with reasons | True | 0 | Explicit configured formats; row IDs match rejected date records |
| 10 | merged: inflation_pct matches World Bank reference | True | 0 | Published values must match; unavailable years stay missing |
| 11 | merged: usd_egp matches World Bank reference | True | 0 | Published values must match; unavailable years stay missing |
| 12 | monthly: inflation_pct matches World Bank reference | True | 0 | Published values must match; unavailable years stay missing |
| 13 | monthly: usd_egp matches World Bank reference | True | 0 | Published values must match; unavailable years stay missing |
| 14 | personal twist is applied | True | 0 | {'type': 'category', 'value': 'Rice'} |
| 15 | raw identities reconcile with clean and rejected rows | True | 0 | Disjoint row ID sets, not just counts |
| 16 | transformation accounts for every input identity | True | 0 | input=1594, selected observations=259, exclusions=1335, date rejects=0 |
| 17 | every final row has raw row lineage | True | 0 | 259 contributing observations mapped to 259 monthly rows |
| 18 | monthly prices reconcile with contributing observations | True | 0 | aggregation=median |

## 10. Stage 6 — Publishing: the six figures
**Owner:** Member 3 (helper and project figures), figures 1–3 are the pack's common figures · **Tasks:** M3-07 … M3-11, M2-15, M1-14 · **Requirements:** *"at least 6 figures drawn with the pandas plotting tools on data computed by the pipeline, and saved automatically"*; *"A title, axis labels with units, and sorted categories; times shown in UTC"*; *"No pie charts."*

**Writes:** `reports/figures/fig_m3_*.png`, `reports/visualization_notes.md` (one finding per figure, computed, not typed).

> **Defense Q6 — Why is the price line chart built from the summarized table and not the raw rows? What happens to months with no data?** The line chart reads the monthly table, which has exactly one value per series per month; raw rows could hold several observations per month and would draw a zig-zag inside a month. Before plotting, the months are **re-indexed to a full calendar** (`pd.date_range(..., freq='MS')`), so a month with no data becomes `NaN` and the line **breaks** there instead of drawing a straight line across the gap.

```python
show_code(plot_utils.build_figures)
run('--stage', 'figures')
findings = json.loads((P['reports'] / 'visualization_notes.json').read_text(encoding='utf-8'))
for name, finding in findings.items():
    display(Markdown(f'**{name}** — {finding}'))
    show_fig(P['figures'] / name, width=700)
```

**Output:**

`src/plot_utils.py` — `build_figures()`

````python
def build_figures(all_monthly, selected_monthly, raw, clean, merge_counts, figures_dir):
    out = Path(figures_dir)
    out.mkdir(parents=True, exist_ok=True)
    notes = {}
    retail = all_monthly.loc[all_monthly['price_type'].str.casefold().eq('retail')].copy()
    chosen = retail.loc[retail['commodity'].str.contains('flour|rice', case=False, regex=True)].copy()
    filename = 'fig_m3_wheat_rice.png'
    if chosen.empty:
        ax = _empty('No wheat flour or rice observations in this window')
        finding = 'No wheat flour or rice retail rows occur in the configured window.'
    else:
        chosen['month'] = pd.to_datetime(chosen['month'], format='%Y-%m', utc=True)
        data = chosen.pivot_table(index='month', columns=['commodity', 'market'], values='median_price', aggfunc='median')
        months = pd.date_range(data.index.min(), data.index.max(), freq='MS', tz='UTC')
        ax = data.reindex(months).plot.line(figsize=(11, 5), linewidth=1.6)
        ax.legend(title='Commodity / market', fontsize=8)
        finding = f'{len(chosen)} monthly observations cover {chosen.commodity.nunique()} wheat flour/rice series. Missing months remain gaps; this context chart uses all commodities before the Rice category filter.'
    _save(ax, out / filename, 'Wheat flour and rice retail prices over time', 'Month (UTC)', 'Monthly price (EGP/kg)')
    notes[filename] = finding

    def commodity(name):
        try:
            return parse_series_name(name)['commodity']
        except (ValueError, TypeError):
            return None

    before = raw.copy()
    before['commodity'] = before['series_name'].map(commodity)
    before['price'] = pd.to_numeric(before['price'], errors='coerce')
    filename = 'fig_m3_units_box.png'
    labels = sorted(set(before.commodity.dropna()) & set(clean.commodity.dropna()))
    _, axes = plt.subplots(2, 1, figsize=(13, 10))
    for ax, frame, value, title in [(axes[0], before, 'price', 'Before conversion: source units'),
                                   (axes[1], clean, 'price_std', 'After conversion: configured standard units')]:
        samples = pd.DataFrame({name: frame.loc[frame.commodity.eq(name), value].reset_index(drop=True) for name in labels})
        if samples.empty:
            ax.text(.5, .5, 'No numeric observations', ha='center', transform=ax.transAxes)
        else:
            samples.plot.box(ax=ax, rot=60, grid=True)
        ax.set_title(title)
        ax.set_xlabel('Commodity (alphabetical; compare each commodity within its own unit)')
        ax.set_ylabel('Price (EGP per source / standard unit)')
    axes[0].figure.suptitle('Unit conversion by commodity; kg, L and unit remain distinct')
    axes[0].figure.tight_layout(rect=[0, 0, 1, .97])
    axes[0].figure.savefig(out / filename, dpi=150, bbox_inches='tight')
    plt.close(axes[0].figure)
    paired = before[['row_id', 'price']].merge(clean[['row_id', 'price_std']], on='row_id', validate='one_to_one')
    changed = int((paired.price - paired.price_std).abs().gt(.0001).sum())
    notes[filename] = f'The box plots cover {len(labels)} commodities; {changed}/{len(paired)} retained prices change numerically under unit conversion. Commodities retain their configured kg, L or unit denominator and are not pooled across units.'

    filename = 'fig_m3_yoy.png'
    newest = selected_monthly['month'].max() if len(selected_monthly) else None
    latest = selected_monthly.loc[selected_monthly['month'].eq(newest)].dropna(subset=['yoy_pct'])
    values = latest.groupby('commodity')['yoy_pct'].median().sort_values()
    ax = values.plot.barh(figsize=(9, max(4, .45 * len(values)))) if len(values) else _empty('No twelve-month comparison in the latest month')
    _save(ax, out / filename, f'Rice year-over-year change: {newest or "no observations"}', 'Change from same month one year earlier (%)', 'Commodity (sorted by change)')
    notes[filename] = (f'For the actual latest month, {newest}, {values.idxmax()} has the highest YoY change at {values.max():.1f}%; {len(values)} commodities have a valid comparison.' if len(values) else f'No valid YoY comparison is available for the actual latest month {newest}; an older month is not substituted.')

    filename = 'fig_m3_missing.png'
    raw_fields = {'date': 'date', 'price': 'price', 'commodity': 'commodity', 'unit': 'unit'}
    clean_fields = {'date': 'date', 'price': 'price_std', 'commodity': 'commodity', 'unit': 'std_unit'}
    missing = pd.DataFrame({'Raw': {name: before[col].isna().mean() * 100 for name, col in raw_fields.items()},
                            'Clean': {name: clean[col].isna().mean() * 100 for name, col in clean_fields.items()}}).sort_index()
    ax = missing.plot.barh(figsize=(9, 4))
    ax.set_xlim(0, max(1., float(missing.max().max()) * 1.2))
    for bar in ax.patches:
        ax.annotate(f'{bar.get_width():.1f}%', (bar.get_width(), bar.get_y() + bar.get_height()/2),
                    xytext=(4, 0), textcoords='offset points', va='center', fontsize=8)
    _save(ax, out / filename, 'Missing values before and after cleaning', 'Missing values (%)', 'Comparable field')
    notes[filename] = f'The largest raw missing share is {missing.Raw.max():.1f}%, compared with {missing.Clean.max():.1f}% after cleaning. Missing calendar months are absent observations and are reported separately, not counted as empty cells.'

    filename = 'fig_m3_numeric_before_after.png'
    flour = 'Wheat (flour)'
    sample = pd.DataFrame({'Before cleaning': before.loc[before.commodity.eq(flour), 'price'].reset_index(drop=True),
                           'After cleaning': clean.loc[clean.commodity.eq(flour), 'price_std'].reset_index(drop=True)})
    ax = sample.plot.box(figsize=(8, 4), grid=True) if len(sample) else _empty('No wheat flour observations')
    _save(ax, out / filename, 'Wheat flour distribution before and after cleaning', 'Processing stage', 'Price (EGP/kg for this source commodity)')
    notes[filename] = f'Wheat flour has {sample["Before cleaning"].count()} source prices and {sample["After cleaning"].count()} retained prices. Source and standard units are both kg in this snapshot; extreme observations remain flagged rather than removed.'

    filename = 'fig_m3_merge_matches.png'
    main = merge_counts.loc[merge_counts['merge'].str.contains('main')].iloc[0]
    counts = pd.Series({'Matched price rows': main['both'], 'Price rows only': main['left_only'], 'World Bank years only': main['right_only']}).sort_values(ascending=False)
    ax = counts.plot.bar(figsize=(9, 4), rot=0)
    for i, value in enumerate(counts):
        ax.annotate(str(value), (i, value), ha='center', va='bottom')
    _save(ax, out / filename, 'Main price to World Bank merge: both sides and unmatched', 'Merge outcome (right-only records are annual years)', 'Records (count)')
    notes[filename] = f'{main["both"]} price rows match a World Bank year; {main["left_only"]} price rows have no indicator year, and {main["right_only"]} World Bank annual years have no prices. Right-only years are counted for diagnostics and not published as price rows.'
    return notes
````

```text
2026-12-15T22:39:07Z INFO src.pipeline: pipeline start: figures aggregation=median twist={'type': 'category', 'value': 'Rice'}
2026-12-15T22:39:07Z INFO src.pipeline: validation: 19/19 passed
```

```text
OK: python -m src.pipeline --stage figures
Output files written (12):
  data/interim/pipeline/figures_state.json
  logs/pipeline.log
  reports/figures/fig_m3_merge_matches.png
  reports/figures/fig_m3_missing.png
  reports/figures/fig_m3_numeric_before_after.png
  reports/figures/fig_m3_units_box.png
  reports/figures/fig_m3_wheat_rice.png
  reports/figures/fig_m3_yoy.png
  reports/validation_report.csv
  reports/validation_report.md
  reports/visualization_notes.json
  reports/visualization_notes.md
```

**`data/interim/pipeline/figures_state.json`** — 1 lines; the first ones:

```text
{"config": {"cleaning": {"allowed_currency": "EGP", "fuzzy_review_low": 0.75, "fuzzy_threshold": 0.9, "iqr_factor": 1.5, "unit_rules": {"1 unit": ["unit", 1.0], …
```

**`reports/validation_report.csv`** — 19 rows × 4 columns

|  | check | passed | failing_rows | detail |
|---|---|---|---|---|
| 0 | final dataset is not empty | True | 0 | rows=259 |
| 1 | prices are finite and greater than zero | True | 0 | No NaN, infinity, zero or negative prices |
| 2 | months are valid and inside configured window | True | 0 | 2015-01 through 2026-10 |

**`reports/validation_report.md`** — 25 lines; the first ones:

```text
# Validation report

Passed 19/19 checks.

| Check | passed | failing_rows | Detail |
|---|---|---:|---|
```

**`reports/visualization_notes.json`** — 8 lines; the first ones:

```text
{
  "fig_m3_wheat_rice.png": "400 monthly observations cover 3 wheat flour/rice series. Missing months remain gaps; this context chart uses all commodities before …
  "fig_m3_units_box.png": "The box plots cover 16 commodities; 0/1594 retained prices change numerically under unit conversion. Commodities retain their configu …
  "fig_m3_yoy.png": "For the actual latest month, 2026-10, Rice (unpackaged) has the highest YoY change at 2.6%; 2 commodities have a valid comparison.",
  "fig_m3_missing.png": "The largest raw missing share is 0.0%, compared with 0.0% after cleaning. Missing calendar months are absent observations and are repor …
  "fig_m3_numeric_before_after.png": "Wheat flour has 141 source prices and 141 retained prices. Source and standard units are both kg in this snapshot; extreme …
```

**`reports/visualization_notes.md`** — 39 lines; the first ones:

```text
# Visualization notes

Context figures use the unfiltered monthly table; the YoY chart uses the selected Rice category.

## fig_m3_wheat_rice.png
```

**fig_m3_wheat_rice.png** — 400 monthly observations cover 3 wheat flour/rice series. Missing months remain gaps; this context chart uses all commodities before the Rice category filter.

```text
Figure file: reports/figures/fig_m3_wheat_rice.png
```

![fig_m3_wheat_rice.png](../reports/figures/fig_m3_wheat_rice.png)

**fig_m3_units_box.png** — The box plots cover 16 commodities; 0/1594 retained prices change numerically under unit conversion. Commodities retain their configured kg, L or unit denominator and are not pooled across units.

```text
Figure file: reports/figures/fig_m3_units_box.png
```

![fig_m3_units_box.png](../reports/figures/fig_m3_units_box.png)

**fig_m3_yoy.png** — For the actual latest month, 2026-10, Rice (unpackaged) has the highest YoY change at 2.6%; 2 commodities have a valid comparison.

```text
Figure file: reports/figures/fig_m3_yoy.png
```

![fig_m3_yoy.png](../reports/figures/fig_m3_yoy.png)

**fig_m3_missing.png** — The largest raw missing share is 0.0%, compared with 0.0% after cleaning. Missing calendar months are absent observations and are reported separately, not counted as empty cells.

```text
Figure file: reports/figures/fig_m3_missing.png
```

![fig_m3_missing.png](../reports/figures/fig_m3_missing.png)

**fig_m3_numeric_before_after.png** — Wheat flour has 141 source prices and 141 retained prices. Source and standard units are both kg in this snapshot; extreme observations remain flagged rather than removed.

```text
Figure file: reports/figures/fig_m3_numeric_before_after.png
```

![fig_m3_numeric_before_after.png](../reports/figures/fig_m3_numeric_before_after.png)

**fig_m3_merge_matches.png** — 1464 price rows match a World Bank year; 130 price rows have no indicator year, and 5 World Bank annual years have no prices. Right-only years are counted for diagnostics and not published as price rows.

```text
Figure file: reports/figures/fig_m3_merge_matches.png
```

![fig_m3_merge_matches.png](../reports/figures/fig_m3_merge_matches.png)

## 11. Stage 6 — Publishing: final dataset, data dictionary, README
**Owner:** Member 3 · **Tasks:** M3-13, M3-16, M3-18, M1-15, M2-16 · **Requirements:** *"the final monthly price dataset"*, *"final/ — published dataset + data_dictionary.csv"*, *"one-command run from a fresh copy; logging, config, README and data dictionary"*.

**Writes:** `data/final/food_prices_monthly.csv`, `food_prices_monthly_lineage.csv`, `data_dictionary.csv`, and the team `README.md` (generated, so its row counts always match the data). Publishing refuses to run if validation failed or the figures are stale.

```python
run('--stage', 'publish')
final = read(P['final'] / 'food_prices_monthly.csv')
print('final dataset:', final.shape, '| columns:', list(final.columns))
display(final.tail(5))
display(pd.read_csv(P['final'] / 'data_dictionary.csv'))
```

**Output:**

```text
2026-12-15T22:39:08Z INFO src.pipeline: pipeline start: publish aggregation=median twist={'type': 'category', 'value': 'Rice'}
2026-12-15T22:39:08Z INFO src.pipeline: validation: 19/19 passed
2026-12-15T22:39:08Z INFO src.pipeline: pipeline complete: 259 final rows, six figures; upstream owner files preserved
```

```text
OK: python -m src.pipeline --stage publish
Output files written (6):
  data/final/data_dictionary.csv
  data/final/food_prices_monthly.csv
  data/final/food_prices_monthly_lineage.csv
  logs/pipeline.log
  reports/validation_report.csv
  reports/validation_report.md
```

**`data/final/data_dictionary.csv`** — 9 rows × 5 columns

|  | column | type | unit | meaning | source |
|---|---|---|---|---|---|
| 0 | month | string | YYYY-MM (UTC) | Calendar month of source observation | FAO price date |
| 1 | commodity | string | not applicable | Source commodity within selected Rice category | FAO catalog |
| 2 | price_type | string | not applicable | Retail and wholesale kept separate | FAO catalog |

**`data/final/food_prices_monthly.csv`** — 259 rows × 9 columns

|  | month | commodity | price_type | market | governorate | median_price | yoy_pct | inflation_pct | usd_egp |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 2015-01 | Rice (unpackaged) | Retail | National Average | national | 3.9 |  | 10.370490343517 | 7.69125833333333 |
| 1 | 2015-02 | Rice (unpackaged) | Retail | National Average | national | 3.9 |  | 10.370490343517 | 7.69125833333333 |
| 2 | 2015-04 | Rice (unpackaged) | Retail | National Average | national | 4.0 |  | 10.370490343517 | 7.69125833333333 |

**`data/final/food_prices_monthly_lineage.csv`** — 259 rows × 13 columns

|  | market | governorate | commodity | price_type | month | row_id | date | price_std | std_unit | raw_file | source_id | series_uuid | cleaning_audit |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | National Average | national | Rice (packaged) | Retail | 2017-01 | fao-1135924 | 2017-01-01 | 11.0 | EGP/kg | fao_prices_2ff19185_20261207.json | 1135924 | 2ff19185-2b1d-4640-97e9-d99164621010 | data/interim/pipeline/row_cleaning_audit.csv |
| 1 | National Average | national | Rice (packaged) | Retail | 2017-02 | fao-1135925 | 2017-02-01 | 11.0 | EGP/kg | fao_prices_2ff19185_20261207.json | 1135925 | 2ff19185-2b1d-4640-97e9-d99164621010 | data/interim/pipeline/row_cleaning_audit.csv |
| 2 | National Average | national | Rice (packaged) | Retail | 2017-03 | fao-1135926 | 2017-03-01 | 10.25 | EGP/kg | fao_prices_2ff19185_20261207.json | 1135926 | 2ff19185-2b1d-4640-97e9-d99164621010 | data/interim/pipeline/row_cleaning_audit.csv |

**`reports/validation_report.csv`** — 19 rows × 4 columns

|  | check | passed | failing_rows | detail |
|---|---|---|---|---|
| 0 | final dataset is not empty | True | 0 | rows=259 |
| 1 | prices are finite and greater than zero | True | 0 | No NaN, infinity, zero or negative prices |
| 2 | months are valid and inside configured window | True | 0 | 2015-01 through 2026-10 |

**`reports/validation_report.md`** — 25 lines; the first ones:

```text
# Validation report

Passed 19/19 checks.

| Check | passed | failing_rows | Detail |
|---|---|---:|---|
final dataset: (259, 9) | columns: ['month', 'commodity', 'price_type', 'market', 'governorate', 'median_price', 'yoy_pct', 'inflation_pct', 'usd_egp']
```

|  | month | commodity | price_type | market | governorate | median_price | yoy_pct | inflation_pct | usd_egp |
|---|---|---|---|---|---|---|---|---|---|
| 254 | 2026-08 | Rice (unpackaged) | Retail | National Average | national | 29.75 | 2.1635 |  |  |
| 255 | 2026-09 | Rice (packaged) | Retail | National Average | national | 38.88 | 0.5431 |  |  |
| 256 | 2026-09 | Rice (unpackaged) | Retail | National Average | national | 29.62 | 1.752 |  |  |
| 257 | 2026-10 | Rice (packaged) | Retail | National Average | national | 39.07 | 1.4015 |  |  |
| 258 | 2026-10 | Rice (unpackaged) | Retail | National Average | national | 29.71 | 2.5898 |  |  |

|  | column | type | unit | meaning | source |
|---|---|---|---|---|---|
| 0 | month | string | YYYY-MM (UTC) | Calendar month of source observation | FAO price date |
| 1 | commodity | string | not applicable | Source commodity within selected Rice category | FAO catalog |
| 2 | price_type | string | not applicable | Retail and wholesale kept separate | FAO catalog |
| 3 | market | string | not applicable | Source market label | FAO catalog |
| 4 | governorate | string | not applicable | Matched governorate or national | Wikipedia and market mapping |
| 5 | median_price | float | EGP/kg | Monthly median; column name retained for agreed schema | FAO standardized prices |
| 6 | yoy_pct | float | % | Change from exactly twelve calendar months earlier; absent comparison is mis... | Monthly prices, calculated |
| 7 | inflation_pct | float | % per year | Annual inflation; repeated within the year | World Bank FP.CPI.TOTL.ZG |
| 8 | usd_egp | float | EGP per USD | Annual official exchange rate; repeated within the year | World Bank PA.NUS.FCRF |

## 12. Traceability: three random final rows back to their raw records
**Requirement (anti-copy rules):** *"Traceable rows. The instructor picks 3 random final rows; the team traces each back to its raw records and every change log step that touched it."*

Path for each row: final row → `food_prices_monthly_lineage.csv` (row_id, raw file, FAO datapoint id) → the raw JSON in `data/raw/` → `row_cleaning_audit.csv` (every cleaning step it went through) → `cleaning_changelog.csv`.

```python
lineage = read(P['final'] / 'food_prices_monthly_lineage.csv')
audit = read(STORE / 'row_cleaning_audit.csv').set_index('row_id')
for _, row in final.sample(3).iterrows():
    obs = lineage[(lineage['month'] == row['month']) & (lineage["commodity"] == row["commodity"]) & (lineage["price_type"] == row["price_type"]) & (lineage["market"] == row["market"])]
    print(f"FINAL  {row['month']} | {row['commodity']} | {row['price_type']} | median_price={row['median_price']}")
    for _, o in obs.iterrows():
        raw = json.loads((P['raw'] / o['raw_file']).read_text(encoding='utf-8'))
        dp = next(d for d in raw['datapoints'] if str(d['id']) == str(o['source_id']))
        a = audit.loc[o['row_id']]
        print(f"  <- {o['row_id']} in {o['raw_file']}: raw price {dp['price_value']} on {dp['date']}")
        print(f"     cleaning: outcome={a['outcome']}, price_changed={a['price_changed']}, extreme={a['extreme_flagged']}")
        print(f"     steps: {a['steps_evaluated'].replace('|', ' -> ')}")
    print()
```

**Output:**

```text
FINAL  2020-12 | Rice (packaged) | Retail | median_price=16.81
  <- fao-1135971 in fao_prices_2ff19185_20261207.json: raw price 16.81 on 2020-12-01
     cleaning: outcome=retained, price_changed=False, extreme=False
     steps: parse_series_name -> missing_price -> non_positive_price -> missing_date -> normalize_place -> fuzzy_match_market -> reject_no_rule -> convert_units -> deduplicate -> flag_extreme

FINAL  2021-02 | Rice (packaged) | Retail | median_price=16.75
  <- fao-5144828 in fao_prices_2ff19185_20261207.json: raw price 16.75 on 2021-02-01
     cleaning: outcome=retained, price_changed=False, extreme=False
     steps: parse_series_name -> missing_price -> non_positive_price -> missing_date -> normalize_place -> fuzzy_match_market -> reject_no_rule -> convert_units -> deduplicate -> flag_extreme

FINAL  2018-12 | Rice (packaged) | Retail | median_price=15.47
  <- fao-1135947 in fao_prices_2ff19185_20261207.json: raw price 15.47 on 2018-12-01
     cleaning: outcome=retained, price_changed=False, extreme=False
     steps: parse_series_name -> missing_price -> non_positive_price -> missing_date -> normalize_place -> fuzzy_match_market -> reject_no_rule -> convert_units -> deduplicate -> flag_extreme
```

## 13. Row counts and reconciliation
**Requirement:** *"Rejected is not deleted. Every dropped row is saved with a reason, and raw rows must reconcile with final rows plus rejected rows."* Because the final table is monthly (several observations could share a month), identities are reconciled through the lineage, not by assuming one row each.

```python
lineage_ids, excl_ids = set(lineage['row_id']), set(exclusions['row_id'])
date_ids = set(read(P['rejected'] / 'rejected_invalid_dates.csv')['row_id'])
counts = pd.DataFrame([
    ('FAO raw price records', len(fao)),
    ('  rejected in cleaning (4 files, each row with reject_reason)', sum(rejected.values())),
    ('  cleaned rows', len(prices_clean)),
    ('    used in the final Rice table (lineage)', len(lineage_ids)),
    ('    outside the twist / window (transform_exclusions.csv)', len(excl_ids)),
    ('    invalid dates (rejected_invalid_dates.csv)', len(date_ids)),
    ('final monthly rows', len(final)),
], columns=['stage', 'rows'])
assert len(fao) == len(prices_clean) + sum(rejected.values())
assert set(prices_clean['row_id']) == lineage_ids | excl_ids | date_ids
display(counts)
print('raw = clean + rejected, and clean = used + excluded + invalid dates: both reconcile.')
```

**Output:**

|  | stage | rows |
|---|---|---|
| 0 | FAO raw price records | 1594 |
| 1 | rejected in cleaning (4 files, each row with reject_reason) | 0 |
| 2 | cleaned rows | 1594 |
| 3 | used in the final Rice table (lineage) | 259 |
| 4 | outside the twist / window (transform_exclusions.csv) | 1335 |
| 5 | invalid dates (rejected_invalid_dates.csv) | 0 |
| 6 | final monthly rows | 259 |

```text
raw = clean + rejected, and clean = used + excluded + invalid dates: both reconcile.
```

## 14. Automated monthly refresh (GitHub Actions)
**Owner:** team (built on Member 1's download code and Member 3's pipeline) · **Requirement:** *"monthly refresh plan"*, turned from a plan into a scheduled job.

**File:** `.github/workflows/wrangling-monthly-refresh.yml` (at the top of the repository, where GitHub looks for workflows). **Plan and recovery steps:** `schedule.md`. **Status:** the badge at the top of `README.md`.

On **day 5 of every month at 06:00 UTC** (or by hand: Actions tab → *Monthly data refresh* → *Run workflow*), a clean Ubuntu machine:

| Step | Command | Why |
|---|---|---|
| 1. Download | `python -m src.pipeline --stage download` (up to 3 attempts, 5 min apart) | New **dated** raw files + manifest rows; old snapshots are never touched. The World Bank API is sometimes slow, so the step is retried; re-running is safe because saved files are kept and never listed twice |
| 2. Move the window | set `transformation.date_end` in `config.yaml` to the last day of the previous month | So the newly published month enters the dataset |
| 3. Pipeline | `python -m src.pipeline` | Hash check, cleaning, joins, 19 validation checks, figures, publishing, on the newest snapshot |
| 4. Tests | `python -m pytest` | Tests are pinned to the December 2026 reference snapshot: they check the **code**, while step 3's validation checks the **new data** |
| 5. Commit | `git commit -m "Monthly data refresh YYYY-MM"` + push | **Only if every step passed** |
| on failure | `gh issue create` | Nothing is committed, the last published dataset stays; an issue *"Monthly data refresh failed"* links to the failed run |

The workflow file and the refresh plan:

```python
workflow = ROOT.parent / '.github' / 'workflows' / 'wrangling-monthly-refresh.yml'
print('Workflow file: ../.github/workflows/wrangling-monthly-refresh.yml')
display(Markdown(f"````yaml\n{workflow.read_text(encoding='utf-8').rstrip()}\n````"))
show_md(ROOT / 'schedule.md')
```

**Output:**

```text
Workflow file: ../.github/workflows/wrangling-monthly-refresh.yml
```

````yaml
# Monthly refresh of the Egyptian Food Price Monitor (wrangling/).
# Downloads new dated FAO and World Bank snapshots, moves the date window to the last complete month,
# runs the whole pipeline (raw hash check + 19 validation checks) and the tests, and commits the result
# only if every step passed. A failed run commits nothing and opens (or updates) an issue instead.
name: Monthly data refresh

on:
  schedule:
    - cron: '0 6 5 * *'     # 06:00 UTC on day 5 of every month (FAO publishes the previous month by then)
  workflow_dispatch:         # "Run workflow" button on the Actions tab, for a manual refresh

permissions:
  contents: write            # commit the new snapshot
  issues: write              # open an issue when the refresh fails

concurrency:
  group: wrangling-monthly-refresh
  cancel-in-progress: false

defaults:
  run:
    working-directory: wrangling

jobs:
  refresh:
    runs-on: ubuntu-latest
    timeout-minutes: 30
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with:
          python-version: '3.10'
          cache: pip
          cache-dependency-path: wrangling/requirements.txt

      - name: Install the pinned requirements
        run: python -m pip install -r requirements.txt

      # Each request already has a 30 s timeout and 4 tries. The World Bank API is sometimes slow for
      # minutes, so the whole step is retried up to 3 times, 5 minutes apart. Re-running is safe:
      # files already saved today are kept, and the manifest never lists a file twice.
      - name: Download new FAO and World Bank snapshots
        run: |
          for attempt in 1 2 3; do
            python -m src.pipeline --stage download && exit 0
            echo "download attempt $attempt failed"
            [ "$attempt" -lt 3 ] && sleep 300
          done
          exit 1

      - name: Move the date window to the last complete month
        run: |
          END=$(date -u -d "$(date -u +%Y-%m-01) -1 day" +%F)
          sed -i -E "s/^(  date_end: )\"[0-9-]+\"/\1\"$END\"/" config.yaml
          grep -q "date_end: \"$END\"" config.yaml
          echo "date window now ends on $END"

      - name: Run the pipeline (hash check, cleaning, joins, 19 validation checks, publishing)
        run: python -m src.pipeline

      - name: Run the tests
        run: python -m pytest -q

      - name: Commit the new snapshot
        run: |
          git config user.name "github-actions[bot]"
          git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
          git add config.yaml data reports logs README.md
          if git diff --cached --quiet; then
            echo "Nothing changed; no commit."
            exit 0
          fi
          git commit -m "Monthly data refresh $(date -u +%Y-%m)"
          git push

      - name: Open an issue when the refresh fails
        if: failure()
        env:
          GH_TOKEN: ${{ github.token }}
          RUN_URL: ${{ github.server_url }}/${{ github.repository }}/actions/runs/${{ github.run_id }}
        run: |
          TITLE="Monthly data refresh failed"
          BODY="The monthly refresh failed on $(date -u +%F) and committed nothing; the last published dataset is unchanged. See the failed step in $RUN_URL. Fix the cause, then run the workflow again from the Actions tab (Monthly data refresh, Run workflow)."
          N=$(gh issue list --repo "$GITHUB_REPOSITORY" --state open --search "\"$TITLE\" in:title" --json number --jq '.[0].number // empty')
          if [ -n "$N" ]; then
            gh issue comment "$N" --repo "$GITHUB_REPOSITORY" --body "$BODY"
          else
            gh issue create --repo "$GITHUB_REPOSITORY" --title "$TITLE" --body "$BODY"
          fi
````

```text
Report file: schedule.md
```

### Monthly refresh and retry plan

The refresh runs automatically with GitHub Actions:
[`.github/workflows/wrangling-monthly-refresh.yml`](../../.github/workflows/wrangling-monthly-refresh.yml).
Its last result is shown by the badge at the top of `README.md`.

#### When

- **Day 5 of every month at 06:00 UTC** (08:00 Cairo time, 09:00 in Cairo summer time). FAO has
  published the previous month's prices by then.
- **On demand:** Actions tab → *Monthly data refresh* → *Run workflow*.
- Only one refresh runs at a time; a second start waits for the first to finish.

#### What one run does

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

#### Retries and failures

- Every HTTP request has a 30 s timeout and up to 4 tries, waiting 2, 4 and 8 s between them
  (`http` in `config.yaml`), with a 1 s pause between requests to the same site.
- If any step still fails (a source is down, a hash differs, a validation check fails, a test fails),
  **nothing is committed**: the last published dataset and README stay as they were. The workflow
  opens an issue named *"Monthly data refresh failed"* with a link to the failed run (or comments on
  the open one).
- To recover: read the failed step's log on the Actions tab, fix the cause, then run the workflow
  again by hand. Never bypass a failed hash or validation check.
- If a source stops working for good, follow the backup plan in `reports/source_evaluation.md`.

#### Running it on your own computer instead

From `wrangling/`, with internet access:

```bash
python -m src.pipeline --stage download
python -m src.pipeline
python -m pytest
```

Then set `transformation.date_end` in `config.yaml` to the last complete month before the second
command if the new month should be published.


## 15. Requirements checklist
Every deliverable from the course pack, the stage it belongs to, and the file that proves it. The cell after the table checks that every file exists.

| Requirement | Stage | Owner | Evidence |
|---|---|---|---|
| Source evaluation: reliability, readability, cleanliness, longevity | 1 Discovery | M1 | `reports/source_evaluation.md` |
| Raw snapshots, never edited, dated names | 2 Integration | M1, M2 | `data/raw/*` |
| Manifest: file, source_url, retrieved_at_utc, sha256, rows, notes | 6 Publishing | M1 | `data/raw/MANIFEST.csv` |
| Raw files match manifest hashes | 5 Validation | M1 | `src/hash_check.py` |
| All 3 sources fetched by code; API retries and timeouts; every page | 2 Integration | M1, M2 | `src/ingest_files.py`, `src/ingest_api.py`, `src/scrape.py` |
| Ethical scraper with cached pages | 2 Integration | M2 | `src/scrape.py`, `tests/test_scrape.py` |
| 10-record download sample | 2 Integration | M1 | `python -m src.pipeline --sample 10` |
| Quality report with real numbers and plots | 1 Discovery | M1 | `reports/data_quality_report.md` |
| Tested text and pattern features | 3 Cleaning | M2 | `src/text_features.py`, `tests/test_text_features.py` |
| Missing-value policy, dedup, fuzzy review, change log, rejected rows | 3 Cleaning | M2 | `reports/missing_value_policy.md`, `data/interim/market_match_review.csv`, `reports/cleaning_changelog.csv`, `data/rejected/` |
| Series breakdown table and unit conversion table | 3 Cleaning | M2 | `data/final/series_breakdown.csv`, `data/final/unit_conversion.csv` |
| Every merge checks cardinality, match counts, row counts | 2 Integration | M1 | `src/integrate.py`, `reports/integration_report.md` |
| Explicit date formats in UTC, invalid dates logged; tidy monthly table, median, YoY | 4 Transformation | M3 | `src/transform.py`, `data/interim/monthly_selected.csv` |
| At least 8 validation checks with pass/fail report | 5 Validation | M3 | `reports/validation_report.md` (19 checks) |
| At least 6 pandas figures with a finding each | 6 Publishing | M3 | `reports/figures/fig_m3_*.png`, `reports/visualization_notes.md` |
| Config, UTC log, one-command offline pipeline | 6 Publishing | M3 | `config.yaml`, `logs/pipeline.log`, `src/pipeline.py` |
| Monthly refresh, automated | 6 Publishing | M3, all | `schedule.md`, `../.github/workflows/wrangling-monthly-refresh.yml` |
| Final dataset + data dictionary | 6 Publishing | M3 | `data/final/food_prices_monthly.csv`, `data/final/data_dictionary.csv` |
| Pinned requirements, README (8 sections) | 6 Publishing | all | `requirements.txt`, `README.md` |
| Traceable rows | all | all | `data/final/food_prices_monthly_lineage.csv`, `data/interim/pipeline/row_cleaning_audit.csv` |

```python
evidence = ['reports/source_evaluation.md', 'data/raw/MANIFEST.csv', 'src/hash_check.py', 'src/ingest_files.py', 'src/ingest_api.py',
            'src/scrape.py', 'tests/test_scrape.py', 'reports/data_quality_report.md', 'src/text_features.py', 'tests/test_text_features.py',
            'reports/missing_value_policy.md', 'data/interim/market_match_review.csv', 'reports/cleaning_changelog.csv', 'data/rejected',
            'data/final/series_breakdown.csv', 'data/final/unit_conversion.csv', 'src/integrate.py', 'reports/integration_report.md',
            'src/transform.py', 'data/interim/monthly_selected.csv', 'reports/validation_report.md', 'reports/visualization_notes.md',
            'config.yaml', 'logs/pipeline.log', 'src/pipeline.py', 'schedule.md', '../.github/workflows/wrangling-monthly-refresh.yml', 'data/final/food_prices_monthly.csv',
            'data/final/data_dictionary.csv', 'requirements.txt', 'README.md', 'data/final/food_prices_monthly_lineage.csv',
            'data/interim/pipeline/row_cleaning_audit.csv']
figs = sorted(p.name for p in P['figures'].glob('fig_m3_*.png'))
status = pd.DataFrame({'file': evidence, 'exists': [(ROOT / f).exists() for f in evidence]})
assert status['exists'].all(), status[~status['exists']]
assert len(figs) == 6 and report['passed'].all() and len(report) >= 8
print(f'all {len(evidence)} evidence files exist; {len(figs)} figures; {len(report)} validation checks passed')
```

**Output:**

```text
all 33 evidence files exist; 6 figures; 19 validation checks passed
```

## 16. Files used in this project
**Input (raw, never edited):** `data/raw/fao_catalog_*.json` (FAO series catalog), `data/raw/fao_prices_*.json` (16 Egypt price series), `data/raw/wb_*_page*.json` (4 World Bank API pages), `data/raw/wikipedia_subdivisions_*.html` (cached Wikipedia page), `data/raw/MANIFEST.csv`.

**Settings:** `config.yaml` (paths, URLs, retries, thresholds, unit rules, personal twist, date window, aggregation), `requirements.txt`.

**Code:** `src/` — one module per stage (`hash_check`, `ingest_files`, `ingest_api`, `scrape`, `text_features`, `clean`, `integrate`, `transform`, `validate`, `plot_utils`, `publish`, `logging_setup`) and `pipeline.py` that runs them in order. Tests in `tests/` (`python -m pytest`).

**Automation:** `../.github/workflows/wrangling-monthly-refresh.yml` (monthly refresh), `schedule.md` (its plan).

**This walkthrough:** `revision/project_workflow.ipynb` (this notebook), `revision/project_workflow.md` (the same, with outputs, as Markdown), `revision/project_workflow.pdf` (the project explained + this walkthrough).

**Member notebooks (exploration and evidence):** `member1_wrangling.ipynb`, `member2_wrangling.ipynb`. The pipeline does not depend on them.

**Intermediate:** `data/interim/` (agreed hand-off files) and `data/interim/pipeline/` (the same files regenerated by the one-command run).

**Outputs:** `data/final/` (published dataset, lineage, dictionary, series breakdown, unit conversion), `data/rejected/`, `reports/` (all reports and figures), `logs/pipeline.log`, `README.md`, `schedule.md`.

## 17. Appendix — the full source code
Every module of the pipeline, in the order the pipeline runs it. Sections 2–11 showed the key functions; this is the complete code. Run everything with `python -m src.pipeline`; run the tests with `python -m pytest`.

```python
modules = ['logging_setup', 'hash_check', 'scrape', 'ingest_files', 'ingest_api', 'text_features', 'clean',
           'integrate', 'transform', 'validate', 'plot_utils', 'publish', 'pipeline']
for name in modules:
    path = ROOT / 'src' / f'{name}.py'
    code = path.read_text(encoding='utf-8').rstrip()
    display(Markdown(f'<details><summary><code>{rel(path)}</code> ({len(code.splitlines())} lines)</summary>\n\n````python\n{code}\n````\n\n</details>'))
```

**Output:**

<details><summary><code>src/logging_setup.py</code> (20 lines)</summary>

````python
"""Shared UTC logging for the pipeline and unchanged Member 2 modules."""
import logging
import time
from pathlib import Path


def configure_logging(log_path, level='INFO'):
    path = Path(log_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(getattr(logging, str(level).upper()))
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()
    formatter = logging.Formatter('%(asctime)sZ %(levelname)s %(name)s: %(message)s', '%Y-%m-%dT%H:%M:%S')
    formatter.converter = time.gmtime
    for handler in (logging.FileHandler(path, encoding='utf-8'), logging.StreamHandler()):
        handler.setFormatter(formatter)
        root.addHandler(handler)
    return root
````

</details>

<details><summary><code>src/hash_check.py</code> (43 lines)</summary>

````python
"""Member 1's manifest contract, exposed for the offline Member 3 runner."""
import hashlib
import logging
from pathlib import Path

import pandas as pd

log = logging.getLogger(__name__)


def hash_check(raw_dir, manifest_path):
    raw_dir = Path(raw_dir).resolve()
    manifest = pd.read_csv(manifest_path, dtype=str)
    if manifest.empty or manifest['file'].duplicated().any():
        raise ValueError('Manifest must contain unique, non-empty file entries')
    for row in manifest.itertuples(index=False):
        path = (raw_dir / row.file).resolve()
        if not path.is_relative_to(raw_dir):
            raise ValueError(f'Manifest path escapes raw directory: {row.file}')
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != row.sha256:
            raise ValueError(f'Raw hash check failed: {row.file}')
        log.info('hash check OK %s', row.file)
    log.info('hash check passed for %d raw files', len(manifest))
    return manifest


def save_raw(response, path):
    """Write a download byte for byte. An existing raw file is never overwritten (raw is sacred)."""
    path = Path(path)
    if path.exists():
        log.info('raw file exists, kept untouched: %s', path.name)
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(response.content)
    return path


def latest_raw(manifest, raw_dir, prefix):
    names = sorted(n for n in manifest['file'] if n.startswith(prefix))
    if not names:
        raise FileNotFoundError(f'No cached snapshot in manifest for {prefix}')
    newest = max(Path(n).stem.rsplit('_', 1)[-1] for n in names)
    return [Path(raw_dir) / n for n in names if Path(n).stem.endswith('_' + newest)]
````

</details>

<details><summary><code>src/scrape.py</code> (326 lines)</summary>

````python
"""Ethical scraper for the Wikipedia governorates table (Member 2, Role 3). Stage 2: Integration.

Rules from the course pack, and where this file does each one:
  * respects robots.txt                          -> allowed_by_robots()
  * descriptive User-Agent with a contact email   -> build_user_agent()
  * waits at least 1 second between requests      -> polite_pause()
  * downloads the page ONCE into a cache; every later run reads the cache, never the live site
                                                  -> get_page_html()
  * raw file is saved untouched, dated, and listed in MANIFEST.csv
                                                  -> save_raw_page(), register_raw()

Run once on a machine with internet:   python -m src.scrape
"""
import hashlib
import logging
import re
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from urllib import robotparser

import pandas as pd
import requests
import yaml
from bs4 import BeautifulSoup

from src.text_features import normalize_place

log = logging.getLogger("member2")
MANIFEST_COLS = ["file", "source_url", "retrieved_at_utc", "sha256", "rows", "notes"]
PLACEHOLDER_EMAIL = "sadoahmed141@gmail.com"


# --------------------------------------------------------------------------- manifest (same format as Member 1)
def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def register_raw(path, source_url, rows, notes, raw_dir, manifest_path):
    """Add one manifest row for a raw file; skipped if the file is already listed."""
    manifest_path = Path(manifest_path)
    m = pd.read_csv(manifest_path, dtype=str) if manifest_path.exists() else pd.DataFrame(columns=MANIFEST_COLS)
    name = Path(path).relative_to(raw_dir).as_posix()
    if name in set(m["file"]):
        return
    row = {"file": name, "source_url": source_url,
           "retrieved_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "sha256": sha256(path), "rows": rows, "notes": notes}
    pd.concat([m, pd.DataFrame([row])], ignore_index=True).to_csv(manifest_path, index=False)
    log.info("manifest += %s (%s rows)", name, rows)


# --------------------------------------------------------------------------- politeness
def build_user_agent(cfg):
    email = cfg["scrape"]["contact_email"].strip()

    if (
        not email
        or email == PLACEHOLDER_EMAIL
        or "@" not in email
        or "change-me" in email.lower()
        or email.lower().endswith("@example.com")
    ):
        raise ValueError(
            "Put a real contact email in config.yaml -> scrape.contact_email "
            "before the first live download (the pack requires it in the User-Agent)."
        )

    return f"{cfg['http']['user_agent']} (contact: {email})"


def polite_pause(cfg):
    time.sleep(max(1.0, float(cfg["scrape"].get("min_pause_s", 1))))   # never below 1 second


def _get(url, cfg, ua):
    """GET with a timeout on every try and growing waits between retries (same policy as Member 1)."""
    h = cfg["http"]
    for attempt in range(1, h["retries"] + 1):
        try:
            r = requests.get(url, timeout=h["timeout_s"], headers={"User-Agent": ua})
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            if attempt == h["retries"]:
                log.error("giving up on %s after %d tries: %s", url, attempt, e)
                raise
            wait = h["backoff_s"] * 2 ** (attempt - 1)
            log.warning("try %d/%d failed for %s (%s); retrying in %ss", attempt, h["retries"], url, e, wait)
            time.sleep(wait)


def allowed_by_robots(url, ua, robots_text):
    """True if robots.txt lets this User-Agent fetch this URL. Returns (allowed, crawl_delay)."""
    rp = robotparser.RobotFileParser()
    rp.parse(robots_text.splitlines())
    return rp.can_fetch(ua, url), rp.crawl_delay(ua)


# --------------------------------------------------------------------------- cache
def cached_pages(raw_dir, prefix):
    return sorted(Path(raw_dir).glob(f"{prefix}_*.html"))


def get_page_html(cfg, raw_dir, manifest_path, parse_rows=None):
    """Return (html_text, source) where source is "cache" or "live".

    Reads the cache when a snapshot exists: the live site is NOT contacted (pack rule).
    Otherwise: check robots.txt, pause, download once, save the bytes untouched, register in manifest.
    """
    prefix = cfg["scrape"]["cache_prefix"]
    cache = cached_pages(raw_dir, prefix)
    if cache:
        cached_file = cache[-1]
        html = cached_file.read_text(encoding="utf-8")

        n_rows = len(parse_governorates(html)) if parse_rows is None else parse_rows

        register_raw(
            cached_file,
            cfg["scrape"]["url"],
            n_rows,
            "Wikipedia governorates page, read from existing cache",
            raw_dir,
            manifest_path
        )

        log.info(
            "Wikipedia page read from cache %s (no request to the live site)",
            cached_file.name
        )
        return html, "cache"

    url, ua = cfg["scrape"]["url"], build_user_agent(cfg)
    parts = urllib.parse.urlsplit(url)
    robots_url = f"{parts.scheme}://{parts.netloc}/robots.txt"
    robots = _get(robots_url, cfg, ua).text
    ok, delay = allowed_by_robots(url, ua, robots)
    if not ok:
        raise PermissionError(f"robots.txt disallows {url} for this User-Agent; not downloading")
    time.sleep(max(1.0, float(cfg["scrape"].get("min_pause_s", 1)), float(delay or 0)))
    r = _get(url, cfg, ua)
    out = Path(raw_dir) / f"{prefix}_{datetime.now(timezone.utc).strftime('%Y%m%d')}.html"
    out.write_bytes(r.content)                                       # untouched bytes
    n_rows = len(parse_governorates(r.text)) if parse_rows is None else parse_rows
    register_raw(out, r.url, n_rows, "Wikipedia governorates page, downloaded once (robots.txt checked)",
                 raw_dir, manifest_path)
    log.info("Wikipedia page downloaded once and cached as %s", out.name)
    return r.text, "live"


# --------------------------------------------------------------------------- parsing (M2-02)
def _clean_cell(cell, drop_arabic=True):
    """Text of a table cell without footnote markers and without the Arabic name."""
    cell = BeautifulSoup(str(cell), "lxml")                           # work on a copy
    for t in cell.select("sup, .reference, style, script"):
        t.decompose()
    if drop_arabic:
        for t in cell.select('[lang="ar"], [lang="ar-EG"]'):
            t.decompose()
    text = cell.get_text(" ", strip=True)
    text = re.sub(r"\[[^\]]*\]", "", text)                            # leftover [1], [a], [note 2]
    text = re.sub(r"[\u2020\u2021*\u2191]+", "", text)                # dagger / asterisk markers
    return re.sub(r"\s+", " ", text).strip()


def to_int(text):
    """'9,539,673' -> 9539673 ; no digits -> <NA>."""
    digits = re.sub(r"[^\d]", "", re.sub(r"\([^)]*\)", "", str(text)))   # ignore "(2017 census)" notes
    return int(digits) if digits else pd.NA





def parse_governorates(html):
    """
    Parse governorates and population from Wikipedia-style tables.

    Supports:
    - Multi-row headers and colspan attributes.
    - Data rows whose first cell is either <td> or <th scope="row">.
    - Footnotes, commas, and Arabic text handled by _clean_cell().
    - Missing population values such as an em dash.
    """
    soup = BeautifulSoup(html, "lxml")

    for table in soup.find_all("table"):
        trs = table.find_all("tr")

        for header_idx, header in enumerate(trs):
            cells = header.find_all(["th", "td"], recursive=False)

            if not cells:
                continue

            # Find the logical column positions, accounting for colspan.
            heads = []
            logical_col = 0

            for cell in cells:
                heading = re.sub(
                    r"\s+",
                    " ",
                    _clean_cell(cell, drop_arabic=False)
                ).lower().strip()

                heads.append((logical_col, heading))

                try:
                    colspan = int(cell.get("colspan", 1))
                except (ValueError, TypeError):
                    colspan = 1

                logical_col += max(1, colspan)

            governorate_idx = next(
                (
                    idx for idx, heading in heads
                    if heading == "name" or "governorate" in heading
                ),
                None
            )

            population_idx = next(
                (
                    idx for idx, heading in heads
                    if "population" in heading
                ),
                None
            )

            if governorate_idx is None or population_idx is None:
                continue

            rows = []

            for tr in trs[header_idx + 1:]:
                row_cells = tr.find_all(
                    ["td", "th"],
                    recursive=False
                )

                if not row_cells:
                    continue

                # Skip secondary header rows, but keep data rows
                # whose first cell is <th scope="row">.
                is_secondary_header = all(
                    cell.name == "th" and cell.get("scope") != "row"
                    for cell in row_cells
                )

                if is_secondary_header:
                    continue

                if len(row_cells) <= max(
                    governorate_idx,
                    population_idx
                ):
                    continue

                name = _clean_cell(row_cells[governorate_idx])
                population_text = _clean_cell(
                    row_cells[population_idx]
                )

                if not name or re.fullmatch(
                    r"(?i)total|egypt|name|governorate|km",
                    name
                ):
                    continue

                population = to_int(population_text)

                rows.append({
                    "governorate": name,
                    "governorate_norm": normalize_place(name),
                    "population": population
                })

            if rows:
                df = pd.DataFrame(rows)

                df["population"] = pd.array(
                    df["population"],
                    dtype="Int64"
                )

                if df["governorate_norm"].duplicated().any():
                    duplicates = df.loc[
                        df["governorate_norm"].duplicated(keep=False),
                        "governorate"
                    ].tolist()

                    raise ValueError(
                        "Two governorates normalize to the same key: "
                        f"{duplicates}"
                    )

                return df

    raise ValueError(
        "no table with recognizable governorate and population "
        "columns was found."
    )



def build_governorates(cfg, raw_dir, manifest_path, out_csv):
    """Cache-first scrape -> data/interim/governorates.csv (columns: governorate, governorate_norm, population)."""
    html, source = get_page_html(cfg, raw_dir, manifest_path)
    gov = parse_governorates(html)
    gov.to_csv(out_csv, index=False)
    log.info("governorates.csv: %d rows from %s; %d without a population", len(gov), source,
             int(gov["population"].isna().sum()))
    return gov, source


if __name__ == "__main__":                                            # python -m src.scrape
    logging.basicConfig(level=logging.INFO, format="%(asctime)sZ %(levelname)s %(name)s: %(message)s")
    logging.Formatter.converter = time.gmtime
    CFG = yaml.safe_load(open("config.yaml", encoding="utf-8"))
    P = {k: Path(v) for k, v in CFG["paths"].items()}
    build_governorates(CFG, P["raw"], P["manifest"], P["interim"] / "governorates.csv")
````

</details>

<details><summary><code>src/ingest_files.py</code> (64 lines)</summary>

````python
"""FAO FPMA: download the Egypt series (fetch_fao) and read the saved files offline (ingest_files)."""
import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from src.hash_check import latest_raw, save_raw
from src.scrape import _get, parse_governorates, register_raw

log = logging.getLogger(__name__)


def fetch_fao(cfg, raw_dir, manifest_path, sample=None):
    """Download the FPMA catalog and the prices of every Egypt series into dated raw files.
    The catalog ignores its country filter, so Egypt is filtered here.
    sample=N: only the first N series, into raw/sample/, not registered (examiner's sample)."""
    f, raw_dir, ua = cfg['fao'], Path(raw_dir), cfg['http']['user_agent']
    out_dir = raw_dir / 'sample' if sample else raw_dir
    today = datetime.now(timezone.utc).strftime('%Y%m%d')
    r = _get(f['catalog_url'], cfg, ua)
    catalog = r.json()
    egypt = [s for s in catalog['results'] if s['iso3_country_code'] == f['country_iso3']]
    path = save_raw(r, out_dir / f'fao_catalog_{today}.json')
    if not sample:
        register_raw(path, r.url, len(catalog['results']),
                     f"global FPMA series catalog; {len(egypt)} {f['country_iso3']} series", raw_dir, manifest_path)
    log.info('FAO catalog: %d series worldwide, %d for %s', len(catalog['results']), len(egypt), f['country_iso3'])
    for s in egypt[:sample]:
        time.sleep(cfg['http']['pause_s'])
        r = _get(f['prices_url'].format(uuid=s['uuid']), cfg, ua)
        path = save_raw(r, out_dir / f"fao_prices_{s['uuid'][:8]}_{today}.json")
        if not sample:
            register_raw(path, r.url, len(r.json()['datapoints']),
                         f"{s['market_name']} | {s['commodity_name']} | {s['price_type']} | {s['currency']}/{s['measure_unit_label']}",
                         raw_dir, manifest_path)
    return len(egypt[:sample])


def ingest_files(cfg, raw_dir, manifest):
    catalog = json.loads(latest_raw(manifest, raw_dir, 'fao_catalog_')[0].read_text(encoding='utf-8'))
    meta = pd.DataFrame([r for r in catalog['results'] if r['iso3_country_code'] == cfg['fao']['country_iso3']])
    meta['series_name'] = (meta['country_name'] + ', ' + meta['market_name'] + ', ' + meta['commodity_name']
                           + ', ' + meta['price_type'].str.title() + ' (' + meta['currency'] + '/' + meta['measure_unit_label'] + ')')
    rows, origins = [], []
    for path in latest_raw(manifest, raw_dir, 'fao_prices_'):
        payload = json.loads(path.read_text(encoding='utf-8'))
        for dp in payload['datapoints']:
            row_id = 'fao-' + str(dp['id'])
            rows.append({'row_id': row_id, 'series_uuid': payload['uuid'], 'date': dp['date'], 'price': dp['price_value']})
            origins.append({'row_id': row_id, 'raw_file': path.name, 'source_id': str(dp['id']), 'series_uuid': payload['uuid']})
    fao = pd.DataFrame(rows).merge(meta[['uuid', 'series_name', 'currency', 'measure_unit_label']],
                                  left_on='series_uuid', right_on='uuid', how='left', validate='many_to_one')
    if fao['series_name'].isna().any() or not fao['row_id'].is_unique:
        raise ValueError('Price snapshots have duplicate IDs or unknown catalog series')
    fao = fao.rename(columns={'measure_unit_label': 'unit'})
    fao['price'] = pd.to_numeric(fao['price'], errors='coerce').astype(float)
    fao = fao[['row_id', 'series_name', 'date', 'price', 'unit', 'currency', 'series_uuid']].sort_values(['series_name', 'date']).reset_index(drop=True)
    page = latest_raw(manifest, raw_dir, cfg['scrape']['cache_prefix'] + '_')[-1]
    gov = parse_governorates(page.read_text(encoding='utf-8'))
    log.info('cached ingestion: FAO=%d governorates=%d; no network requests', len(fao), len(gov))
    return fao, gov, pd.DataFrame(origins)
````

</details>

<details><summary><code>src/ingest_api.py</code> (70 lines)</summary>

````python
"""World Bank API: download every page (fetch_wb) and read the saved pages offline (ingest_api)."""
import json
import logging
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from src.hash_check import latest_raw, save_raw
from src.scrape import _get, register_raw

log = logging.getLogger(__name__)


def fetch_wb(cfg, raw_dir, manifest_path, sample=None):
    """Download every page of every indicator into dated raw files and the manifest.
    sample=N: one N-record page per indicator into raw/sample/, not registered (examiner's sample)."""
    w, raw_dir = cfg['worldbank'], Path(raw_dir)
    out_dir = raw_dir / 'sample' if sample else raw_dir
    today = datetime.now(timezone.utc).strftime('%Y%m%d')
    total = 0
    for key, code in w['indicators'].items():
        page, pages = 1, 1
        while page <= pages:                                   # Q3: stop after the last page
            query = urllib.parse.urlencode({'format': 'json', 'date': w['date_range'],
                                            'per_page': sample or w['per_page'], 'page': page})
            r = _get(w['base_url'].format(indicator=code) + '?' + query, cfg, cfg['http']['user_agent'])
            payload = r.json()
            if len(payload) < 2:                               # API error answer: [{"message": ...}]
                raise RuntimeError(f'World Bank API error for {code}: {payload}')
            meta, records = payload
            pages = 1 if sample else int(meta['pages'])        # number of pages, read from the response
            path = save_raw(r, out_dir / f'wb_{key}_page{page}_{today}.json')
            if not sample:
                register_raw(path, r.url, len(records or []),
                             f"{code} page {meta['page']} of {meta['pages']} (total {meta['total']})", raw_dir, manifest_path)
            log.info('World Bank %s: page %s of %s, %d records', code, meta['page'], meta['pages'], len(records or []))
            total += len(records or [])
            page += 1
            time.sleep(cfg['http']['pause_s'])
    return total


def ingest_api(cfg, raw_dir, manifest):
    records = []
    for key in cfg['worldbank']['indicators']:
        pages, expected = set(), None
        for path in latest_raw(manifest, raw_dir, f'wb_{key}_page'):
            meta, rows = json.loads(path.read_text(encoding='utf-8'))
            if expected is not None and expected != int(meta['pages']):
                raise ValueError(f'Inconsistent page counts for {key}')
            expected = int(meta['pages'])
            page = int(meta['page'])
            if page in pages:
                raise ValueError(f'Duplicate World Bank page: {key} {page}')
            pages.add(page)
            for row in rows or []:
                if row['countryiso3code'] != cfg['fao']['country_iso3']:
                    raise ValueError('World Bank cache contains a different country')
                records.append({'country': row['countryiso3code'], 'year': int(row['date']), 'indicator': key, 'value': row['value']})
        if pages != set(range(1, expected + 1)):
            raise ValueError(f'Missing cached World Bank page for {key}')
        log.info('World Bank %s: checked all %d saved pages', key, expected)
    data = pd.DataFrame(records)
    if data.duplicated(['country', 'year', 'indicator']).any():
        raise ValueError('Duplicate World Bank year/indicator')
    result = data.pivot(index=['country', 'year'], columns='indicator', values='value').reset_index().rename_axis(columns=None)
    return result[['country', 'year', 'inflation_pct', 'usd_egp']].sort_values('year').reset_index(drop=True)
````

</details>

<details><summary><code>src/text_features.py</code> (117 lines)</summary>

````python
"""Text and pattern features (Member 2, Role 3). Stage 4 in the course pack's text step.

* parse_series_name()  M2-03  "Egypt, National Average, Wheat (flour), Retail (EGP/Kg)" -> parts   (Defense Q2)
* normalize_place()    M2-04  lowercase, drop Al-/El-, drop "Governorate", unify spellings, Arabic
* fuzzy_match()        M2-06  closest governorate for a market name, with a "review" band
Only the standard library is used (difflib), so no extra package is needed.
"""
import math
import re
import unicodedata
from difflib import SequenceMatcher

# --------------------------------------------------------------------------- series names
# "<country>, <market>, <commodity>, <Retail|Wholesale> (<CUR>/<unit>)"
# The commodity is matched lazily up to ", Retail (" so it may contain parentheses ("Wheat (flour)")
# and even commas. The market is the 2nd comma-separated token, so a market containing a comma is
# NOT supported (none exists in the Egypt data; parse_series_name raises, nothing is guessed).
SERIES_RE = re.compile(
    r"^\s*(?P<country>[^,]+?)\s*,\s*(?P<market>[^,]+?)\s*,\s*(?P<commodity>.+?)\s*,\s*"
    r"(?P<price_type>retail|wholesale)\s*\(\s*(?P<currency>[A-Za-z]{3})\s*/\s*(?P<unit>[^)]+?)\s*\)\s*$",
    re.IGNORECASE,
)


def parse_series_name(name):
    """Split a series name into its parts. Raises ValueError when the pattern does not fit,
    so the caller can reject the row with a reason instead of guessing."""
    m = SERIES_RE.match(str(name))
    if not m:
        raise ValueError(f"series name does not match the pattern: {name!r}")
    d = {k: re.sub(r"\s+", " ", v).strip() for k, v in m.groupdict().items()}
    d["price_type"] = d["price_type"].title()      # Retail / Wholesale
    d["currency"] = d["currency"].upper()
    return d


def is_hard_series(parts):
    """Hard cases for the defense: brackets or commas inside the commodity, or a unit with a
    space/digit ("1 unit"). A naive split(", ") or split("(") breaks on these."""
    return bool(re.search(r"[(),]", parts["commodity"]) or re.search(r"[\s\d]", parts["unit"]))


# --------------------------------------------------------------------------- place names
_AR_MAP = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ـ": ""})

# Known spelling variants -> one canonical key. Both sides of the match (market names and the
# governorate list) go through normalize_place(), so the canonical key only has to be consistent.
SPELLING = {
    "assiut": "asyut", "asyout": "asyut", "assyut": "asyut",
    "fayoum": "faiyum", "fayyum": "faiyum", "fayum": "faiyum",
    "menia": "minya", "minia": "minya",
    "menoufia": "monufia", "menofia": "monufia", "minufiya": "monufia", "monufiyya": "monufia",
    "kalyoubia": "qalyubia", "qalyubiyya": "qalyubia", "qalubiya": "qalyubia", "qaliubiya": "qalyubia",
    "sharkia": "sharqia", "sharqiyya": "sharqia", "sharqiya": "sharqia",
    "gharbiyya": "gharbia", "garbia": "gharbia",
    "dakahliya": "dakahlia", "daqahliyya": "dakahlia", "dakhlia": "dakahlia",
    "behera": "beheira", "buhayra": "beheira", "bohayra": "beheira",
    "bani suwayf": "beni suef", "beni sweif": "beni suef", "bani suef": "beni suef",
    "matruh": "matrouh", "marsa matruh": "matrouh", "mersa matruh": "matrouh",
    "bur said": "port said", "portsaid": "port said",
    "ismailiyah": "ismailia", "ismailiya": "ismailia",
    "iskandariyya": "alexandria", "iskandariya": "alexandria",
    "dumyat": "damietta", "bahr ahmar": "red sea", "wadi gedid": "new valley", "wadi gadid": "new valley",
    "suways": "suez", "uqsur": "luxor", "aswan": "aswan", "qina": "qena", "suhaj": "sohag",
}


def normalize_arabic(text):
    """Arabic letters to one form: no diacritics/tatweel, one alef, ya instead of alef maqsura,
    ha instead of ta marbuta."""
    s = unicodedata.normalize("NFKD", str(text))
    s = "".join(c for c in s if not unicodedata.combining(c))      # drops tashkeel, hamza/madda marks
    return s.translate(_AR_MAP)


def normalize_place(text):
    """Key used to match a market name to a governorate name.

    lowercase -> accents/Arabic marks removed -> footnote markers [1] removed ->
    the word "Governorate" removed -> leading "Al-"/"El-" removed from every word ->
    punctuation to spaces -> known spelling variants unified.
    """
    if text is None or (isinstance(text, float) and math.isnan(text)):
        return ""
    s = normalize_arabic(text).casefold()
    s = re.sub(r"[\u2010-\u2015\u2212]", "-", s)                   # every dash type -> "-"
    s = re.sub(r"\[[^\]]*\]", " ", s)                              # footnote markers
    s = re.sub(r"\bgovernorate\b|محافظه", " ", s)
    s = re.sub(r"\b(?:al|el)[\s\-]+(?=\w)", "", s)                 # Al-Minya, El Minya -> minya
    s = re.sub(r"(?<!\w)ال(?=\w)", "", s)                          # Arabic definite article
    s = re.sub(r"[^\w\s]|_", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return SPELLING.get(s, s)


# --------------------------------------------------------------------------- fuzzy matching
def similarity(a, b):
    return SequenceMatcher(None, a, b).ratio()


def fuzzy_match(name_norm, candidates, threshold=0.90, review_low=0.75):
    """Best candidate for an already-normalized name.

    Returns (best_candidate, score, status) with status
      "match"     score >= threshold      (accepted automatically)
      "review"    review_low <= score     (a person decides; saved in market_match_review.csv)
      "no_match"  below review_low
    An exact match always scores 1.0.
    """
    best, score = None, 0.0
    for c in candidates:
        s = 1.0 if c == name_norm else similarity(name_norm, c)
        if s > score:
            best, score = c, s
    if best is None or score < review_low:
        return best, round(score, 3), "no_match"
    return best, round(score, 3), ("match" if score >= threshold else "review")
````

</details>

<details><summary><code>src/clean.py</code> (216 lines)</summary>

````python
"""Cleaning (Member 2, Role 4). Stage 3: Cleaning.

clean() takes data/interim/fao_prices.csv (Member 1) and returns everything Member 2 delivers:
  prices_clean   row_id, market, market_norm, commodity, price_type, date, price_std, std_unit, is_extreme
  rejected       one table per reason, every row with a reject_reason          (M2-12)
  changelog      step, column, rule, rows_affected, before_example, after_example (M2-13)
  series_table   every distinct series name and its parsed parts                  (M2-03)
  unit_table     the unit conversion table                                         (M2-07)
  match_review   market -> governorate matches, with a column for the human review (M2-06)

Reconciliation rule enforced by an assert:  raw rows = clean rows + rejected rows.
Retail and wholesale are never mixed: price_type is part of every key (KEY below)   (Defense Q5).
"""
import logging
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from src.text_features import fuzzy_match, is_hard_series, normalize_place, parse_series_name

log = logging.getLogger("member2")

# Key of one observation. price_type is part of it: a retail and a wholesale price of the same
# commodity, market and month are two different observations, never duplicates of each other.
KEY = ["market_norm", "commodity", "price_type", "date"]
GROUP = ["commodity", "price_type"]                    # extreme-price flags are per commodity AND price type
CLEAN_COLS = ["row_id", "market", "market_norm", "commodity", "price_type", "date",
              "price_std", "std_unit", "is_extreme"]
REVIEW_COLS = ["market_norm", "best_candidate", "score", "status", "auto_decision", "reviewer_decision"]


@dataclass
class CleanResult:
    prices_clean: pd.DataFrame
    rejected: dict
    changelog: pd.DataFrame
    series_table: pd.DataFrame
    unit_table: pd.DataFrame
    match_review: pd.DataFrame
    raw_rows: int


def _reject(df, mask, bucket, reason, rejected, raw_cols):
    """Move the rows in `mask` to the rejected bucket (raw columns + reject_reason); return what is left."""
    if mask.any():
        r = df.loc[mask, raw_cols].copy()
        r["reject_reason"] = reason[mask].to_numpy() if isinstance(reason, pd.Series) else reason
        rejected.setdefault(bucket, []).append(r)
    return df[~mask]


def match_markets(markets, gov, threshold, review_low, previous_review=None):
    """Match every market name to a governorate. National series are not matched (they stay 'national').
    Decisions a person already typed in an earlier review file are kept."""
    cands = [] if gov is None else sorted(gov["governorate_norm"].dropna().unique())
    rows = []
    for m in sorted(set(markets)):
        if "national" in m:
            rows.append({"market_norm": m, "best_candidate": "", "score": "", "status": "national",
                         "auto_decision": "national (no governorate)", "reviewer_decision": ""})
            continue
        if not cands:
            rows.append({"market_norm": m, "best_candidate": "", "score": "", "status": "no_governorate_list",
                         "auto_decision": "none", "reviewer_decision": ""})
            continue
        best, score, status = fuzzy_match(m, cands, threshold, review_low)
        auto = {"match": f"accept -> {best}", "review": "needs review", "no_match": "no match"}[status]
        rows.append({"market_norm": m, "best_candidate": best or "", "score": score, "status": status,
                     "auto_decision": auto, "reviewer_decision": ""})
    out = pd.DataFrame(rows, columns=REVIEW_COLS)
    if previous_review is not None and len(previous_review):            # never lose a human decision
        keep = previous_review.set_index("market_norm")["reviewer_decision"].fillna("")
        out["reviewer_decision"] = out["market_norm"].map(keep).fillna("")
    return out


def clean(fao, cfg, gov=None, previous_review=None):
    """Run every cleaning step on the FAO table. See the module docstring for the outputs."""
    c = cfg["cleaning"]
    raw_cols = list(fao.columns)
    raw_rows = len(fao)
    assert fao["row_id"].is_unique, "row_id must be unique at ingestion (M2-14)"
    df = fao.copy()
    rejected, changes = {}, []

    def note(step, column, rule, affected, before="", after=""):
        changes.append({"step": step, "column": column, "rule": rule, "rows_affected": int(affected),
                        "before_example": before, "after_example": after})
        log.info("clean %-22s %-12s rows affected: %d", step, column, affected)

    # 1. parse series names (M2-03) ------------------------------------------------------------
    parsed, series_rows = {}, []
    for name in sorted(df["series_name"].dropna().unique()):
        try:
            p = parse_series_name(name)
            parsed[name] = p
            series_rows.append({"series_name": name, **p, "parse_ok": True, "hard_case": is_hard_series(p)})
        except ValueError:
            series_rows.append({"series_name": name, "parse_ok": False, "hard_case": True})
    series_table = pd.DataFrame(series_rows)
    ok = df["series_name"].isin(parsed)
    df = _reject(df, ~ok, "unparsed_series", "series name does not match the pattern", rejected, raw_cols)
    note("parse_series_name", "series_name", "split into country, market, commodity, price_type, currency, unit",
         int((~ok).sum()), df["series_name"].iloc[0] if len(df) else "",
         str(parsed[df["series_name"].iloc[0]]) if len(df) else "")
    for col in ["market", "commodity", "price_type", "currency", "unit"]:
        df[col + "_p"] = df["series_name"].map(lambda s, col=col: parsed[s][col])

    # 2. missing values (written policy: reject, never fill) ----------------------------------
    df["price"] = pd.to_numeric(df["price"], errors="coerce")
    n_before = len(df)
    df = _reject(df, df["price"].isna(), "missing_values", "missing price", rejected, raw_cols)
    note("missing_price", "price", "row with no numeric price is rejected, not filled", n_before - len(df))
    n_before = len(df)
    df = _reject(df, df["price"] <= 0, "missing_values", "non-positive price", rejected, raw_cols)
    note("non_positive_price", "price", "price <= 0 is rejected", n_before - len(df))
    n_before = len(df)
    df = _reject(df, df["date"].isna() | (df["date"].astype("string").str.strip() == ""),
                 "missing_values", "missing date", rejected, raw_cols)
    note("missing_date", "date", "row with no date cannot be placed in a month and is rejected", n_before - len(df))

    # 3. text normalisation + matching market names to governorates (M2-04, M2-06) ---------------
    df["market"] = df["market_p"]
    df["market_norm"] = df["market"].map(normalize_place)
    df["commodity"] = df["commodity_p"]
    df["price_type"] = df["price_type_p"]                       # "Retail" / "Wholesale" kept apart
    changed = df["market"].str.casefold() != df["market_norm"]
    note("normalize_place", "market_norm", "lowercase, drop Al-/El-/Governorate, unify spellings (counts rows whose key differs from the lowercased name)",
         changed.sum(), df["market"].iloc[0] if len(df) else "", df["market_norm"].iloc[0] if len(df) else "")
    match_review = match_markets(df["market_norm"], gov, c["fuzzy_threshold"], c["fuzzy_review_low"], previous_review)
    accepted = {}
    for _, r in match_review.iterrows():
        if r["reviewer_decision"].strip().lower() == "accept" and r["best_candidate"]:
            accepted[r["market_norm"]] = r["best_candidate"]            # a person said yes
        elif r["status"] == "match":
            accepted[r["market_norm"]] = r["best_candidate"]            # score >= threshold
    remap = df["market_norm"].map(accepted)
    n_remap = int((remap.notna() & (remap != df["market_norm"])).sum())
    ex = next(((k, v) for k, v in accepted.items() if k != v), ("", ""))
    df["market_norm"] = remap.fillna(df["market_norm"])
    note("fuzzy_match_market", "market_norm", f"similarity >= {c['fuzzy_threshold']} (or reviewed 'accept') "
         "-> governorate key", n_remap, ex[0], ex[1])

    # 4. one standard unit per commodity (M2-07) --------------------------------------------------
    rules = {k: tuple(v) for k, v in c["unit_rules"].items()}
    bad_unit = ~df["unit_p"].isin(rules) | (df["currency_p"] != c["allowed_currency"])
    n_before = len(df)
    df = _reject(df, bad_unit, "bad_unit", "no conversion rule for this unit or currency", rejected, raw_cols)
    note("reject_no_rule", "unit", f"unit not in unit_rules or currency != {c['allowed_currency']}", n_before - len(df))
    df["factor"] = df["unit_p"].map(lambda u: rules[u][1])
    df["std_unit"] = df["currency_p"] + "/" + df["unit_p"].map(lambda u: rules[u][0])
    df["price_std"] = (df["price"] * df["factor"]).round(4)
    unit_table = (df.groupby(["commodity", "unit_p", "currency_p", "std_unit", "factor"], as_index=False)
                  .size().rename(columns={"unit_p": "source_unit", "currency_p": "currency", "size": "rows"}))
    moved = df["factor"] != 1
    note("convert_units", "price_std", "price_std = price x factor from unit_rules", moved.sum(),
         "n/a: every source unit already equals its standard unit" if not moved.any() else "",
         "")

    # 5. duplicates: same market, commodity, price type and date (M2-11) ---------------------------
    df = df.sort_values(KEY + ["row_id"]).reset_index(drop=True)
    dup = df.duplicated(KEY, keep="first")
    kept = df.groupby(KEY)["row_id"].transform("first")
    n_before = len(df)
    df = _reject(df, dup, "duplicates", "duplicate of " + kept.astype(str), rejected, raw_cols)
    note("deduplicate", "row", "same " + "+".join(KEY) + ": keep the lowest row_id, reject the rest",
         n_before - len(df))

    # 6. extreme prices: flag, never delete (M2-08) --------------------------------------------------
    q1 = df.groupby(GROUP)["price_std"].transform(lambda s: s.quantile(0.25))
    q3 = df.groupby(GROUP)["price_std"].transform(lambda s: s.quantile(0.75))
    k = c["iqr_factor"]
    df["is_extreme"] = (df["price_std"] < q1 - k * (q3 - q1)) | (df["price_std"] > q3 + k * (q3 - q1))
    first = df[df["is_extreme"]].head(1)
    note("flag_extreme", "is_extreme", f"outside [Q1 - {k}*IQR, Q3 + {k}*IQR] per {' + '.join(GROUP)}; flagged only",
         df["is_extreme"].sum(), f"{first['price_std'].iloc[0]} {first['std_unit'].iloc[0]}" if len(first) else "",
         "is_extreme = True" if len(first) else "")

    # 7. result + reconciliation -------------------------------------------------------------------
    prices = df[CLEAN_COLS].sort_values(["market_norm", "commodity", "price_type", "date"]).reset_index(drop=True)
    rej = {}
    for bucket in ["unparsed_series", "missing_values", "bad_unit", "duplicates"]:      # always the same four files
        parts = rejected.get(bucket)
        rej[bucket] = (pd.concat(parts, ignore_index=True) if parts
                       else pd.DataFrame(columns=raw_cols + ["reject_reason"]))
    n_rej = sum(len(v) for v in rej.values())
    assert raw_rows == len(prices) + n_rej, f"raw {raw_rows} != clean {len(prices)} + rejected {n_rej}"
    assert prices["row_id"].is_unique
    assert not prices.duplicated(KEY).any()
    log.info("clean done: raw %d = clean %d + rejected %d", raw_rows, len(prices), n_rej)
    return CleanResult(prices, rej, pd.DataFrame(changes), series_table, unit_table, match_review, raw_rows)


def missing_months(prices):
    """Per series: months between first and last observation that have no row. Gaps are reported, never filled."""
    d = prices.assign(month=pd.to_datetime(prices["date"], format="%Y-%m-%d").dt.to_period("M"))
    g = d.groupby(["market_norm"] + GROUP)["month"].agg(first="min", last="max", present="nunique")
    g["expected"] = [(b - a).n + 1 for a, b in zip(g["first"], g["last"])]
    g["missing"] = g["expected"] - g["present"]
    return g.reset_index()


def save_result(res, interim, rejected_dir, final_dir, reports_dir):
    """Write every Member 2 file. Returns the list of paths written."""
    out = []
    def w(df, path):
        df.to_csv(path, index=False); out.append(path)
    w(res.prices_clean, Path(interim) / "prices_clean.csv")
    for bucket, df in res.rejected.items():
        w(df, Path(rejected_dir) / f"rejected_{bucket}.csv")
    w(res.series_table, Path(final_dir) / "series_breakdown.csv")
    w(res.unit_table, Path(final_dir) / "unit_conversion.csv")
    w(res.match_review, Path(interim) / "market_match_review.csv")
    w(res.changelog, Path(reports_dir) / "cleaning_changelog.csv")
    return out
````

</details>

<details><summary><code>src/integrate.py</code> (33 lines)</summary>

````python
"""Callable version of Member 1's checked governorate and World Bank joins."""
import logging

import pandas as pd

log = logging.getLogger(__name__)


def integrate(prices, gov, wb, date_formats):
    from src.transform import parse_dates

    first = prices.merge(gov[['governorate', 'governorate_norm']], left_on='market_norm', right_on='governorate_norm',
                         how='left', validate='many_to_one', indicator=True)
    national = first['market_norm'].str.contains('national', na=False)
    first.loc[national, 'governorate'] = 'national'
    matched = first['_merge'].eq('both')
    counts = [{'merge': 'market -> governorate', 'before': len(prices), 'right_rows': len(gov), 'after': len(first),
               'both': int(matched.sum()), 'left_only': int((~matched).sum()),
               'right_only': int((~gov['governorate_norm'].isin(prices['market_norm'])).sum()), 'cardinality': 'many_to_one'}]
    dates, _ = parse_dates(first['date'], date_formats)
    first['year'] = dates.dt.year.astype('Int64')
    first = first.drop(columns=['_merge', 'governorate_norm'])
    joined = first.merge(wb[['year', 'inflation_pct', 'usd_egp']], on='year', how='outer', validate='many_to_one', indicator=True)
    main = joined['_merge'].value_counts()
    result = joined.loc[joined['_merge'].ne('right_only')].drop(columns='_merge')
    counts.append({'merge': 'year -> World Bank (main)', 'before': len(first), 'right_rows': len(wb), 'after': len(result),
                   'both': int(main.get('both', 0)), 'left_only': int(main.get('left_only', 0)),
                   'right_only': int(main.get('right_only', 0)), 'cardinality': 'many_to_one'})
    if len(prices) != len(result):
        raise ValueError('Integration changed the number of price rows')
    for c in counts:
        log.info('merge %s: %d -> %d; both=%d left_only=%d right_only=%d', c['merge'], c['before'], c['after'], c['both'], c['left_only'], c['right_only'])
    return result.sort_values(['market_norm', 'commodity', 'price_type', 'date']).reset_index(drop=True), pd.DataFrame(counts)
````

</details>

<details><summary><code>src/transform.py</code> (97 lines)</summary>

````python
"""Member 3: UTC parsing, explicit Rice category selection and calendar YoY."""
import logging
from pathlib import Path

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)
GROUP_KEYS = ['market', 'governorate', 'commodity', 'price_type']
FINAL_COLUMNS = ['month', 'commodity', 'price_type', 'market', 'governorate', 'median_price', 'yoy_pct', 'inflation_pct', 'usd_egp']


def parse_dates(values, formats):
    parsed = pd.Series(pd.NaT, index=values.index, dtype='datetime64[ns, UTC]')
    text = values.astype('string').str.strip()
    for fmt in formats:
        pending = parsed.isna() & text.notna() & text.ne('')
        parsed.loc[pending] = pd.to_datetime(text.loc[pending], format=fmt, errors='coerce', utc=True, exact=True)
    return parsed, parsed.isna()


def twist_mask(frame, cfg, dates=None):
    twist = cfg.get('personal_twist') or {}
    kind, value = twist.get('type'), twist.get('value')
    if not kind and value is None:
        return pd.Series(True, index=frame.index)
    if not kind or value is None:
        raise ValueError('personal_twist requires both type and value')
    if kind == 'date_window':
        if dates is None:
            dates = pd.to_datetime(frame['month'] + '-01', format='%Y-%m-%d', utc=True)
        start = pd.Timestamp(value['start'], tz='UTC')
        end = pd.Timestamp(value['end'], tz='UTC') + pd.Timedelta(days=1)
        return dates.ge(start) & dates.lt(end)
    field = {'commodity': 'commodity', 'category': 'commodity', 'market': 'market', 'governorate': 'governorate'}.get(kind)
    if field is None:
        raise ValueError(f'Unsupported personal twist: {kind}')
    target = str(value).strip().casefold()
    if kind == 'category':
        categories = {str(k).casefold(): v for k, v in cfg.get('commodity_categories', {}).items()}
        if target not in categories:
            raise ValueError(f'Unknown commodity category: {value}')
        targets = [str(v).casefold() for v in categories[target]]
    else:
        targets = [target]
    return frame[field].astype('string').str.strip().str.casefold().isin(targets)


def transform(source, cfg, invalid_dates_path=None, *, apply_twist=True):
    required = {'row_id', 'date', 'price_std', 'std_unit', 'inflation_pct', 'usd_egp', *GROUP_KEYS}
    if missing := required - set(source):
        raise ValueError(f'Missing transform columns: {sorted(missing)}')
    settings = cfg['transformation']
    aggregation = settings['aggregation']
    if aggregation not in {'median', 'mean'}:
        raise ValueError('aggregation must be median or mean')
    work = source.copy()
    dates, invalid = parse_dates(work['date'], settings['date_formats'])
    rejected = work.loc[invalid].copy()
    rejected['reject_reason'] = 'date did not match configured explicit formats'
    for row in rejected.itertuples():
        log.warning('invalid date row_id=%s value=%s', row.row_id, row.date)
    if invalid_dates_path is not None:
        path = Path(invalid_dates_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        rejected.to_csv(path, index=False)
    work = work.loc[~invalid].copy()
    dates = dates.loc[~invalid]
    start = pd.Timestamp(settings['date_start'], tz='UTC')
    end = pd.Timestamp(settings['date_end'], tz='UTC') + pd.Timedelta(days=1)
    if start >= end:
        raise ValueError('Date window starts after it ends')
    in_window = dates.ge(start) & dates.lt(end)
    selected = twist_mask(work, cfg, dates) if apply_twist else pd.Series(True, index=work.index)
    excluded = work.loc[~(in_window & selected)].copy()
    excluded['exclusion_reason'] = np.where(~in_window.loc[excluded.index], 'outside configured date window', 'outside personal twist')
    work = work.loc[in_window & selected].copy()
    work['month'] = dates.loc[work.index].dt.tz_localize(None).dt.to_period('M').astype(str)
    work['price_std'] = pd.to_numeric(work['price_std'], errors='coerce')
    if not np.isfinite(work['price_std']).all() or work['price_std'].le(0).any():
        raise ValueError('Transform input contains non-positive or non-finite prices')
    if work.groupby(GROUP_KEYS, dropna=False)['std_unit'].nunique(dropna=False).gt(1).any():
        raise ValueError('A series mixes standard units')
    key = GROUP_KEYS + ['month']
    agg = work.groupby(key, dropna=False).agg(median_price=('price_std', aggregation),
            inflation_pct=('inflation_pct', 'first'), usd_egp=('usd_egp', 'first')).reset_index()
    previous = agg[key + ['median_price']].copy()
    previous['month'] = (pd.PeriodIndex(previous['month'], freq='M') + 12).astype(str)
    previous = previous.rename(columns={'median_price': '_previous'})
    agg = agg.merge(previous, on=key, how='left', validate='one_to_one')
    agg['yoy_pct'] = ((agg['median_price'] / agg['_previous'] - 1) * 100).where(agg['_previous'].gt(0))
    result = agg[FINAL_COLUMNS].sort_values(['month', 'commodity', 'price_type', 'market', 'governorate']).reset_index(drop=True)
    result[['median_price', 'yoy_pct']] = result[['median_price', 'yoy_pct']].round(4)
    result.attrs['lineage'] = work[key + ['row_id', 'date', 'price_std', 'std_unit']].reset_index(drop=True)
    result.attrs['exclusions'] = excluded.reset_index(drop=True)
    log.info('transform %s: source=%d monthly=%d date_rejects=%d scope_exclusions=%d', aggregation, len(source), len(result), len(rejected), len(excluded))
    return result, rejected
````

</details>

<details><summary><code>src/validate.py</code> (92 lines)</summary>

````python
"""Member 3: reference-backed checks, including row identity and provenance."""
from pathlib import Path

import numpy as np
import pandas as pd

from src.transform import GROUP_KEYS, parse_dates, twist_mask


def validate(final_df, merged_df, cfg, invalid_dates, raw_df=None, clean_df=None,
             rejected_dir=None, *, gov_df, wb_df, lineage, exclusions):
    checks = []

    def check(name, bad, detail):
        n = int(bad) if isinstance(bad, (int, np.integer)) else int(pd.Series(bad).fillna(True).sum())
        checks.append({'check': name, 'passed': n == 0, 'failing_rows': n, 'detail': detail})

    key = ['month', 'commodity', 'price_type', 'market']
    check('final dataset is not empty', int(final_df.empty), f'rows={len(final_df)}')
    prices = pd.to_numeric(final_df['median_price'], errors='coerce')
    check('prices are finite and greater than zero', ~(np.isfinite(prices) & prices.gt(0)), 'No NaN, infinity, zero or negative prices')
    periods = pd.to_datetime(final_df['month'], format='%Y-%m', errors='coerce', utc=True)
    start = pd.Timestamp(cfg['transformation']['date_start']).to_period('M').to_timestamp().tz_localize('UTC')
    end = pd.Timestamp(cfg['transformation']['date_end']).to_period('M').to_timestamp().tz_localize('UTC')
    check('months are valid and inside configured window', periods.isna() | periods.lt(start) | periods.gt(end), f'{start:%Y-%m} through {end:%Y-%m}')
    check('monthly series keys are unique', final_df.duplicated(key, keep=False), ', '.join(key))
    allowed = set(gov_df['governorate']) | {'national'}
    check('governorates occur in the reference list or are national', ~final_df['governorate'].isin(allowed) | final_df['market'].isna(), 'Reference: parsed cached Wikipedia table')
    expected_gov = merged_df[['market', 'governorate']].drop_duplicates()
    conflicting = expected_gov['market'].duplicated(keep=False).sum()
    known = set(expected_gov.itertuples(index=False, name=None))
    check('market to governorate attribution agrees with integration', int(conflicting) + sum((r.market, r.governorate) not in known for r in final_df.itertuples()), 'Market attribution must match checked integration')
    units = merged_df['commodity'].map(cfg['commodity_standard_units'])
    check('units equal the configured standard for each commodity', units.isna() | merged_df['std_unit'].ne(units), 'One expected unit per commodity; unknown commodities require config update')
    yoy = pd.to_numeric(final_df['yoy_pct'], errors='coerce')
    settings = cfg['transformation']
    check('YoY is finite and within configured bounds', final_df['yoy_pct'].notna() & (~np.isfinite(yoy) | yoy.lt(settings['yoy_min_pct']) | yoy.gt(settings['yoy_max_pct'])), 'Missing comparison months remain blank')
    lookup = {tuple(getattr(r, c) for c in GROUP_KEYS) + (r.month,): r.median_price for r in final_df.itertuples()}
    bad_yoy = 0
    for row in final_df.itertuples():
        prev = lookup.get(tuple(getattr(row, c) for c in GROUP_KEYS) + (str(pd.Period(row.month, freq='M') - 12),))
        expected = (row.median_price / prev - 1) * 100 if prev and prev > 0 else np.nan
        bad_yoy += not np.isclose(row.yoy_pct, expected, atol=.002, rtol=0, equal_nan=True)
    check('YoY uses exactly twelve calendar months', bad_yoy, 'Independent lookup; no shifting by observation count')
    dates, bad_dates = parse_dates(merged_df['date'], settings['date_formats'])
    expected_ids = set(merged_df.loc[bad_dates, 'row_id'].astype(str))
    actual_ids = set(invalid_dates['row_id'].astype(str))
    check('invalid dates are retained with reasons', len(expected_ids ^ actual_ids) + int(invalid_dates['reject_reason'].isna().sum()), 'Explicit configured formats; row IDs match rejected date records')

    for name, data, years in [('merged', merged_df, pd.to_numeric(merged_df['year'], errors='coerce')),
                              ('monthly', final_df, periods.dt.year)]:
        for indicator in cfg['worldbank']['indicators']:
            expected = years.map(wb_df.set_index('year')[indicator])
            observed = pd.to_numeric(data[indicator], errors='coerce')
            check(f'{name}: {indicator} matches World Bank reference', ~np.isclose(observed, expected, equal_nan=True), 'Published values must match; unavailable years stay missing')
    check('personal twist is applied', ~twist_mask(final_df, cfg), str(cfg.get('personal_twist')))
    rejects = []
    if rejected_dir:
        for name in ['unparsed_series', 'missing_values', 'bad_unit', 'duplicates']:
            p = Path(rejected_dir) / f'rejected_{name}.csv'
            if p.exists():
                rejects.append(pd.read_csv(p, dtype={'row_id': str}))
    rejected = pd.concat(rejects, ignore_index=True) if rejects else pd.DataFrame(columns=['row_id', 'reject_reason'])
    raw_ids = set(raw_df['row_id'].astype(str)) if raw_df is not None else set()
    clean_ids = set(clean_df['row_id'].astype(str)) if clean_df is not None else set(merged_df['row_id'].astype(str))
    rej_ids = set(rejected['row_id'].astype(str))
    check('raw identities reconcile with clean and rejected rows', len(raw_ids ^ (clean_ids | rej_ids)) + len(clean_ids & rej_ids) + int(rejected['row_id'].duplicated().sum()), 'Disjoint row ID sets, not just counts')
    selected_ids = set(lineage['row_id'].astype(str))
    excluded_ids = set(exclusions['row_id'].astype(str))
    merged_ids = set(merged_df['row_id'].astype(str))
    overlaps = len(selected_ids & excluded_ids) + len(selected_ids & actual_ids) + len(excluded_ids & actual_ids)
    check('transformation accounts for every input identity', len(merged_ids ^ (selected_ids | excluded_ids | actual_ids)) + overlaps + int(lineage['row_id'].duplicated().sum()), f'input={len(merged_df)}, selected observations={len(lineage)}, exclusions={len(exclusions)}, date rejects={len(invalid_dates)}')
    expected_keys = set(tuple(r) for r in final_df[GROUP_KEYS + ['month']].itertuples(index=False, name=None))
    lineage_keys = set(tuple(r) for r in lineage[GROUP_KEYS + ['month']].itertuples(index=False, name=None))
    check('every final row has raw row lineage', len(expected_keys ^ lineage_keys), f'{len(lineage)} contributing observations mapped to {len(final_df)} monthly rows')
    selected = merged_df.loc[merged_df['row_id'].astype(str).isin(selected_ids)].copy()
    selected['month'] = dates.loc[selected.index].dt.strftime('%Y-%m')
    expected = selected.groupby(GROUP_KEYS + ['month'], dropna=False)['price_std'].agg(settings['aggregation']).rename('expected_price').reset_index()
    comparison = final_df.merge(expected, on=GROUP_KEYS + ['month'], how='outer', indicator=True, validate='one_to_one')
    check('monthly prices reconcile with contributing observations', comparison['_merge'].ne('both') | ~np.isclose(comparison['median_price'], comparison['expected_price'], atol=.000051, rtol=0, equal_nan=False), f'aggregation={settings["aggregation"]}')
    return pd.DataFrame(checks)


def save_report(report, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    report.to_csv(path, index=False)
    lines = ['# Validation report', '', f'Passed {int(report.passed.sum())}/{len(report)} checks.', '',
             '| Check | passed | failing_rows | Detail |', '|---|---|---:|---|']
    for row in report.itertuples():
        lines.append(f'| {row.check} | {row.passed} | {row.failing_rows} | {row.detail} |')
    path.with_suffix('.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
````

</details>

<details><summary><code>src/plot_utils.py</code> (125 lines)</summary>

````python
"""Six pandas figures, written to Member 3 filenames to preserve team figures."""
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pandas as pd

from src.text_features import parse_series_name


def _save(ax, path, title, xlabel, ylabel):
    ax.set_title(title)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.figure.tight_layout()
    ax.figure.savefig(path, dpi=150, bbox_inches='tight')
    plt.close(ax.figure)


def _empty(title):
    _, ax = plt.subplots(figsize=(9, 4))
    ax.text(.5, .5, title, ha='center', va='center', transform=ax.transAxes)
    return ax


def build_figures(all_monthly, selected_monthly, raw, clean, merge_counts, figures_dir):
    out = Path(figures_dir)
    out.mkdir(parents=True, exist_ok=True)
    notes = {}
    retail = all_monthly.loc[all_monthly['price_type'].str.casefold().eq('retail')].copy()
    chosen = retail.loc[retail['commodity'].str.contains('flour|rice', case=False, regex=True)].copy()
    filename = 'fig_m3_wheat_rice.png'
    if chosen.empty:
        ax = _empty('No wheat flour or rice observations in this window')
        finding = 'No wheat flour or rice retail rows occur in the configured window.'
    else:
        chosen['month'] = pd.to_datetime(chosen['month'], format='%Y-%m', utc=True)
        data = chosen.pivot_table(index='month', columns=['commodity', 'market'], values='median_price', aggfunc='median')
        months = pd.date_range(data.index.min(), data.index.max(), freq='MS', tz='UTC')
        ax = data.reindex(months).plot.line(figsize=(11, 5), linewidth=1.6)
        ax.legend(title='Commodity / market', fontsize=8)
        finding = f'{len(chosen)} monthly observations cover {chosen.commodity.nunique()} wheat flour/rice series. Missing months remain gaps; this context chart uses all commodities before the Rice category filter.'
    _save(ax, out / filename, 'Wheat flour and rice retail prices over time', 'Month (UTC)', 'Monthly price (EGP/kg)')
    notes[filename] = finding

    def commodity(name):
        try:
            return parse_series_name(name)['commodity']
        except (ValueError, TypeError):
            return None

    before = raw.copy()
    before['commodity'] = before['series_name'].map(commodity)
    before['price'] = pd.to_numeric(before['price'], errors='coerce')
    filename = 'fig_m3_units_box.png'
    labels = sorted(set(before.commodity.dropna()) & set(clean.commodity.dropna()))
    _, axes = plt.subplots(2, 1, figsize=(13, 10))
    for ax, frame, value, title in [(axes[0], before, 'price', 'Before conversion: source units'),
                                   (axes[1], clean, 'price_std', 'After conversion: configured standard units')]:
        samples = pd.DataFrame({name: frame.loc[frame.commodity.eq(name), value].reset_index(drop=True) for name in labels})
        if samples.empty:
            ax.text(.5, .5, 'No numeric observations', ha='center', transform=ax.transAxes)
        else:
            samples.plot.box(ax=ax, rot=60, grid=True)
        ax.set_title(title)
        ax.set_xlabel('Commodity (alphabetical; compare each commodity within its own unit)')
        ax.set_ylabel('Price (EGP per source / standard unit)')
    axes[0].figure.suptitle('Unit conversion by commodity; kg, L and unit remain distinct')
    axes[0].figure.tight_layout(rect=[0, 0, 1, .97])
    axes[0].figure.savefig(out / filename, dpi=150, bbox_inches='tight')
    plt.close(axes[0].figure)
    paired = before[['row_id', 'price']].merge(clean[['row_id', 'price_std']], on='row_id', validate='one_to_one')
    changed = int((paired.price - paired.price_std).abs().gt(.0001).sum())
    notes[filename] = f'The box plots cover {len(labels)} commodities; {changed}/{len(paired)} retained prices change numerically under unit conversion. Commodities retain their configured kg, L or unit denominator and are not pooled across units.'

    filename = 'fig_m3_yoy.png'
    newest = selected_monthly['month'].max() if len(selected_monthly) else None
    latest = selected_monthly.loc[selected_monthly['month'].eq(newest)].dropna(subset=['yoy_pct'])
    values = latest.groupby('commodity')['yoy_pct'].median().sort_values()
    ax = values.plot.barh(figsize=(9, max(4, .45 * len(values)))) if len(values) else _empty('No twelve-month comparison in the latest month')
    _save(ax, out / filename, f'Rice year-over-year change: {newest or "no observations"}', 'Change from same month one year earlier (%)', 'Commodity (sorted by change)')
    notes[filename] = (f'For the actual latest month, {newest}, {values.idxmax()} has the highest YoY change at {values.max():.1f}%; {len(values)} commodities have a valid comparison.' if len(values) else f'No valid YoY comparison is available for the actual latest month {newest}; an older month is not substituted.')

    filename = 'fig_m3_missing.png'
    raw_fields = {'date': 'date', 'price': 'price', 'commodity': 'commodity', 'unit': 'unit'}
    clean_fields = {'date': 'date', 'price': 'price_std', 'commodity': 'commodity', 'unit': 'std_unit'}
    missing = pd.DataFrame({'Raw': {name: before[col].isna().mean() * 100 for name, col in raw_fields.items()},
                            'Clean': {name: clean[col].isna().mean() * 100 for name, col in clean_fields.items()}}).sort_index()
    ax = missing.plot.barh(figsize=(9, 4))
    ax.set_xlim(0, max(1., float(missing.max().max()) * 1.2))
    for bar in ax.patches:
        ax.annotate(f'{bar.get_width():.1f}%', (bar.get_width(), bar.get_y() + bar.get_height()/2),
                    xytext=(4, 0), textcoords='offset points', va='center', fontsize=8)
    _save(ax, out / filename, 'Missing values before and after cleaning', 'Missing values (%)', 'Comparable field')
    notes[filename] = f'The largest raw missing share is {missing.Raw.max():.1f}%, compared with {missing.Clean.max():.1f}% after cleaning. Missing calendar months are absent observations and are reported separately, not counted as empty cells.'

    filename = 'fig_m3_numeric_before_after.png'
    flour = 'Wheat (flour)'
    sample = pd.DataFrame({'Before cleaning': before.loc[before.commodity.eq(flour), 'price'].reset_index(drop=True),
                           'After cleaning': clean.loc[clean.commodity.eq(flour), 'price_std'].reset_index(drop=True)})
    ax = sample.plot.box(figsize=(8, 4), grid=True) if len(sample) else _empty('No wheat flour observations')
    _save(ax, out / filename, 'Wheat flour distribution before and after cleaning', 'Processing stage', 'Price (EGP/kg for this source commodity)')
    notes[filename] = f'Wheat flour has {sample["Before cleaning"].count()} source prices and {sample["After cleaning"].count()} retained prices. Source and standard units are both kg in this snapshot; extreme observations remain flagged rather than removed.'

    filename = 'fig_m3_merge_matches.png'
    main = merge_counts.loc[merge_counts['merge'].str.contains('main')].iloc[0]
    counts = pd.Series({'Matched price rows': main['both'], 'Price rows only': main['left_only'], 'World Bank years only': main['right_only']}).sort_values(ascending=False)
    ax = counts.plot.bar(figsize=(9, 4), rot=0)
    for i, value in enumerate(counts):
        ax.annotate(str(value), (i, value), ha='center', va='bottom')
    _save(ax, out / filename, 'Main price to World Bank merge: both sides and unmatched', 'Merge outcome (right-only records are annual years)', 'Records (count)')
    notes[filename] = f'{main["both"]} price rows match a World Bank year; {main["left_only"]} price rows have no indicator year, and {main["right_only"]} World Bank annual years have no prices. Right-only years are counted for diagnostics and not published as price rows.'
    return notes


def save_visualization_notes(findings, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ['# Visualization notes', '', 'Context figures use the unfiltered monthly table; the YoY chart uses the selected Rice category.', '']
    for filename, finding in findings.items():
        lines += [f'## {filename}', '', f'![{filename}](figures/{filename})', '', finding, '']
    path.write_text('\n'.join(lines), encoding='utf-8')
    path.with_suffix('.json').write_text(json.dumps(findings, indent=2), encoding='utf-8')
````

</details>

<details><summary><code>src/publish.py</code> (117 lines)</summary>

````python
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
````

</details>

<details><summary><code>src/pipeline.py</code> (184 lines)</summary>

````python
"""One-command offline pipeline, with reusable stages and validation before publishing."""
import argparse
import hashlib
import json
import logging
from pathlib import Path

import pandas as pd
import yaml

from src.clean import clean
from src.hash_check import hash_check
from src.ingest_api import fetch_wb, ingest_api
from src.ingest_files import fetch_fao, ingest_files
from src.integrate import integrate
from src.logging_setup import configure_logging
from src.plot_utils import build_figures, save_visualization_notes
from src.publish import publish
from src.transform import transform
from src.validate import save_report, validate

ROOT = Path(__file__).resolve().parents[1]
log = logging.getLogger(__name__)


def read(path):
    return pd.read_csv(path, dtype={'row_id': str, 'date': str})


def write(frame, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False)


def figure_inputs_fingerprint(cfg, paths):
    """Prevent publishing old figures after saved data change with the same config."""
    digest = hashlib.sha256(json.dumps(cfg, sort_keys=True).encode('utf-8'))
    store = paths['pipeline_interim']
    for path in [paths['interim'] / 'monthly.csv', paths['interim'] / 'monthly_selected.csv',
                 store / 'fao_prices.csv', store / 'prices_clean.csv', paths['pipeline_reports'] / 'merge_counts.csv']:
        digest.update(path.name.encode('utf-8'))
        digest.update(path.read_bytes())
    return digest.hexdigest()


def prepare(cfg, paths, stage):
    """Keep the existing notebooks and their generated evidence byte-for-byte."""
    store = paths['pipeline_interim']
    store.mkdir(parents=True, exist_ok=True)
    if stage in {'all', 'ingest'}:
        manifest = hash_check(paths['raw'], paths['manifest'])
        fao, gov, origins = ingest_files(cfg, paths['raw'], manifest)
        wb = ingest_api(cfg, paths['raw'], manifest)
        for name, frame in [('fao_prices', fao), ('governorates', gov), ('raw_provenance', origins), ('wb_indicators', wb)]:
            write(frame, store / (name + '.csv'))
    if stage in {'all', 'clean'}:
        previous = paths['interim'] / 'market_match_review.csv'
        res = clean(read(store / 'fao_prices.csv'), cfg, read(store / 'governorates.csv'), read(previous) if previous.exists() else None)
        for name, frame in [('prices_clean', res.prices_clean), ('market_match_review', res.match_review),
                            ('series_breakdown', res.series_table), ('unit_conversion', res.unit_table)]:
            write(frame, store / (name + '.csv'))
        for name, frame in res.rejected.items():
            write(frame, store / 'rejected' / f'rejected_{name}.csv')
        write(res.changelog, paths['pipeline_reports'] / 'cleaning_changelog.csv')
        raw = read(store / 'fao_prices.csv')
        retained = res.prices_clean.set_index('row_id')
        audits = []
        for row in raw.itertuples():
            rid = str(row.row_id)
            if rid in retained.index:
                current = retained.loc[rid]
                outcome = 'retained'
            else:
                outcome = next((name for name, frame in res.rejected.items() if rid in set(frame.row_id.astype(str))), 'unknown')
            audits.append({'row_id': rid, 'steps_evaluated': '|'.join(res.changelog['step']),
                           'outcome': outcome, 'price_changed': rid in retained.index and abs(float(row.price) - float(retained.loc[rid, 'price_std'])) > .0001,
                           'extreme_flagged': bool(retained.loc[rid, 'is_extreme']) if rid in retained.index else False,
                           'changelog': 'reports/pipeline/cleaning_changelog.csv'})
        write(pd.DataFrame(audits), store / 'row_cleaning_audit.csv')
    if stage in {'all', 'integrate'}:
        merged, counts = integrate(read(store / 'prices_clean.csv'), read(store / 'governorates.csv'), read(store / 'wb_indicators.csv'), cfg['transformation']['date_formats'])
        write(merged, store / 'merged.csv')
        write(counts, paths['pipeline_reports'] / 'merge_counts.csv')
        (paths['pipeline_reports'] / 'integration_report.md').write_text('# Offline integration run\n\nBoth joins check many_to_one cardinality. Original Member 1 integration report is preserved.\n\n' + counts.to_csv(index=False), encoding='utf-8')


def run_transform(cfg, paths):
    store = paths['pipeline_interim']
    merged = read(store / 'merged.csv')
    selected, invalid = transform(merged, cfg)
    full, _ = transform(merged, cfg, apply_twist=False)
    lineage = selected.attrs['lineage'].merge(read(store / 'raw_provenance.csv'), on='row_id', how='left', validate='one_to_one')
    lineage['cleaning_audit'] = 'data/interim/pipeline/row_cleaning_audit.csv'
    if lineage['raw_file'].isna().any():
        raise ValueError('Missing raw provenance for a selected observation')
    write(selected, paths['interim'] / 'monthly_selected.csv')
    write(full, paths['interim'] / 'monthly.csv')
    write(lineage, store / 'monthly_lineage.csv')
    write(selected.attrs['exclusions'], store / 'transform_exclusions.csv')
    write(invalid, paths['rejected'] / 'rejected_invalid_dates.csv')
    (store / 'run_config.json').write_text(json.dumps(cfg, indent=2), encoding='utf-8')


def run_validation(cfg, paths):
    store = paths['pipeline_interim']
    report = validate(read(paths['interim'] / 'monthly_selected.csv'), read(store / 'merged.csv'), cfg,
                      read(paths['rejected'] / 'rejected_invalid_dates.csv'), read(store / 'fao_prices.csv'),
                      read(store / 'prices_clean.csv'), store / 'rejected', gov_df=read(store / 'governorates.csv'),
                      wb_df=read(store / 'wb_indicators.csv'), lineage=read(store / 'monthly_lineage.csv'),
                      exclusions=read(store / 'transform_exclusions.csv'))
    save_report(report, paths['reports'] / 'validation_report.csv')
    log.info('validation: %d/%d passed', report.passed.sum(), len(report))
    if not report.passed.all():
        raise ValueError('Validation failed; published files were not updated. See reports/validation_report.md')
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage', choices=['all', 'download', 'hash', 'ingest', 'clean', 'integrate', 'transform', 'validate', 'figures', 'publish'], default='all',
                        help='download = fetch new dated FAO and World Bank snapshots (needs internet); every other stage is offline')
    parser.add_argument('--aggregation', choices=['median', 'mean'])
    parser.add_argument('--sample', type=int, metavar='N',
                        help="examiner's sample: run only the download step on N records into data/raw/sample/, then stop")
    args = parser.parse_args(argv)
    cfg = yaml.safe_load((ROOT / 'config.yaml').read_text(encoding='utf-8'))
    paths = {key: (ROOT / value).resolve() for key, value in cfg['paths'].items()}
    configure_logging(paths['logs'] / 'pipeline.log', cfg['logging']['level'])
    try:
        if args.aggregation and args.stage not in {'all', 'transform'}:
            raise ValueError('--aggregation is valid only with all or transform')
        snapshot = paths['pipeline_interim'] / 'run_config.json'
        if args.stage in {'validate', 'figures', 'publish'}:
            cfg = json.loads(snapshot.read_text(encoding='utf-8'))
        if args.aggregation:
            cfg['transformation']['aggregation'] = args.aggregation
        log.info('pipeline start: %s aggregation=%s twist=%s', args.stage, cfg['transformation']['aggregation'], cfg['personal_twist'])
        if args.sample is not None or args.stage == 'download':
            if args.sample is not None and args.sample < 1:
                raise ValueError('--sample needs a positive number of records')
            n_fao = fetch_fao(cfg, paths['raw'], paths['manifest'], sample=args.sample)
            n_wb = fetch_wb(cfg, paths['raw'], paths['manifest'], sample=args.sample)
            log.info('download done: %d FAO series, %d World Bank records%s', n_fao, n_wb,
                     ' (sample in data/raw/sample, not in the manifest)' if args.sample else '')
            return 0
        if args.stage == 'hash':
            hash_check(paths['raw'], paths['manifest'])
            return 0
        prepare(cfg, paths, args.stage)
        if args.stage in {'ingest', 'clean', 'integrate'}:
            return 0
        if args.stage in {'all', 'transform'}:
            run_transform(cfg, paths)
        if args.stage == 'transform':
            return 0
        report = run_validation(cfg, paths)
        if args.stage == 'validate':
            return 0
        store = paths['pipeline_interim']
        monthly = read(paths['interim'] / 'monthly_selected.csv')
        if args.stage in {'all', 'figures'}:
            findings = build_figures(read(paths['interim'] / 'monthly.csv'), monthly, read(store / 'fao_prices.csv'),
                                     read(store / 'prices_clean.csv'), read(paths['pipeline_reports'] / 'merge_counts.csv'), paths['figures'])
            save_visualization_notes(findings, paths['reports'] / 'visualization_notes.md')
            (store / 'figures_state.json').write_text(json.dumps({'config': cfg, 'input_sha256': figure_inputs_fingerprint(cfg, paths)}, sort_keys=True), encoding='utf-8')
        if args.stage == 'figures':
            return 0
        figures_state = json.loads((store / 'figures_state.json').read_text(encoding='utf-8'))
        if figures_state['config'] != cfg or figures_state['input_sha256'] != figure_inputs_fingerprint(cfg, paths):
            raise ValueError('Figures are stale for this transformation; run --stage figures before publishing')
        findings = json.loads((paths['reports'] / 'visualization_notes.json').read_text(encoding='utf-8'))
        if len(findings) != 6 or any(not (paths['figures'] / name).is_file() for name in findings):
            raise ValueError('All six pipeline figures are required before publishing')
        publish(ROOT, paths, cfg, monthly, report, findings, read(store / 'fao_prices.csv'), read(store / 'prices_clean.csv'),
                read(store / 'wb_indicators.csv'), read(store / 'governorates.csv'), read(store / 'monthly_lineage.csv'), read(store / 'transform_exclusions.csv'))
        log.info('pipeline complete: %d final rows, six figures; upstream owner files preserved', len(monthly))
        return 0
    except Exception:
        log.exception('pipeline failed; inspect the stage inputs and rerun')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
````

</details>
