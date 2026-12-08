"""Private configuration and durable quota/recovery facts. Stores no API content."""
from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

from campaign_agent.domain.fingerprints import package_fingerprint
from campaign_agent.domain.metadata_authorization import configuration, MetadataAccessError
from campaign_agent.ports.live_metadata import MetadataCapture


class ConfiguredMetadataAccess:
    def __init__(self, path, source_store, *, clock):
        self.path, self.source_store, self.clock = Path(path), source_store, clock
        self.value, _, self.reference = self._load()

    def _load(self):
        try:
            raw = self.path.read_bytes()
            if len(raw) > 16000:
                raise ValueError()
            value = configuration(json.loads(raw))
            if value['source_store_id'] != self.source_store:
                raise MetadataAccessError('authorization_changed')
            key_path = Path(value['key_file'])
            if key_path.stat().st_mode & 0o077:
                raise ValueError()
            raw_key = key_path.read_bytes()
            if len(raw_key) > 4096:
                raise ValueError()
            key_data = json.loads(raw_key)
            if not isinstance(key_data, dict) or set(key_data) != {'key'}:
                raise ValueError()
            key = key_data['key']
            if not isinstance(key, str) or not re.fullmatch(r'AIza[A-Za-z0-9_-]{35}', key):
                raise ValueError()
            reference = package_fingerprint({'configuration':value,
                'credential_fingerprint':hashlib.sha256(key.encode()).hexdigest()})
            return value, key, reference
        except (OSError, ValueError, TypeError, KeyError):
            raise MetadataAccessError('configuration_unavailable') from None

    def require(self, campaign, reference=None):
        value, key, current = self._load()
        if current != self.reference or reference is not None and reference != current:
            raise MetadataAccessError('authorization_changed')
        if not value['issued_at'] <= self.clock() < value['expires_at']:
            raise MetadataAccessError('authorization_expired')
        if campaign not in value['campaign_ids']:
            raise MetadataAccessError('campaign_not_authorized')
        return value, key


DDL = (
    'CREATE TABLE metadata_identity (identity TEXT PRIMARY KEY)',
    'CREATE TABLE metadata_generations (scope TEXT PRIMARY KEY, generation INTEGER NOT NULL)',
    '''CREATE TABLE metadata_operations (scope TEXT, operation TEXT, digest TEXT NOT NULL,
       authorization TEXT NOT NULL, capture TEXT NOT NULL, generation INTEGER NOT NULL,
       state TEXT NOT NULL, created REAL NOT NULL, PRIMARY KEY(scope,operation))''',
    "CREATE TABLE metadata_reservations (project TEXT, scope TEXT, operation TEXT, created REAL, bucket TEXT NOT NULL DEFAULT 'metadata')",
    '''CREATE TABLE metadata_forget_commands (scope TEXT, operation TEXT, digest TEXT NOT NULL,
       generation INTEGER NOT NULL, PRIMARY KEY(scope,operation))''',
)


class SQLiteMetadataLedger:
    @classmethod
    def initialize(cls, path, identity):
        path = Path(path)
        if not re.fullmatch('[0-9a-f]{32}', identity):
            raise MetadataAccessError('quota_unavailable')
        if path.exists():
            ledger=cls(path,identity)
            with ledger.unit(True) as db:
                if 'bucket' not in {x[1] for x in db.execute('PRAGMA table_info(metadata_reservations)')}:
                    db.execute("ALTER TABLE metadata_reservations ADD COLUMN bucket TEXT NOT NULL DEFAULT 'metadata'")
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            os.close(descriptor)
            with closing(sqlite3.connect(path)) as db, db:
                for sql in DDL:
                    db.execute(sql)
                db.execute('INSERT INTO metadata_identity VALUES(?)',(identity,))
        except (OSError, sqlite3.Error):
            raise MetadataAccessError('quota_unavailable') from None

    def __init__(self, path, identity):
        self.path, self.identity = Path(path).resolve(), identity
        with self.unit():
            pass

    @contextmanager
    def unit(self, write=False):
        try:
            with closing(sqlite3.connect(self.path.as_uri()+'?mode=rw', uri=True, timeout=5)) as db, db:
                db.execute('PRAGMA secure_delete=ON')
                db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
                rows = db.execute('SELECT identity FROM metadata_identity').fetchall()
                if rows != [(self.identity,)]:
                    raise MetadataAccessError('quota_unavailable')
                yield db
        except (sqlite3.Error, OSError):
            raise MetadataAccessError('quota_unavailable') from None

    @staticmethod
    def _generation(db, scope):
        row = db.execute('SELECT generation FROM metadata_generations WHERE scope=?',(scope,)).fetchone()
        return row[0] if row else 0

    def generation(self, scope):
        with self.unit() as db:
            return self._generation(db, scope)

    def admit(self, scope, operation, digest, authorization, now):
        with self.unit(True) as db:
            row = db.execute('SELECT digest,authorization,capture,generation,state FROM metadata_operations WHERE scope=? AND operation=?',(scope,operation)).fetchone()
            generation = self._generation(db, scope)
            if row:
                if row[:2] != (digest, authorization):
                    raise MetadataAccessError('operation_conflict')
                if row[3] != generation or row[4] == 'deleted':
                    raise MetadataAccessError('metadata_forgotten')
                return MetadataCapture(scope,operation,row[2],authorization,row[3]), False
            capture = MetadataCapture(scope,operation,uuid4().hex,authorization,generation)
            db.execute('INSERT INTO metadata_operations VALUES(?,?,?,?,?,?,?,?)',
                (scope,operation,digest,authorization,capture.capture_id,generation,'pending',now))
            return capture, True

    def _row(self, db, capture):
        row = db.execute('SELECT authorization,capture,generation,state FROM metadata_operations WHERE scope=? AND operation=?',
                         (capture.scope,capture.operation)).fetchone()
        if (row is None or row[:3] != (capture.authorization,capture.capture_id,capture.generation)
                or row[2] != self._generation(db,capture.scope) or row[3] == 'deleted'):
            raise MetadataAccessError('metadata_forgotten')
        return row

    def validate(self, capture):
        with self.unit() as db:
            return self._row(db,capture)[3]

    def reserve(self, capture, project, total, per_operation, now, *, bucket='metadata', search_total=0):
        with self.unit(True) as db:
            if self._row(db,capture)[3] != 'pending':
                raise MetadataAccessError('operation_conflict')
            used = db.execute('SELECT COUNT(*) FROM metadata_reservations WHERE project=? AND created>=?',(project,now-86400)).fetchone()[0]
            operation_used = db.execute('SELECT COUNT(*) FROM metadata_reservations WHERE scope=? AND operation=?',(capture.scope,capture.operation)).fetchone()[0]
            if used >= total or operation_used >= per_operation:
                raise MetadataAccessError('quota_exhausted')
            modern='bucket' in {x[1] for x in db.execute('PRAGMA table_info(metadata_reservations)')}
            if bucket=='search':
                if not modern:raise MetadataAccessError('quota_unavailable')
                searches=db.execute("SELECT COUNT(*) FROM metadata_reservations WHERE project=? AND created>=? AND bucket='search'",(project,now-86400)).fetchone()[0]
                if searches>=search_total:raise MetadataAccessError('quota_exhausted')
            elif bucket!='metadata':raise MetadataAccessError('configuration_unavailable')
            if modern:
                db.execute('INSERT INTO metadata_reservations(project,scope,operation,created,bucket) VALUES(?,?,?,?,?)',(project,capture.scope,capture.operation,now,bucket))
            else:
                db.execute('INSERT INTO metadata_reservations(project,scope,operation,created) VALUES(?,?,?,?)',(project,capture.scope,capture.operation,now))

    def reserved(self, capture):
        with self.unit() as db:
            self._row(db,capture)
            return db.execute('SELECT COUNT(*) FROM metadata_reservations WHERE scope=? AND operation=?',(capture.scope,capture.operation)).fetchone()[0]

    def remaining(self, project, total, now):
        with self.unit() as db:
            used = db.execute('SELECT COUNT(*) FROM metadata_reservations WHERE project=? AND created>=?',(project,now-86400)).fetchone()[0]
            return max(0,total-used)

    def remaining_searches(self, project, total, now):
        with self.unit() as db:
            if 'bucket' not in {x[1] for x in db.execute('PRAGMA table_info(metadata_reservations)')}:
                raise MetadataAccessError('quota_unavailable')
            used=db.execute("SELECT COUNT(*) FROM metadata_reservations WHERE project=? AND created>=? AND bucket='search'",(project,now-86400)).fetchone()[0]
            return max(0,total-used)

    def state(self, capture, state):
        with self.unit(True) as db:
            old = self._row(db,capture)[3]
            if (state == 'received' and old != 'pending' or state == 'committed' and old not in {'received','committed'}):
                raise MetadataAccessError('operation_conflict')
            db.execute('UPDATE metadata_operations SET state=? WHERE scope=? AND operation=?',(state,capture.scope,capture.operation))

    def forget(self, scope, operation, digest):
        with self.unit(True) as db:
            row = db.execute('SELECT digest,generation FROM metadata_forget_commands WHERE scope=? AND operation=?',(scope,operation)).fetchone()
            if row:
                if row[0] != digest:
                    raise MetadataAccessError('operation_conflict')
                return row[1]
            generation = self._generation(db,scope)+1
            db.execute('INSERT INTO metadata_generations VALUES(?,?) ON CONFLICT(scope) DO UPDATE SET generation=excluded.generation',(scope,generation))
            db.execute("UPDATE metadata_operations SET state='deleted' WHERE scope=? AND generation<?",(scope,generation))
            db.execute('INSERT INTO metadata_forget_commands VALUES(?,?,?,?)',(scope,operation,digest,generation))
            return generation
