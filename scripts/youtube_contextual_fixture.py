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


@contextmanager
def native_campaign(catalog_rows):
    with TemporaryDirectory(prefix='contextual-benchmark-') as directory:
        root = Path(directory)
        path, media = root / 'authored.sqlite3', root / 'media'
        media.mkdir()
        for example in EXAMPLES:
            for name in {example.preview, *(take[2] for take in example.takes)}:
                (media / name).write_bytes(('Authored benchmark media: ' + name).encode())
        runtime = create_runtime(path, media_dir=media)
        catalog = runtime.planner.catalogs.register('Authored contextual benchmark', catalog_rows)
        with patch.object(runtime.planner.remote, 'next_turn', side_effect=AssertionError('No model inference')), \
             patch.object(runtime.planner.classifier, 'classify', side_effect=AssertionError('No classifier inference')):
            yield runtime, catalog, path
