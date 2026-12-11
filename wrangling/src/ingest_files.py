"""Offline equivalent of Member 1 ingestion; original notebooks stay unchanged."""
import json
import logging

import pandas as pd

from src.hash_check import latest_raw
from src.scrape import parse_governorates

log = logging.getLogger(__name__)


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
