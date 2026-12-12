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
