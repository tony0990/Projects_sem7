"""Shared UTC logging for the pipeline and unchanged Member 2 modules."""
import logging
import time
from pathlib import Path


def configure_logging(log_path, level='INFO'):
    path = Path(log_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(getattr(logging, str(level).upper()))
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()
    formatter = logging.Formatter('%(asctime)sZ %(levelname)s %(name)s: %(message)s', '%Y-%m-%dT%H:%M:%S')
    formatter.converter = time.gmtime
    for handler in (logging.FileHandler(path, encoding='utf-8'), logging.StreamHandler()):
        handler.setFormatter(formatter)
        root.addHandler(handler)
    return root
