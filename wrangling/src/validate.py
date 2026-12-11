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
