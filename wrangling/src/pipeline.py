"""One-command offline pipeline, with reusable stages and validation before publishing."""
import argparse
import hashlib
import json
import logging
from pathlib import Path

import pandas as pd
import yaml

from src.clean import clean
from src.hash_check import hash_check
from src.ingest_api import fetch_wb, ingest_api
from src.ingest_files import fetch_fao, ingest_files
from src.integrate import integrate
from src.logging_setup import configure_logging
from src.plot_utils import build_figures, save_visualization_notes
from src.publish import publish
from src.transform import transform
from src.validate import save_report, validate

ROOT = Path(__file__).resolve().parents[1]
log = logging.getLogger(__name__)


def read(path):
    return pd.read_csv(path, dtype={'row_id': str, 'date': str})


def write(frame, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False)


def figure_inputs_fingerprint(cfg, paths):
    """Prevent publishing old figures after saved data change with the same config."""
    digest = hashlib.sha256(json.dumps(cfg, sort_keys=True).encode('utf-8'))
    store = paths['pipeline_interim']
    for path in [paths['interim'] / 'monthly.csv', paths['interim'] / 'monthly_selected.csv',
                 store / 'fao_prices.csv', store / 'prices_clean.csv', paths['pipeline_reports'] / 'merge_counts.csv']:
        digest.update(path.name.encode('utf-8'))
        digest.update(path.read_bytes())
    return digest.hexdigest()


def prepare(cfg, paths, stage):
    """Keep the existing notebooks and their generated evidence byte-for-byte."""
    store = paths['pipeline_interim']
    store.mkdir(parents=True, exist_ok=True)
    if stage in {'all', 'ingest'}:
        manifest = hash_check(paths['raw'], paths['manifest'])
        fao, gov, origins = ingest_files(cfg, paths['raw'], manifest)
        wb = ingest_api(cfg, paths['raw'], manifest)
        for name, frame in [('fao_prices', fao), ('governorates', gov), ('raw_provenance', origins), ('wb_indicators', wb)]:
            write(frame, store / (name + '.csv'))
    if stage in {'all', 'clean'}:
        previous = paths['interim'] / 'market_match_review.csv'
        res = clean(read(store / 'fao_prices.csv'), cfg, read(store / 'governorates.csv'), read(previous) if previous.exists() else None)
        for name, frame in [('prices_clean', res.prices_clean), ('market_match_review', res.match_review),
                            ('series_breakdown', res.series_table), ('unit_conversion', res.unit_table)]:
            write(frame, store / (name + '.csv'))
        for name, frame in res.rejected.items():
            write(frame, store / 'rejected' / f'rejected_{name}.csv')
        write(res.changelog, paths['pipeline_reports'] / 'cleaning_changelog.csv')
        raw = read(store / 'fao_prices.csv')
        retained = res.prices_clean.set_index('row_id')
        audits = []
        for row in raw.itertuples():
            rid = str(row.row_id)
            if rid in retained.index:
                current = retained.loc[rid]
                outcome = 'retained'
            else:
                outcome = next((name for name, frame in res.rejected.items() if rid in set(frame.row_id.astype(str))), 'unknown')
            audits.append({'row_id': rid, 'steps_evaluated': '|'.join(res.changelog['step']),
                           'outcome': outcome, 'price_changed': rid in retained.index and abs(float(row.price) - float(retained.loc[rid, 'price_std'])) > .0001,
                           'extreme_flagged': bool(retained.loc[rid, 'is_extreme']) if rid in retained.index else False,
                           'changelog': 'reports/pipeline/cleaning_changelog.csv'})
        write(pd.DataFrame(audits), store / 'row_cleaning_audit.csv')
    if stage in {'all', 'integrate'}:
        merged, counts = integrate(read(store / 'prices_clean.csv'), read(store / 'governorates.csv'), read(store / 'wb_indicators.csv'), cfg['transformation']['date_formats'])
        write(merged, store / 'merged.csv')
        write(counts, paths['pipeline_reports'] / 'merge_counts.csv')
        (paths['pipeline_reports'] / 'integration_report.md').write_text('# Offline integration run\n\nBoth joins check many_to_one cardinality. Original Member 1 integration report is preserved.\n\n' + counts.to_csv(index=False), encoding='utf-8')


def run_transform(cfg, paths):
    store = paths['pipeline_interim']
    merged = read(store / 'merged.csv')
    selected, invalid = transform(merged, cfg)
    full, _ = transform(merged, cfg, apply_twist=False)
    lineage = selected.attrs['lineage'].merge(read(store / 'raw_provenance.csv'), on='row_id', how='left', validate='one_to_one')
    lineage['cleaning_audit'] = 'data/interim/pipeline/row_cleaning_audit.csv'
    if lineage['raw_file'].isna().any():
        raise ValueError('Missing raw provenance for a selected observation')
    write(selected, paths['interim'] / 'monthly_selected.csv')
    write(full, paths['interim'] / 'monthly.csv')
    write(lineage, store / 'monthly_lineage.csv')
    write(selected.attrs['exclusions'], store / 'transform_exclusions.csv')
    write(invalid, paths['rejected'] / 'rejected_invalid_dates.csv')
    (store / 'run_config.json').write_text(json.dumps(cfg, indent=2), encoding='utf-8')


def run_validation(cfg, paths):
    store = paths['pipeline_interim']
    report = validate(read(paths['interim'] / 'monthly_selected.csv'), read(store / 'merged.csv'), cfg,
                      read(paths['rejected'] / 'rejected_invalid_dates.csv'), read(store / 'fao_prices.csv'),
                      read(store / 'prices_clean.csv'), store / 'rejected', gov_df=read(store / 'governorates.csv'),
                      wb_df=read(store / 'wb_indicators.csv'), lineage=read(store / 'monthly_lineage.csv'),
                      exclusions=read(store / 'transform_exclusions.csv'))
    save_report(report, paths['reports'] / 'validation_report.csv')
    log.info('validation: %d/%d passed', report.passed.sum(), len(report))
    if not report.passed.all():
        raise ValueError('Validation failed; published files were not updated. See reports/validation_report.md')
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage', choices=['all', 'download', 'hash', 'ingest', 'clean', 'integrate', 'transform', 'validate', 'figures', 'publish'], default='all',
                        help='download = fetch new dated FAO and World Bank snapshots (needs internet); every other stage is offline')
    parser.add_argument('--aggregation', choices=['median', 'mean'])
    parser.add_argument('--sample', type=int, metavar='N',
                        help="examiner's sample: run only the download step on N records into data/raw/sample/, then stop")
    args = parser.parse_args(argv)
    cfg = yaml.safe_load((ROOT / 'config.yaml').read_text(encoding='utf-8'))
    paths = {key: (ROOT / value).resolve() for key, value in cfg['paths'].items()}
    configure_logging(paths['logs'] / 'pipeline.log', cfg['logging']['level'])
    try:
        if args.aggregation and args.stage not in {'all', 'transform'}:
            raise ValueError('--aggregation is valid only with all or transform')
        snapshot = paths['pipeline_interim'] / 'run_config.json'
        if args.stage in {'validate', 'figures', 'publish'}:
            cfg = json.loads(snapshot.read_text(encoding='utf-8'))
        if args.aggregation:
            cfg['transformation']['aggregation'] = args.aggregation
        log.info('pipeline start: %s aggregation=%s twist=%s', args.stage, cfg['transformation']['aggregation'], cfg['personal_twist'])
        if args.sample is not None or args.stage == 'download':
            if args.sample is not None and args.sample < 1:
                raise ValueError('--sample needs a positive number of records')
            n_fao = fetch_fao(cfg, paths['raw'], paths['manifest'], sample=args.sample)
            n_wb = fetch_wb(cfg, paths['raw'], paths['manifest'], sample=args.sample)
            log.info('download done: %d FAO series, %d World Bank records%s', n_fao, n_wb,
                     ' (sample in data/raw/sample, not in the manifest)' if args.sample else '')
            return 0
        if args.stage == 'hash':
            hash_check(paths['raw'], paths['manifest'])
            return 0
        prepare(cfg, paths, args.stage)
        if args.stage in {'ingest', 'clean', 'integrate'}:
            return 0
        if args.stage in {'all', 'transform'}:
            run_transform(cfg, paths)
        if args.stage == 'transform':
            return 0
        report = run_validation(cfg, paths)
        if args.stage == 'validate':
            return 0
        store = paths['pipeline_interim']
        monthly = read(paths['interim'] / 'monthly_selected.csv')
        if args.stage in {'all', 'figures'}:
            findings = build_figures(read(paths['interim'] / 'monthly.csv'), monthly, read(store / 'fao_prices.csv'),
                                     read(store / 'prices_clean.csv'), read(paths['pipeline_reports'] / 'merge_counts.csv'), paths['figures'])
            save_visualization_notes(findings, paths['reports'] / 'visualization_notes.md')
            (store / 'figures_state.json').write_text(json.dumps({'config': cfg, 'input_sha256': figure_inputs_fingerprint(cfg, paths)}, sort_keys=True), encoding='utf-8')
        if args.stage == 'figures':
            return 0
        figures_state = json.loads((store / 'figures_state.json').read_text(encoding='utf-8'))
        if figures_state['config'] != cfg or figures_state['input_sha256'] != figure_inputs_fingerprint(cfg, paths):
            raise ValueError('Figures are stale for this transformation; run --stage figures before publishing')
        findings = json.loads((paths['reports'] / 'visualization_notes.json').read_text(encoding='utf-8'))
        if len(findings) != 6 or any(not (paths['figures'] / name).is_file() for name in findings):
            raise ValueError('All six pipeline figures are required before publishing')
        publish(ROOT, paths, cfg, monthly, report, findings, read(store / 'fao_prices.csv'), read(store / 'prices_clean.csv'),
                read(store / 'wb_indicators.csv'), read(store / 'governorates.csv'), read(store / 'monthly_lineage.csv'), read(store / 'transform_exclusions.csv'))
        log.info('pipeline complete: %d final rows, six figures; upstream owner files preserved', len(monthly))
        return 0
    except Exception:
        log.exception('pipeline failed; inspect the stage inputs and rerun')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
