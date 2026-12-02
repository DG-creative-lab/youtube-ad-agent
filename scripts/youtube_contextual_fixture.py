"""Authored temporary native inputs; expected labels never enter the runtime."""
from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest.mock import patch

from campaign_agent.bootstrap.runtime import create_runtime
from campaign_agent.creatives import EXAMPLES


def native_snapshot(path):
    with closing(sqlite3.connect(path)) as db:
        return tuple(db.iterdump())


def seed_native_campaign(root, catalog_rows):
    """The same authored source facts, optionally retained for receipt inspection."""
    root = Path(root)
    path, media = root / 'authored.sqlite3', root / 'media'
    if path.exists() or media.exists():
        raise ValueError('Use a fresh authored evaluation directory.')
    media.mkdir(parents=True)
    for example in EXAMPLES:
        for name in {example.preview, *(take[2] for take in example.takes)}:
            (media / name).write_bytes(('Authored benchmark media: ' + name).encode())
    runtime = create_runtime(path, media_dir=media)
    catalog = runtime.planner.catalogs.register('Authored contextual benchmark', catalog_rows)
    return runtime, catalog, path


@contextmanager
def native_campaign(catalog_rows):
    with TemporaryDirectory(prefix='contextual-benchmark-') as directory:
        runtime, catalog, path = seed_native_campaign(directory, catalog_rows)
        with patch.object(runtime.planner.remote, 'next_turn', side_effect=AssertionError('No model inference')), \
             patch.object(runtime.planner.classifier, 'classify', side_effect=AssertionError('No classifier inference')):
            yield runtime, catalog, path
