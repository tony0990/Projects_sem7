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
