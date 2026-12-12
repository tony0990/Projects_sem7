"""Member 1's manifest contract, exposed for the offline Member 3 runner."""
import hashlib
import logging
from pathlib import Path

import pandas as pd

log = logging.getLogger(__name__)


def hash_check(raw_dir, manifest_path):
    raw_dir = Path(raw_dir).resolve()
    manifest = pd.read_csv(manifest_path, dtype=str)
    if manifest.empty or manifest['file'].duplicated().any():
        raise ValueError('Manifest must contain unique, non-empty file entries')
    for row in manifest.itertuples(index=False):
        path = (raw_dir / row.file).resolve()
        if not path.is_relative_to(raw_dir):
            raise ValueError(f'Manifest path escapes raw directory: {row.file}')
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != row.sha256:
            raise ValueError(f'Raw hash check failed: {row.file}')
        log.info('hash check OK %s', row.file)
    log.info('hash check passed for %d raw files', len(manifest))
    return manifest


def save_raw(response, path):
    """Write a download byte for byte. An existing raw file is never overwritten (raw is sacred)."""
    path = Path(path)
    if path.exists():
        log.info('raw file exists, kept untouched: %s', path.name)
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(response.content)
    return path


def latest_raw(manifest, raw_dir, prefix):
    names = sorted(n for n in manifest['file'] if n.startswith(prefix))
    if not names:
        raise FileNotFoundError(f'No cached snapshot in manifest for {prefix}')
    newest = max(Path(n).stem.rsplit('_', 1)[-1] for n in names)
    return [Path(raw_dir) / n for n in names if Path(n).stem.endswith('_' + newest)]
