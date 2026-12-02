"""Native measurement transactions and immutable records; no application policy."""
from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3

from campaign_agent.domain.fingerprints import package_fingerprint as digest
from campaign_agent.domain.task_measurement import MeasurementScope
from campaign_agent.ports.storage_errors import StorageError, StorageClosed
from .sqlite_access import campaign_owner_row
from .sqlite_schema import versions, MIGRATIONS

WHERE = ' AND '.join(c + '=?' for c in ('client_id','brand_id','workspace_id','installation_id','campaign_id'))
COLUMNS = 'client_id,brand_id,workspace_id,installation_id,campaign_id'
TABLES = {'link':'links', 'assignment':'assignments', 'job':'jobs', 'result':'observations',
          'snapshot':'snapshots', 'command':'commands'}


class _Records:
    def __init__(self, unit):
        self.unit = unit

    def _db(self, write=False):
        if not self.unit.active:
            raise StorageClosed()
        if write and not self.unit.writable:
            raise StorageError('read_only', 'Task measurement store is read-only.')
        return self.unit.db

    def _decode(self, row):
        if row is None:
            return None
        value = json.loads(row[0])
        if digest(value) != row[1]:
            raise StorageError('corrupt', 'Task measurement record changed.')
        return value

    def _get(self, table, where, params):
        return self._decode(self._db().execute(
            f'SELECT payload,fingerprint FROM task_measurement_{table} WHERE {WHERE} AND {where}',
            (*self.unit.scope.key, *params)).fetchone())

    def _rows(self, table, where='', params=()):
        rows = self._db().execute(f'SELECT payload,fingerprint FROM task_measurement_{table} '
            f'WHERE {WHERE}' + (f' AND {where}' if where else '') + ' ORDER BY rowid LIMIT 10001',
            (*self.unit.scope.key, *params)).fetchall()
        if len(rows) > 10000:
            raise StorageError('capacity', 'Task measurement scan exceeds its supported bound.')
        return [self._decode(r) for r in rows]

    def _append(self, table, value, extra=None):
        extra = extra or {}
        names = ['id', *COLUMNS.split(','), *extra, 'payload', 'fingerprint']
        values = [value['id'], *self.unit.scope.key, *extra.values(),
                  json.dumps(value, sort_keys=True), digest(value)]
        self._db(True).execute(f'INSERT INTO task_measurement_{table}({",".join(names)}) '
                              f'VALUES({",".join("?" for _ in names)})', values)

    def link(self, object_id): return self._get('links','id=?',(object_id,))
    def append_link(self, value): self._append('links',value,{'partition_key':digest(value['binding'])})
    def revoked(self, link_id): return self._get('revocations','link_id=?',(link_id,)) is not None
    def revocation(self, link_id): return self._get('revocations','link_id=?',(link_id,))
    def append_revocation(self, value): self._append('revocations',value,{'link_id':value['link_id']})
    def assignment(self, object_id): return self._get('assignments','id=?',(object_id,))
    def arrival(self, link_id, arrival_hash): return self._get('assignments','link_id=? AND arrival_hash=?',(link_id,arrival_hash))
    def append_assignment(self, value, arrival_hash):
        self._append('assignments',value,{'link_id':value['link_id'],'arrival_hash':arrival_hash,
                     'cohort_id':value['cohort_id'],'assigned_at_ms':value['assigned_at_ms']})
    def assignments(self, cohort): return self._rows('assignments','cohort_id=?',(cohort,))
    def job(self, object_id): return self._get('jobs','id=?',(object_id,))
    def assignment_job(self, assignment_id): return self._get('jobs','assignment_id=?',(assignment_id,))
    def jobs(self): return self._rows('jobs')
    def append_job(self, value): self._append('jobs',value,{'assignment_id':value['assignment_id']})
    def dispatch(self, job_id): return self._get('dispatches','job_id=?',(job_id,))
    def append_dispatch(self, value): self._append('dispatches',value,{'job_id':value['job_id']})
    def observations(self, job_id=None):
        return self._rows('observations', 'job_id=?' if job_id else '', (job_id,) if job_id else ())
    def append_observation(self, value): self._append('observations',value,{'job_id':value['job_id']})
    def receipt_owner(self, key):
        row=self._db().execute('SELECT job_id FROM task_measurement_provider_receipts WHERE receipt_key=?',(key,)).fetchone()
        return row[0] if row else None
    def claim_receipt(self, key, job_id):
        if self.job(job_id) is None: raise PermissionError('Task job unavailable in this scope.')
        self._db(True).execute('INSERT INTO task_measurement_provider_receipts VALUES(?,?)',(key,job_id))
    def snapshot(self, object_id): return self._get('snapshots','id=?',(object_id,))
    def snapshot_head(self, cohort):
        return self._decode(self._db().execute(f'SELECT payload,fingerprint FROM task_measurement_snapshots '
            f'WHERE {WHERE} AND cohort_id=? ORDER BY rowid DESC LIMIT 1',(*self.unit.scope.key,cohort)).fetchone())
    def append_snapshot(self, value):
        self._append('snapshots',value,{'cohort_id':value['cohort_id'], 'previous_key':value['supersedes'] or '',
                                      'cutoff_ms':value['cutoff_ms']})
    def command(self, actor, operation, request_id):
        row=self._db().execute(f'SELECT input_hash,payload,fingerprint FROM task_measurement_commands '
            f'WHERE {WHERE} AND actor_id=? AND operation=? AND request_id=?',
            (*self.unit.scope.key,actor,operation,request_id)).fetchone()
        return (row[0],self._decode(row[1:])) if row else None
    def append_command(self, actor, operation, request_id, fingerprint, value):
        self._db(True).execute('INSERT INTO task_measurement_commands VALUES(?,?,?,?,?,?,?,?,?,?,?)',
            (*self.unit.scope.key,actor,operation,request_id,fingerprint,json.dumps(value,sort_keys=True),digest(value)))
    def counts(self):
        return {kind:self._db().execute(f'SELECT COUNT(*) FROM task_measurement_{table} WHERE {WHERE}',
                self.unit.scope.key).fetchone()[0] for kind,table in TABLES.items()}
    def clock_floor(self):
        row=self._db().execute(f'SELECT at_ms FROM task_measurement_clocks WHERE {WHERE}',self.unit.scope.key).fetchone()
        cutoff=self._db().execute(f'SELECT MAX(cutoff_ms) FROM task_measurement_snapshots WHERE {WHERE}',self.unit.scope.key).fetchone()[0]
        return max(row[0] if row else 0,cutoff or 0)
    def advance_clock(self, now):
        db=self._db(True)
        if db.execute(f'SELECT 1 FROM task_measurement_clocks WHERE {WHERE}',self.unit.scope.key).fetchone():
            db.execute(f'UPDATE task_measurement_clocks SET at_ms=? WHERE {WHERE}',(now,*self.unit.scope.key))
        else: db.execute('INSERT INTO task_measurement_clocks VALUES(?,?,?,?,?,?)',(*self.unit.scope.key,now))


class _Unit:
    def __init__(self, db, scope, writable):
        self.db,self.scope,self.writable,self.active=db,scope,writable,True
        self.records=_Records(self)
    def commit(self):
        self.records._db(True).commit()
        self.active=False


class SQLiteTaskMeasurementStorage:
    def __init__(self, path, scope: MeasurementScope, *, read_only=False):
        self.path,self.scope,self.read_only=Path(path),scope,read_only

    @contextmanager
    def _unit(self, writable):
        if writable and self.read_only:
            raise StorageError('read_only','Task measurement store is read-only.')
        try:
            with closing(sqlite3.connect(self.path.resolve().as_uri()+'?mode='+('rw' if writable else 'ro'),
                                         uri=True,timeout=5)) as db:
                db.execute('PRAGMA foreign_keys=ON')
                db.execute('PRAGMA recursive_triggers=ON')
                db.execute('BEGIN IMMEDIATE' if writable else 'BEGIN')
                if versions(db)!=len(MIGRATIONS): raise StorageError('schema','Task measurement migration unavailable.')
                if campaign_owner_row(db,self.scope.campaign_id)!=self.scope.key[:4]:
                    raise PermissionError('Task measurement campaign unavailable in this workspace.')
                unit=_Unit(db,self.scope,writable)
                try: yield unit
                finally:
                    unit.active=False
                    db.rollback()
        except sqlite3.Error:
            raise StorageError('measurement','Task measurement storage is unavailable.') from None

    @contextmanager
    def read(self):
        with self._unit(False) as unit: yield unit.records
    def write(self): return self._unit(True)
