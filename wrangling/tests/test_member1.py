"""Member 1 download code: paging stops at the server's last page, raw files and manifest rows are written,
the sample run stays out of the manifest, and an existing raw file is never overwritten."""
import json

import pandas as pd

import src.ingest_api as ingest_api
import src.ingest_files as ingest_files
from src.hash_check import hash_check, save_raw

CFG = {
    'http': {'user_agent': 'test', 'pause_s': 0},
    'worldbank': {'base_url': 'https://wb.test/{indicator}', 'indicators': {'inflation_pct': 'INF', 'usd_egp': 'FX'},
                  'date_range': '2010:2012', 'per_page': 2},
    'fao': {'catalog_url': 'https://fao.test/catalog', 'prices_url': 'https://fao.test/{uuid}/', 'country_iso3': 'EGY'},
}


class Fake:
    def __init__(self, url, payload):
        self.url, self.content, self._payload = url, json.dumps(payload).encode(), payload

    def json(self):
        return self._payload


def wb_server(calls):
    records = [{'countryiso3code': 'EGY', 'date': str(y), 'value': 1.0} for y in (2012, 2011, 2010)]

    def get(url, cfg, ua):
        calls.append(url)
        per_page = int(url.split('per_page=')[1].split('&')[0])
        page = int(url.split('page=')[-1])
        pages = -(-len(records) // per_page)
        return Fake(url, [{'page': page, 'pages': pages, 'total': len(records)},
                          records[(page - 1) * per_page: page * per_page]])
    return get


def test_fetch_wb_reads_every_page_and_registers_them(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(ingest_api, '_get', wb_server(calls))
    manifest = tmp_path / 'MANIFEST.csv'
    assert ingest_api.fetch_wb(CFG, tmp_path, manifest) == 6
    assert len(calls) == 4                                   # 3 records at 2 per page -> exactly 2 pages each
    m = pd.read_csv(manifest, dtype=str)
    assert sorted(m['rows']) == ['1', '1', '2', '2'] and m['file'].str.startswith('wb_').all()
    assert len(hash_check(tmp_path, manifest)) == 4
    wb = ingest_api.ingest_api({**CFG, 'fao': {'country_iso3': 'EGY'}}, tmp_path, m)
    assert list(wb['year']) == [2010, 2011, 2012]


def test_sample_run_stays_out_of_the_manifest(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(ingest_api, '_get', wb_server(calls))
    assert ingest_api.fetch_wb(CFG, tmp_path, tmp_path / 'MANIFEST.csv', sample=10) == 6
    assert len(calls) == 2 and (tmp_path / 'sample').is_dir()
    assert not (tmp_path / 'MANIFEST.csv').exists()


def test_fetch_fao_keeps_only_egypt(tmp_path, monkeypatch):
    catalog = {'results': [
        {'uuid': 'aaaaaaaa-1', 'iso3_country_code': 'EGY', 'market_name': 'National Average', 'commodity_name': 'Rice',
         'price_type': 'RETAIL', 'currency': 'EGP', 'measure_unit_label': 'Kg'},
        {'uuid': 'bbbbbbbb-2', 'iso3_country_code': 'AFG', 'market_name': 'Kabul', 'commodity_name': 'Rice',
         'price_type': 'RETAIL', 'currency': 'AFN', 'measure_unit_label': 'Kg'}]}

    def get(url, cfg, ua):
        if url.endswith('catalog'):
            return Fake(url, catalog)
        return Fake(url, {'uuid': 'aaaaaaaa-1', 'datapoints': [{'id': 1, 'price_value': 10, 'date': '2020-01-01'}]})
    monkeypatch.setattr(ingest_files, '_get', get)
    assert ingest_files.fetch_fao(CFG, tmp_path, tmp_path / 'MANIFEST.csv') == 1
    names = set(pd.read_csv(tmp_path / 'MANIFEST.csv')['file'])
    assert any(n.startswith('fao_prices_aaaaaaaa_') for n in names) and not any('bbbbbbbb' in n for n in names)


def test_save_raw_never_overwrites(tmp_path):
    path = tmp_path / 'raw.json'
    path.write_bytes(b'original')
    save_raw(Fake('u', {'new': 1}), path)
    assert path.read_bytes() == b'original'
