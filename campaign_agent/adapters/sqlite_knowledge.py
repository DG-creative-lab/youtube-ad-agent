"""Native append-only Knowledge and receipt participant; no policy decisions."""
from contextlib import closing, contextmanager
import json
import sqlite3
from campaign_agent.ports.storage_errors import StorageError
from .sqlite_drafts import SQLiteDraftRepository


DDL = (
    '''CREATE TABLE workspace_knowledge (
        client_id TEXT NOT NULL, brand_id TEXT NOT NULL, workspace_id TEXT NOT NULL, installation_id TEXT NOT NULL,
        id TEXT NOT NULL, version INTEGER NOT NULL CHECK(version>0), snapshot TEXT NOT NULL,
        PRIMARY KEY(client_id,brand_id,workspace_id,installation_id,id,version))''',
    '''CREATE TRIGGER workspace_knowledge_owner BEFORE INSERT ON workspace_knowledge
        WHEN NOT EXISTS(SELECT 1 FROM brand_workspaces WHERE client_id=NEW.client_id AND brand_id=NEW.brand_id
            AND workspace_id=NEW.workspace_id AND installation_id=NEW.installation_id)
        BEGIN SELECT RAISE(ABORT,'Knowledge workspace unavailable'); END''',
    '''CREATE TRIGGER workspace_knowledge_sequence BEFORE INSERT ON workspace_knowledge
        WHEN NEW.version<>COALESCE((SELECT MAX(version) FROM workspace_knowledge WHERE client_id=NEW.client_id
        AND brand_id=NEW.brand_id AND workspace_id=NEW.workspace_id AND installation_id=NEW.installation_id AND id=NEW.id),0)+1
        BEGIN SELECT RAISE(ABORT,'Knowledge version changed'); END''',
    '''CREATE TABLE workspace_knowledge_commands (
        client_id TEXT NOT NULL, brand_id TEXT NOT NULL, workspace_id TEXT NOT NULL, installation_id TEXT NOT NULL,
        actor_id TEXT NOT NULL, operation_id TEXT NOT NULL, input_hash TEXT NOT NULL, result TEXT NOT NULL,
        PRIMARY KEY(client_id,brand_id,workspace_id,installation_id,actor_id,operation_id))''',
    '''CREATE TRIGGER workspace_knowledge_commands_owner BEFORE INSERT ON workspace_knowledge_commands
        WHEN NOT EXISTS(SELECT 1 FROM brand_workspaces WHERE client_id=NEW.client_id AND brand_id=NEW.brand_id
            AND workspace_id=NEW.workspace_id AND installation_id=NEW.installation_id)
        BEGIN SELECT RAISE(ABORT,'Knowledge command workspace unavailable'); END''',
    *(f"CREATE TRIGGER {table}_no_{op.lower()} BEFORE {op} ON {table} BEGIN SELECT RAISE(ABORT,'Knowledge history is immutable'); END"
      for table in ('workspace_knowledge', 'workspace_knowledge_commands') for op in ('UPDATE', 'DELETE')),
    '''CREATE TRIGGER workspace_knowledge_commands_no_replace BEFORE INSERT ON workspace_knowledge_commands
        WHEN EXISTS(SELECT 1 FROM workspace_knowledge_commands WHERE client_id=NEW.client_id AND brand_id=NEW.brand_id
        AND workspace_id=NEW.workspace_id AND installation_id=NEW.installation_id AND actor_id=NEW.actor_id AND operation_id=NEW.operation_id)
        BEGIN SELECT RAISE(ABORT,'Knowledge operation is immutable'); END''',
)

WHERE = 'client_id=? AND brand_id=? AND workspace_id=? AND installation_id=?'


class SQLiteKnowledgeRepository:
    def __init__(self, connection):
        self._db = connection

    def heads(self, scope):
        rows = self._db.execute('SELECT snapshot FROM workspace_knowledge k WHERE '+WHERE+
            ' AND version=(SELECT MAX(version) FROM workspace_knowledge h WHERE h.client_id=k.client_id '
            'AND h.brand_id=k.brand_id AND h.workspace_id=k.workspace_id AND h.installation_id=k.installation_id AND h.id=k.id) ORDER BY id', scope)
        return [json.loads(row[0]) for row in rows]

    def versions(self, scope, record_id):
        return [json.loads(row[0]) for row in self._db.execute(
            'SELECT snapshot FROM workspace_knowledge WHERE '+WHERE+' AND id=? ORDER BY version', (*scope, record_id))]

    def append(self, scope, record):
        self._db.execute('INSERT INTO workspace_knowledge VALUES(?,?,?,?,?,?,?)',
                         (*scope, record['id'], record['version'], json.dumps(record)))

    def receipt(self, scope, actor, operation):
        return self._db.execute('SELECT input_hash,result FROM workspace_knowledge_commands WHERE '+WHERE+
                                ' AND actor_id=? AND operation_id=?', (*scope, actor, operation)).fetchone()

    def append_receipt(self, scope, actor, operation, digest, result):
        self._db.execute('INSERT INTO workspace_knowledge_commands VALUES(?,?,?,?,?,?,?,?)', (*scope, actor, operation, digest, result))


class _Unit:
    def __init__(self, db):
        self.db = db
        self.drafts = SQLiteDraftRepository(db)
        self.knowledge = SQLiteKnowledgeRepository(db)

    def commit(self):
        self.db.commit()


class SQLiteKnowledgeStorage:
    def __init__(self, path):
        self.path = path

    @contextmanager
    def _unit(self, write):
        try:
            with closing(sqlite3.connect(self.path)) as db, db:
                if not write:
                    db.execute('PRAGMA query_only=ON')
                db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
                yield _Unit(db)
        except sqlite3.Error:
            raise StorageError('unavailable', 'Knowledge storage is unavailable. Recover the original request.') from None

    def read(self):
        return self._unit(False)

    def write(self, command=None):
        return self._unit(True)
