"""Regression tests for the audit findings and the complete offline publication."""
import copy
import hashlib
import json
import logging
import shutil
import socket
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from src import pipeline
from src.hash_check import hash_check
from src.logging_setup import configure_logging
from src.plot_utils import build_figures
from src.transform import parse_dates, transform
from src.validate import validate

REPO = Path(__file__).resolve().parents[1]
CFG = yaml.safe_load((REPO / 'config.yaml').read_text(encoding='utf-8'))
# The counts below (259 rows) belong to the December 2026 snapshot; the monthly refresh adds newer raw files,
# so the offline build is pinned to the snapshot files dated up to this day.
REFERENCE_SNAPSHOT = '20261209'


def test_dates_rejected_and_logged_and_calendar_yoy_handles_gaps(caplog):
    source = pd.DataFrame([
        ['a', '2024-01-01', 10], ['b', '2024-01-02', 20], ['c', '2024-01-03', 90],
        ['d', '2025-01-01', 40], ['e', 'not-a-date', 3], ['f', '2026-01-01', 80],
    ], columns=['row_id', 'date', 'price_std'])
    source = source.assign(market='National Average', governorate='national', commodity='Rice (packaged)',
                           price_type='Retail', std_unit='EGP/kg', inflation_pct=5., usd_egp=15.)
    with caplog.at_level(logging.WARNING):
        median, rejected = transform(source, CFG)
    cfg = copy.deepcopy(CFG)
    cfg['transformation']['aggregation'] = 'mean'
    mean, _ = transform(source, cfg)
    assert median.median_price.tolist() == [20., 40., 80.]
    assert mean.median_price.tolist() == [40., 40., 80.]
    assert median.yoy_pct.iloc[1:].tolist() == [100., 100.]
    assert mean.yoy_pct.iloc[1:].tolist() == [0., 100.]
    assert rejected.row_id.tolist() == ['e'] and rejected.reject_reason.notna().all()
    assert 'row_id=e' in caplog.text and 'not-a-date' in caplog.text
    assert len(median) == 3  # missing months were not invented
    parsed, invalid = parse_dates(pd.Series(['2024-01-01', '01/02/2024']), ['%Y-%m-%d'])
    assert str(parsed.dtype) == 'datetime64[ns, UTC]' and invalid.tolist() == [False, True]


def test_rice_category_keeps_both_variants_and_accounts_for_exclusions():
    source = pd.read_csv(REPO / 'data/interim/merged.csv')
    result, invalid = transform(source, CFG)
    assert set(result.commodity) == {'Rice (packaged)', 'Rice (unpackaged)'}
    assert len(result) == 259
    assert len(result.attrs['lineage']) + len(result.attrs['exclusions']) + len(invalid) == len(source)


@pytest.fixture(scope='module')
def built_project(tmp_path_factory):
    root = tmp_path_factory.mktemp('fresh_offline')
    shutil.copytree(REPO / 'data/raw', root / 'data/raw')
    manifest = pd.read_csv(root / 'data/raw/MANIFEST.csv', dtype=str)
    stamp = manifest['file'].str.extract(r'_(\d{8})\.\w+$')[0]
    manifest[stamp <= REFERENCE_SNAPSHOT].to_csv(root / 'data/raw/MANIFEST.csv', index=False)
    shutil.copy2(REPO / 'config.yaml', root / 'config.yaml')
    (root / 'reports').mkdir()
    for name in ['readme_member1_original.md', 'readme_member2.md']:
        shutil.copy2(REPO / 'reports' / name, root / 'reports' / name)
    # All interim/final products are absent, and every socket connection is denied.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(pipeline, 'ROOT', root)
        def deny_network(*args, **kwargs):
            raise AssertionError('offline pipeline attempted a network connection')
        patch.setattr(socket.socket, 'connect', deny_network)
        assert pipeline.main([]) == 0
    return root


def _validation_inputs(root):
    stage = root / 'data/interim/pipeline'
    read = pipeline.read
    return dict(final_df=read(root / 'data/final/food_prices_monthly.csv'), merged_df=read(stage / 'merged.csv'),
                cfg=copy.deepcopy(CFG), invalid_dates=read(root / 'data/rejected/rejected_invalid_dates.csv'),
                raw_df=read(stage / 'fao_prices.csv'), clean_df=read(stage / 'prices_clean.csv'),
                rejected_dir=stage / 'rejected', gov_df=read(stage / 'governorates.csv'),
                wb_df=read(stage / 'wb_indicators.csv'), lineage=read(stage / 'monthly_lineage.csv'),
                exclusions=read(stage / 'transform_exclusions.csv'))


@pytest.mark.parametrize('defect,check_name', [
    ('governorate', 'governorates occur in the reference list or are national'),
    ('infinite_price', 'prices are finite and greater than zero'),
    ('unit', 'units equal the configured standard for each commodity'),
    ('exchange', 'merged: usd_egp matches World Bank reference'),
    ('duplicate', 'monthly series keys are unique'),
    ('lineage', 'every final row has raw row lineage'),
])
def test_reference_checks_reject_corrupted_data(built_project, defect, check_name):
    args = _validation_inputs(built_project)
    if defect == 'governorate':
        args['final_df'].loc[0, 'governorate'] = 'not-a-real-governorate'
    elif defect == 'infinite_price':
        args['final_df'].loc[0, 'median_price'] = np.inf
    elif defect == 'unit':
        args['merged_df']['std_unit'] = 'wrong-unit'
    elif defect == 'exchange':
        args['merged_df']['usd_egp'] = np.nan
    elif defect == 'duplicate':
        args['final_df'] = pd.concat([args['final_df'], args['final_df'].iloc[[0]].assign(governorate='Cairo')], ignore_index=True)
    elif defect == 'lineage':
        args['lineage'] = args['lineage'].iloc[1:]
    report = validate(**args)
    assert not bool(report.set_index('check').loc[check_name, 'passed'])


def test_offline_publication_and_raw_traceability(built_project):
    root = built_project
    result = pd.read_csv(root / 'data/final/food_prices_monthly.csv')
    assert len(result) == 259 and result.commodity.nunique() == 2
    report = pd.read_csv(root / 'reports/validation_report.csv')
    assert len(report) >= 8 and report.passed.all()
    assert len(list((root / 'reports/figures').glob('fig_m3_*.png'))) == 6
    lineage = pd.read_csv(root / 'data/final/food_prices_monthly_lineage.csv')
    for row in lineage.sample(3, random_state=3).itertuples():
        raw = json.loads((root / 'data/raw' / row.raw_file).read_text(encoding='utf-8'))
        observation = next(r for r in raw['datapoints'] if str(r['id']) == str(row.source_id))
        assert float(observation['price_value']) == row.price_std
    assert 'member2: clean done' in (root / 'logs/pipeline.log').read_text(encoding='utf-8')
    assert '259' in (root / 'README.md').read_text(encoding='utf-8')


def test_latest_month_plot_does_not_substitute_an_older_yoy(built_project, tmp_path):
    root = built_project
    stage = root / 'data/interim/pipeline'
    selected = pd.read_csv(root / 'data/final/food_prices_monthly.csv')
    latest = selected.month.max()
    selected.loc[selected.month.eq(latest), 'yoy_pct'] = np.nan
    findings = build_figures(pd.read_csv(root / 'data/interim/monthly.csv'), selected,
                             pd.read_csv(stage / 'fao_prices.csv'), pd.read_csv(stage / 'prices_clean.csv'),
                             pd.read_csv(root / 'reports/pipeline/merge_counts.csv'), tmp_path)
    assert latest in findings['fig_m3_yoy.png']
    assert 'older month is not substituted' in findings['fig_m3_yoy.png']


def test_stage_transform_runs_alone_and_validation_blocks_publication(built_project, monkeypatch):
    root = built_project
    monkeypatch.setattr(pipeline, 'ROOT', root)
    target = root / 'data/final/food_prices_monthly.csv'
    published = target.read_bytes()
    monkeypatch.setattr(pipeline, 'ingest_files', lambda *a: pytest.fail('transform stage ran ingestion'))
    monkeypatch.setattr(pipeline, 'build_figures', lambda *a: pytest.fail('transform stage ran figures'))
    assert pipeline.main(['--stage', 'transform', '--aggregation', 'mean']) == 0
    assert target.read_bytes() == published
    assert json.loads((root / 'data/interim/pipeline/run_config.json').read_text())['transformation']['aggregation'] == 'mean'
    candidate = root / 'data/interim/monthly_selected.csv'
    data = pd.read_csv(candidate)
    data.loc[0, 'median_price'] = -1
    data.to_csv(candidate, index=False)
    assert pipeline.main(['--stage', 'publish']) == 1
    assert target.read_bytes() == published


def test_hash_mismatch_fails_before_any_processing(tmp_path):
    raw = tmp_path / 'raw'
    raw.mkdir()
    (raw / 'a.json').write_text('tampered')
    manifest = raw / 'MANIFEST.csv'
    pd.DataFrame([{'file': 'a.json', 'sha256': hashlib.sha256(b'original').hexdigest()}]).to_csv(manifest, index=False)
    with pytest.raises(ValueError, match='hash check failed'):
        hash_check(raw, manifest)
