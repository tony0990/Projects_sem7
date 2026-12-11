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
