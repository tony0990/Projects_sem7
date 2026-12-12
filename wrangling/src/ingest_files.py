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
