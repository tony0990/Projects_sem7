"""Read and check every saved World Bank page, following Member 1's notebook."""
import json
import logging

import pandas as pd

from src.hash_check import latest_raw

log = logging.getLogger(__name__)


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
