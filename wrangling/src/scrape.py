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
