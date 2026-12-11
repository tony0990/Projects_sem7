"""Six pandas figures, written to Member 3 filenames to preserve team figures."""
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pandas as pd

from src.text_features import parse_series_name


def _save(ax, path, title, xlabel, ylabel):
    ax.set_title(title)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.figure.tight_layout()
    ax.figure.savefig(path, dpi=150, bbox_inches='tight')
    plt.close(ax.figure)


def _empty(title):
    _, ax = plt.subplots(figsize=(9, 4))
    ax.text(.5, .5, title, ha='center', va='center', transform=ax.transAxes)
    return ax


def build_figures(all_monthly, selected_monthly, raw, clean, merge_counts, figures_dir):
    out = Path(figures_dir)
    out.mkdir(parents=True, exist_ok=True)
    notes = {}
    retail = all_monthly.loc[all_monthly['price_type'].str.casefold().eq('retail')].copy()
    chosen = retail.loc[retail['commodity'].str.contains('flour|rice', case=False, regex=True)].copy()
    filename = 'fig_m3_wheat_rice.png'
    if chosen.empty:
        ax = _empty('No wheat flour or rice observations in this window')
        finding = 'No wheat flour or rice retail rows occur in the configured window.'
    else:
        chosen['month'] = pd.to_datetime(chosen['month'], format='%Y-%m', utc=True)
        data = chosen.pivot_table(index='month', columns=['commodity', 'market'], values='median_price', aggfunc='median')
        months = pd.date_range(data.index.min(), data.index.max(), freq='MS', tz='UTC')
        ax = data.reindex(months).plot.line(figsize=(11, 5), linewidth=1.6)
        ax.legend(title='Commodity / market', fontsize=8)
        finding = f'{len(chosen)} monthly observations cover {chosen.commodity.nunique()} wheat flour/rice series. Missing months remain gaps; this context chart uses all commodities before the Rice category filter.'
    _save(ax, out / filename, 'Wheat flour and rice retail prices over time', 'Month (UTC)', 'Monthly price (EGP/kg)')
    notes[filename] = finding

    def commodity(name):
        try:
            return parse_series_name(name)['commodity']
        except (ValueError, TypeError):
            return None

    before = raw.copy()
    before['commodity'] = before['series_name'].map(commodity)
    before['price'] = pd.to_numeric(before['price'], errors='coerce')
    filename = 'fig_m3_units_box.png'
    labels = sorted(set(before.commodity.dropna()) & set(clean.commodity.dropna()))
    _, axes = plt.subplots(2, 1, figsize=(13, 10))
    for ax, frame, value, title in [(axes[0], before, 'price', 'Before conversion: source units'),
                                   (axes[1], clean, 'price_std', 'After conversion: configured standard units')]:
        samples = pd.DataFrame({name: frame.loc[frame.commodity.eq(name), value].reset_index(drop=True) for name in labels})
        if samples.empty:
            ax.text(.5, .5, 'No numeric observations', ha='center', transform=ax.transAxes)
        else:
            samples.plot.box(ax=ax, rot=60, grid=True)
        ax.set_title(title)
        ax.set_xlabel('Commodity (alphabetical; compare each commodity within its own unit)')
        ax.set_ylabel('Price (EGP per source / standard unit)')
    axes[0].figure.suptitle('Unit conversion by commodity; kg, L and unit remain distinct')
    axes[0].figure.tight_layout(rect=[0, 0, 1, .97])
    axes[0].figure.savefig(out / filename, dpi=150, bbox_inches='tight')
    plt.close(axes[0].figure)
    paired = before[['row_id', 'price']].merge(clean[['row_id', 'price_std']], on='row_id', validate='one_to_one')
    changed = int((paired.price - paired.price_std).abs().gt(.0001).sum())
    notes[filename] = f'The box plots cover {len(labels)} commodities; {changed}/{len(paired)} retained prices change numerically under unit conversion. Commodities retain their configured kg, L or unit denominator and are not pooled across units.'

    filename = 'fig_m3_yoy.png'
    newest = selected_monthly['month'].max() if len(selected_monthly) else None
    latest = selected_monthly.loc[selected_monthly['month'].eq(newest)].dropna(subset=['yoy_pct'])
    values = latest.groupby('commodity')['yoy_pct'].median().sort_values()
    ax = values.plot.barh(figsize=(9, max(4, .45 * len(values)))) if len(values) else _empty('No twelve-month comparison in the latest month')
    _save(ax, out / filename, f'Rice year-over-year change: {newest or "no observations"}', 'Change from same month one year earlier (%)', 'Commodity (sorted by change)')
    notes[filename] = (f'For the actual latest month, {newest}, {values.idxmax()} has the highest YoY change at {values.max():.1f}%; {len(values)} commodities have a valid comparison.' if len(values) else f'No valid YoY comparison is available for the actual latest month {newest}; an older month is not substituted.')

    filename = 'fig_m3_missing.png'
    raw_fields = {'date': 'date', 'price': 'price', 'commodity': 'commodity', 'unit': 'unit'}
    clean_fields = {'date': 'date', 'price': 'price_std', 'commodity': 'commodity', 'unit': 'std_unit'}
    missing = pd.DataFrame({'Raw': {name: before[col].isna().mean() * 100 for name, col in raw_fields.items()},
                            'Clean': {name: clean[col].isna().mean() * 100 for name, col in clean_fields.items()}}).sort_index()
    ax = missing.plot.barh(figsize=(9, 4))
    ax.set_xlim(0, max(1., float(missing.max().max()) * 1.2))
    for bar in ax.patches:
        ax.annotate(f'{bar.get_width():.1f}%', (bar.get_width(), bar.get_y() + bar.get_height()/2),
                    xytext=(4, 0), textcoords='offset points', va='center', fontsize=8)
    _save(ax, out / filename, 'Missing values before and after cleaning', 'Missing values (%)', 'Comparable field')
    notes[filename] = f'The largest raw missing share is {missing.Raw.max():.1f}%, compared with {missing.Clean.max():.1f}% after cleaning. Missing calendar months are absent observations and are reported separately, not counted as empty cells.'

    filename = 'fig_m3_numeric_before_after.png'
    flour = 'Wheat (flour)'
    sample = pd.DataFrame({'Before cleaning': before.loc[before.commodity.eq(flour), 'price'].reset_index(drop=True),
                           'After cleaning': clean.loc[clean.commodity.eq(flour), 'price_std'].reset_index(drop=True)})
    ax = sample.plot.box(figsize=(8, 4), grid=True) if len(sample) else _empty('No wheat flour observations')
    _save(ax, out / filename, 'Wheat flour distribution before and after cleaning', 'Processing stage', 'Price (EGP/kg for this source commodity)')
    notes[filename] = f'Wheat flour has {sample["Before cleaning"].count()} source prices and {sample["After cleaning"].count()} retained prices. Source and standard units are both kg in this snapshot; extreme observations remain flagged rather than removed.'

    filename = 'fig_m3_merge_matches.png'
    main = merge_counts.loc[merge_counts['merge'].str.contains('main')].iloc[0]
    counts = pd.Series({'Matched price rows': main['both'], 'Price rows only': main['left_only'], 'World Bank years only': main['right_only']}).sort_values(ascending=False)
    ax = counts.plot.bar(figsize=(9, 4), rot=0)
    for i, value in enumerate(counts):
        ax.annotate(str(value), (i, value), ha='center', va='bottom')
    _save(ax, out / filename, 'Main price to World Bank merge: both sides and unmatched', 'Merge outcome (right-only records are annual years)', 'Records (count)')
    notes[filename] = f'{main["both"]} price rows match a World Bank year; {main["left_only"]} price rows have no indicator year, and {main["right_only"]} World Bank annual years have no prices. Right-only years are counted for diagnostics and not published as price rows.'
    return notes


def save_visualization_notes(findings, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ['# Visualization notes', '', 'Context figures use the unfiltered monthly table; the YoY chart uses the selected Rice category.', '']
    for filename, finding in findings.items():
        lines += [f'## {filename}', '', f'![{filename}](figures/{filename})', '', finding, '']
    path.write_text('\n'.join(lines), encoding='utf-8')
    path.with_suffix('.json').write_text(json.dumps(findings, indent=2), encoding='utf-8')
