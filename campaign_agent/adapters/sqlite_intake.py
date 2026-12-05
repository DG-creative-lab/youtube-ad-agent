"""Native campaign-create transaction; reuses immutable ownership and draft records."""
from contextlib import closing, contextmanager
import json
import sqlite3
from campaign_agent.ports.storage_errors import StorageError
from .sqlite_drafts import SQLiteDraftRepository
from .sqlite_workspace_admission import _bind

WHERE = 'client_id=? AND brand_id=? AND workspace_id=? AND installation_id=?'


class IntakeUnit:
    def __init__(self, db):
        self.db, self.drafts = db, SQLiteDraftRepository(db)

    def receipt(self, scope, actor, operation):
        return self.db.execute('SELECT input_hash,result FROM campaign_intake_commands WHERE '+WHERE+
                               ' AND actor_id=? AND operation_id=?', (*scope, actor, operation)).fetchone()

    def append_receipt(self, scope, actor, operation, digest, result):
        self.db.execute('INSERT INTO campaign_intake_commands VALUES(?,?,?,?,?,?,?,?)', (*scope, actor, operation, digest, result))

    def create_campaign(self, context, campaign_id, snapshot):
        if self.db.execute('SELECT 1 FROM campaign_revisions WHERE campaign_id=?', (campaign_id,)).fetchone():
            raise PermissionError('An existing campaign cannot be adopted by intake.')
        _bind(self.db, context, campaign_id)
        self.drafts.append_snapshot(campaign_id, 1, snapshot)

    def find_campaign(self, scope, actor, campaign_id):
        row = self.db.execute("SELECT result FROM campaign_intake_commands WHERE "+WHERE+
            " AND actor_id=? AND json_extract(result,'$.campaign_id')=?", (*scope, actor, campaign_id)).fetchone()
        if row is None or self.drafts.owner_row(campaign_id) != scope:
            return None
        return json.loads(row[0])

    def campaigns(self, scope, actor):
        result = []
        for raw, in self.db.execute('SELECT result FROM campaign_intake_commands WHERE '+WHERE+' AND actor_id=? ORDER BY rowid DESC LIMIT 100', (*scope, actor)):
            value = json.loads(raw)
            if self.drafts.owner_row(value['campaign_id']) == scope:
                snapshot = json.loads(self.drafts.read_snapshot(value['campaign_id']))
                result.append({'campaign_id': value['campaign_id'], 'session_id': value['session_id'],
                               'title': snapshot['brief']['title'], 'revision': snapshot['revision']})
        return result

    def commit(self):
        self.db.commit()


class SQLiteIntakeStorage:
    def __init__(self, path):
        self.path = path

    @contextmanager
    def unit(self, write):
        try:
            with closing(sqlite3.connect(self.path)) as db, db:
                if not write:
                    db.execute('PRAGMA query_only=ON')
                db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
                yield IntakeUnit(db)
        except sqlite3.Error:
            raise StorageError('unavailable', 'Campaign intake storage is unavailable. Recover the original operation.') from None

    def read(self):
        return self.unit(False)

    def write(self):
        return self.unit(True)
