"""Transactional, append-only migration journal for ownership and private assets.

Domain-specific legacy admission stays with its owning commands. These migrations
never rebuild campaign JSON, infer a customer owner, or rewrite approvals.
"""
from contextlib import closing
import hashlib
import sqlite3


from campaign_agent.domain.errors import SchemaConflict as SchemaConflict


def immutable(table):
    return tuple(f'''CREATE TRIGGER IF NOT EXISTS {table}_no_{operation.lower()}
        BEFORE {operation} ON {table} BEGIN
        SELECT RAISE(ABORT,'Product ownership or asset version is immutable'); END'''
        for operation in ('UPDATE', 'DELETE'))


# Temporary compatibility mirror of adapters/sqlite_task_measurement_schema.py.
# This retained migration entrypoint serves backup/restore during staged native
# adoption. Exact registry parity is tested; do not evolve this copy separately.
SCOPE = ('client_id', 'brand_id', 'workspace_id', 'installation_id', 'campaign_id')
SCOPE_SQL = ', '.join(c + ' TEXT NOT NULL' for c in SCOPE)


def _owner(table):
    return f'''CREATE TRIGGER {table}_owner BEFORE INSERT ON {table}
        WHEN NOT EXISTS(SELECT 1 FROM campaign_owners c JOIN brand_workspaces b
          ON b.client_id=c.client_id AND b.brand_id=c.brand_id
          WHERE c.campaign_id=NEW.campaign_id AND c.client_id=NEW.client_id
          AND c.brand_id=NEW.brand_id AND b.workspace_id=NEW.workspace_id
          AND b.installation_id=NEW.installation_id)
        BEGIN SELECT RAISE(ABORT,'Task measurement owner unavailable'); END'''


def _immutable(table, keys):
    statements = [f'''CREATE TRIGGER {table}_no_{op.lower()} BEFORE {op} ON {table}
        BEGIN SELECT RAISE(ABORT,'Task measurement history is immutable'); END'''
        for op in ('UPDATE', 'DELETE')]
    conflict = ' OR '.join('(' + ' AND '.join(f'{c}=NEW.{c}' for c in key) + ')' for key in keys)
    statements.append(f'''CREATE TRIGGER {table}_no_replace BEFORE INSERT ON {table}
        WHEN EXISTS(SELECT 1 FROM {table} WHERE {conflict})
        BEGIN SELECT RAISE(ABORT,'Task measurement identity is immutable'); END''')
    return statements


def _table(name, extra='', keys=(('id',),), relation=None):
    table = 'task_measurement_' + name
    columns = f'id TEXT NOT NULL PRIMARY KEY, {SCOPE_SQL}, '
    constraints = ''.join(', UNIQUE(' + ','.join(k) + ')' for k in keys if k != ('id',))
    statements = [f'''CREATE TABLE {table} ({columns}{extra}
        payload TEXT NOT NULL, fingerprint TEXT NOT NULL {constraints},
        FOREIGN KEY(campaign_id) REFERENCES campaign_owners(campaign_id))''',
        _owner(table), *_immutable(table, keys)]
    if relation:
        column, target = relation
        statements.append(f'''CREATE TRIGGER {table}_relation BEFORE INSERT ON {table}
            WHEN NOT EXISTS(SELECT 1 FROM task_measurement_{target} p WHERE p.id=NEW.{column}
              AND ''' + ' AND '.join(f'p.{c}=NEW.{c}' for c in SCOPE) + ''')
            BEGIN SELECT RAISE(ABORT,'Task measurement relation unavailable'); END''')
    return statements


TASK_MEASUREMENT_DDL = (
    *_table('links', 'partition_key TEXT NOT NULL, '),
    *_table('revocations', 'link_id TEXT NOT NULL, ', (('id',), ('link_id',)), ('link_id', 'links')),
    *_table('assignments', 'link_id TEXT NOT NULL, arrival_hash TEXT NOT NULL, cohort_id TEXT NOT NULL, '
            'assigned_at_ms INTEGER NOT NULL CHECK(assigned_at_ms>=0), ',
            (('id',), ('link_id', 'arrival_hash')), ('link_id', 'links')),
    'CREATE INDEX task_assignments_cohort ON task_measurement_assignments('
        + ','.join((*SCOPE, 'cohort_id')) + ')',
    *_table('jobs', 'assignment_id TEXT NOT NULL, ', (('id',), ('assignment_id',)), ('assignment_id', 'assignments')),
    *_table('dispatches', 'job_id TEXT NOT NULL, ', (('id',), ('job_id',)), ('job_id', 'jobs')),
    *_table('observations', 'job_id TEXT NOT NULL, ', relation=('job_id', 'jobs')),
    'CREATE INDEX task_observations_job ON task_measurement_observations(job_id)',
    *_table('snapshots', 'cohort_id TEXT NOT NULL, previous_key TEXT NOT NULL, '
            'cutoff_ms INTEGER NOT NULL CHECK(cutoff_ms>=0), ',
            (('id',), (*SCOPE, 'cohort_id', 'previous_key'))),
    f'''CREATE TABLE task_measurement_commands ({SCOPE_SQL}, actor_id TEXT NOT NULL,
        operation TEXT NOT NULL, request_id TEXT NOT NULL, input_hash TEXT NOT NULL,
        payload TEXT NOT NULL, fingerprint TEXT NOT NULL,
        PRIMARY KEY({','.join((*SCOPE, 'actor_id', 'operation', 'request_id'))}),
        FOREIGN KEY(campaign_id) REFERENCES campaign_owners(campaign_id))''',
    _owner('task_measurement_commands'),
    *_immutable('task_measurement_commands', ((*SCOPE, 'actor_id', 'operation', 'request_id'),)),
    '''CREATE TABLE task_measurement_provider_receipts (
        receipt_key TEXT NOT NULL PRIMARY KEY, job_id TEXT NOT NULL,
        FOREIGN KEY(job_id) REFERENCES task_measurement_jobs(id))''',
    *_immutable('task_measurement_provider_receipts', (('receipt_key',),)),
    f'''CREATE TABLE task_measurement_clocks ({SCOPE_SQL}, at_ms INTEGER NOT NULL CHECK(at_ms>=0),
        PRIMARY KEY({','.join(SCOPE)}), FOREIGN KEY(campaign_id) REFERENCES campaign_owners(campaign_id))''',
    _owner('task_measurement_clocks'),
    '''CREATE TRIGGER task_clock_no_delete BEFORE DELETE ON task_measurement_clocks
        BEGIN SELECT RAISE(ABORT,'Task clock cannot be deleted'); END''',
    *_immutable('task_measurement_clocks', (SCOPE,))[2:],
    '''CREATE TRIGGER task_clock_monotonic BEFORE UPDATE ON task_measurement_clocks
        WHEN NEW.at_ms<OLD.at_ms OR ''' + ' OR '.join(f'NEW.{c}<>OLD.{c}' for c in SCOPE) + '''
        BEGIN SELECT RAISE(ABORT,'Task clock cannot regress or change owner'); END''',
)


# Compatibility mirror for the retained backup/recovery registry. Exact parity
# with adapters/sqlite_approval_schema.py is verified; existing versions stay fixed.
APPROVAL_LIFECYCLE_DDL = (
    "CREATE TABLE package_approval_grants (client_id TEXT NOT NULL, brand_id TEXT NOT NULL, campaign_id TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision>0), fingerprint TEXT NOT NULL, id TEXT NOT NULL PRIMARY KEY, previous_id TEXT NOT NULL, policy TEXT NOT NULL, actor_id TEXT NOT NULL, approved_at REAL NOT NULL, expires_at REAL NOT NULL CHECK(expires_at>approved_at), authority TEXT NOT NULL, snapshot TEXT NOT NULL, UNIQUE(client_id,brand_id,campaign_id,revision,fingerprint,previous_id))",
    "CREATE TABLE package_approval_revocations (client_id TEXT NOT NULL, brand_id TEXT NOT NULL, campaign_id TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision>0), fingerprint TEXT NOT NULL, approval_id TEXT NOT NULL PRIMARY KEY, actor_id TEXT NOT NULL, revoked_at REAL NOT NULL, reason TEXT NOT NULL)",
    "CREATE TABLE package_approval_commands (client_id TEXT NOT NULL, brand_id TEXT NOT NULL, campaign_id TEXT NOT NULL, actor_id TEXT NOT NULL, operation TEXT NOT NULL CHECK(operation IN ('approve','revoke','export')), request_id TEXT NOT NULL, input_hash TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY(client_id,brand_id,campaign_id,actor_id,operation,request_id))",
    "CREATE TRIGGER package_approval_grants_no_update BEFORE UPDATE ON package_approval_grants BEGIN SELECT RAISE(ABORT,'Approval history is immutable'); END",
    "CREATE TRIGGER package_approval_grants_no_delete BEFORE DELETE ON package_approval_grants BEGIN SELECT RAISE(ABORT,'Approval history is immutable'); END",
    "CREATE TRIGGER package_approval_grants_no_replace BEFORE INSERT ON package_approval_grants WHEN EXISTS(SELECT 1 FROM package_approval_grants WHERE id=NEW.id OR (client_id=NEW.client_id AND brand_id=NEW.brand_id AND campaign_id=NEW.campaign_id AND revision=NEW.revision AND fingerprint=NEW.fingerprint AND previous_id=NEW.previous_id)) BEGIN SELECT RAISE(ABORT,'Approval identity is immutable'); END",
    "CREATE TRIGGER package_approval_grants_owner BEFORE INSERT ON package_approval_grants WHEN NOT EXISTS(SELECT 1 FROM campaign_owners WHERE campaign_id=NEW.campaign_id AND client_id=NEW.client_id AND brand_id=NEW.brand_id) BEGIN SELECT RAISE(ABORT,'Approval owner unavailable'); END",
    "CREATE TRIGGER package_approval_revocations_no_update BEFORE UPDATE ON package_approval_revocations BEGIN SELECT RAISE(ABORT,'Approval history is immutable'); END",
    "CREATE TRIGGER package_approval_revocations_no_delete BEFORE DELETE ON package_approval_revocations BEGIN SELECT RAISE(ABORT,'Approval history is immutable'); END",
    "CREATE TRIGGER package_approval_revocations_no_replace BEFORE INSERT ON package_approval_revocations WHEN EXISTS(SELECT 1 FROM package_approval_revocations WHERE approval_id=NEW.approval_id) BEGIN SELECT RAISE(ABORT,'Approval identity is immutable'); END",
    "CREATE TRIGGER package_approval_revocations_owner BEFORE INSERT ON package_approval_revocations WHEN NOT EXISTS(SELECT 1 FROM campaign_owners WHERE campaign_id=NEW.campaign_id AND client_id=NEW.client_id AND brand_id=NEW.brand_id) BEGIN SELECT RAISE(ABORT,'Approval owner unavailable'); END",
    "CREATE TRIGGER package_approval_commands_no_update BEFORE UPDATE ON package_approval_commands BEGIN SELECT RAISE(ABORT,'Approval history is immutable'); END",
    "CREATE TRIGGER package_approval_commands_no_delete BEFORE DELETE ON package_approval_commands BEGIN SELECT RAISE(ABORT,'Approval history is immutable'); END",
    "CREATE TRIGGER package_approval_commands_no_replace BEFORE INSERT ON package_approval_commands WHEN EXISTS(SELECT 1 FROM package_approval_commands WHERE client_id=NEW.client_id AND brand_id=NEW.brand_id AND campaign_id=NEW.campaign_id AND actor_id=NEW.actor_id AND operation=NEW.operation AND request_id=NEW.request_id) BEGIN SELECT RAISE(ABORT,'Approval identity is immutable'); END",
    "CREATE TRIGGER package_approval_commands_owner BEFORE INSERT ON package_approval_commands WHEN NOT EXISTS(SELECT 1 FROM campaign_owners WHERE campaign_id=NEW.campaign_id AND client_id=NEW.client_id AND brand_id=NEW.brand_id) BEGIN SELECT RAISE(ABORT,'Approval owner unavailable'); END",
    "CREATE TRIGGER package_approval_revocations_subject BEFORE INSERT ON package_approval_revocations WHEN NOT EXISTS(SELECT 1 FROM package_approval_grants WHERE id=NEW.approval_id AND client_id=NEW.client_id AND brand_id=NEW.brand_id AND campaign_id=NEW.campaign_id AND revision=NEW.revision AND fingerprint=NEW.fingerprint) BEGIN SELECT RAISE(ABORT,'Approval subject unavailable'); END",
    "CREATE TRIGGER package_approval_grants_previous BEFORE INSERT ON package_approval_grants WHEN NEW.previous_id<>'' AND NOT EXISTS(SELECT 1 FROM package_approval_grants WHERE id=NEW.previous_id AND client_id=NEW.client_id AND brand_id=NEW.brand_id AND campaign_id=NEW.campaign_id AND revision=NEW.revision AND fingerprint=NEW.fingerprint) BEGIN SELECT RAISE(ABORT,'Approval predecessor unavailable'); END",
)


REVIEW_COMMAND_DDL = (
    "CREATE TABLE command_store_identity (singleton INTEGER PRIMARY KEY CHECK(singleton=1), token TEXT NOT NULL)",
    "INSERT INTO command_store_identity VALUES(1,lower(hex(randomblob(16))))",
    "CREATE TABLE campaign_edit_commands (client_id TEXT NOT NULL, brand_id TEXT NOT NULL, campaign_id TEXT NOT NULL, actor_id TEXT NOT NULL, operation_id TEXT NOT NULL, input_hash TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY(client_id,brand_id,campaign_id,actor_id,operation_id))",
    "CREATE TRIGGER campaign_edit_commands_no_update BEFORE UPDATE ON campaign_edit_commands BEGIN SELECT RAISE(ABORT,'Command receipts are immutable'); END",
    "CREATE TRIGGER campaign_edit_commands_no_delete BEFORE DELETE ON campaign_edit_commands BEGIN SELECT RAISE(ABORT,'Command receipts are immutable'); END",
    "CREATE TRIGGER campaign_edit_commands_no_replace BEFORE INSERT ON campaign_edit_commands WHEN EXISTS(SELECT 1 FROM campaign_edit_commands WHERE client_id=NEW.client_id AND brand_id=NEW.brand_id AND campaign_id=NEW.campaign_id AND actor_id=NEW.actor_id AND operation_id=NEW.operation_id) BEGIN SELECT RAISE(ABORT,'Command identity is immutable'); END",
    "CREATE TRIGGER campaign_edit_commands_owner BEFORE INSERT ON campaign_edit_commands WHEN NOT EXISTS(SELECT 1 FROM campaign_owners WHERE campaign_id=NEW.campaign_id AND client_id=NEW.client_id AND brand_id=NEW.brand_id) BEGIN SELECT RAISE(ABORT,'Command owner unavailable'); END",
)

KNOWLEDGE_DDL = (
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

LEARNING_DDL = (
    '''CREATE TABLE campaign_learning_decisions (
        client_id TEXT NOT NULL, brand_id TEXT NOT NULL, campaign_id TEXT NOT NULL,
        actor_id TEXT NOT NULL, operation_id TEXT NOT NULL, finding_id TEXT NOT NULL,
        id TEXT NOT NULL UNIQUE, input_hash TEXT NOT NULL, decision TEXT NOT NULL, result TEXT NOT NULL,
        PRIMARY KEY(client_id,brand_id,campaign_id,actor_id,operation_id))''',
    '''CREATE INDEX campaign_learning_finding ON campaign_learning_decisions(client_id,brand_id,campaign_id,finding_id)''',
    '''CREATE TRIGGER campaign_learning_owner BEFORE INSERT ON campaign_learning_decisions
        WHEN NOT EXISTS(SELECT 1 FROM campaign_owners WHERE campaign_id=NEW.campaign_id
            AND client_id=NEW.client_id AND brand_id=NEW.brand_id)
        BEGIN SELECT RAISE(ABORT,'Learning campaign owner unavailable'); END''',
    *(f"CREATE TRIGGER campaign_learning_no_{op.lower()} BEFORE {op} ON campaign_learning_decisions BEGIN SELECT RAISE(ABORT,'Learning decisions are immutable'); END" for op in ('UPDATE','DELETE')),
    '''CREATE TRIGGER campaign_learning_no_replace BEFORE INSERT ON campaign_learning_decisions
        WHEN EXISTS(SELECT 1 FROM campaign_learning_decisions WHERE id=NEW.id OR (client_id=NEW.client_id AND brand_id=NEW.brand_id
            AND campaign_id=NEW.campaign_id AND actor_id=NEW.actor_id AND operation_id=NEW.operation_id))
        BEGIN SELECT RAISE(ABORT,'Learning operation is immutable'); END''',
)

INTAKE_DDL = (
    '''CREATE TABLE campaign_intake_commands (
       client_id TEXT NOT NULL, brand_id TEXT NOT NULL, workspace_id TEXT NOT NULL, installation_id TEXT NOT NULL,
       actor_id TEXT NOT NULL, operation_id TEXT NOT NULL, input_hash TEXT NOT NULL, result TEXT NOT NULL,
       PRIMARY KEY(client_id,brand_id,workspace_id,installation_id,actor_id,operation_id))''',
    '''CREATE TRIGGER campaign_intake_owner BEFORE INSERT ON campaign_intake_commands
       WHEN NOT EXISTS(SELECT 1 FROM brand_workspaces WHERE client_id=NEW.client_id AND brand_id=NEW.brand_id
       AND workspace_id=NEW.workspace_id AND installation_id=NEW.installation_id)
       BEGIN SELECT RAISE(ABORT,'Intake workspace unavailable'); END''',
    *(f"CREATE TRIGGER campaign_intake_no_{op.lower()} BEFORE {op} ON campaign_intake_commands BEGIN SELECT RAISE(ABORT,'Intake history is immutable'); END" for op in ('UPDATE', 'DELETE')),
    '''CREATE TRIGGER campaign_intake_no_replace BEFORE INSERT ON campaign_intake_commands
       WHEN EXISTS(SELECT 1 FROM campaign_intake_commands WHERE client_id=NEW.client_id AND brand_id=NEW.brand_id
       AND workspace_id=NEW.workspace_id AND installation_id=NEW.installation_id AND actor_id=NEW.actor_id AND operation_id=NEW.operation_id)
       BEGIN SELECT RAISE(ABORT,'Intake operation is immutable'); END''',
)

MIGRATIONS = (
    ('product-ownership', (
        '''CREATE TABLE IF NOT EXISTS brand_workspaces (
            client_id TEXT NOT NULL, brand_id TEXT NOT NULL, workspace_id TEXT NOT NULL UNIQUE,
            installation_id TEXT NOT NULL, PRIMARY KEY(client_id,brand_id))''',
        '''CREATE TABLE IF NOT EXISTS campaign_owners (
            campaign_id TEXT PRIMARY KEY, client_id TEXT NOT NULL, brand_id TEXT NOT NULL)''',
        *immutable('brand_workspaces'), *immutable('campaign_owners'),
    )),
    ('private-asset-versions', (
        '''CREATE TABLE asset_blobs (
            client_id TEXT NOT NULL, brand_id TEXT NOT NULL, digest TEXT NOT NULL,
            size INTEGER NOT NULL CHECK(size>=0), PRIMARY KEY(client_id,brand_id,digest),
            FOREIGN KEY(client_id,brand_id) REFERENCES brand_workspaces(client_id,brand_id))''',
        '''CREATE TABLE asset_catalogs (
            client_id TEXT NOT NULL, brand_id TEXT NOT NULL, id TEXT NOT NULL,
            snapshot TEXT NOT NULL, PRIMARY KEY(client_id,brand_id,id),
            FOREIGN KEY(client_id,brand_id) REFERENCES brand_workspaces(client_id,brand_id))''',
        *immutable('asset_blobs'), *immutable('asset_catalogs'),
        *(f'''CREATE TRIGGER {table}_owner BEFORE INSERT ON {table}
            WHEN NOT EXISTS(SELECT 1 FROM brand_workspaces
                            WHERE client_id=NEW.client_id AND brand_id=NEW.brand_id)
            BEGIN SELECT RAISE(ABORT,'Asset owner must be provisioned'); END'''
          for table in ('asset_blobs', 'asset_catalogs')),
    )),
    ('foreground-provider-metadata', (
        '''CREATE TABLE provider_connections (
            id TEXT PRIMARY KEY, actor_id TEXT NOT NULL, session_digest TEXT NOT NULL,
            client_id TEXT NOT NULL, brand_id TEXT NOT NULL, workspace_id TEXT NOT NULL, installation_id TEXT NOT NULL,
            campaign_id TEXT NOT NULL, tab_id TEXT NOT NULL, operation_id TEXT NOT NULL,
            salt TEXT NOT NULL, key_verifier TEXT NOT NULL, created_at REAL NOT NULL, expires_at REAL NOT NULL,
            revoked_at REAL, UNIQUE(session_digest,operation_id))''',
        '''CREATE TABLE provider_selections (
            id TEXT PRIMARY KEY, connection_id TEXT NOT NULL, operation_id TEXT NOT NULL,
            request_hash TEXT NOT NULL, snapshot TEXT NOT NULL, created_at REAL NOT NULL,
            UNIQUE(connection_id,operation_id), FOREIGN KEY(connection_id) REFERENCES provider_connections(id))''',
        '''CREATE TABLE provider_connection_operations (
            session_digest TEXT NOT NULL, operation_id TEXT NOT NULL, connection_id TEXT NOT NULL,
            request_hash TEXT NOT NULL, PRIMARY KEY(session_digest,operation_id),
            FOREIGN KEY(connection_id) REFERENCES provider_connections(id))''',
        *immutable('provider_connection_operations'),
        *immutable('provider_selections'),
    )),

    ('foreground-inference-ledger', (
        """CREATE TABLE inference_ledger (
            run_id TEXT NOT NULL, position INTEGER NOT NULL,
            actor_id TEXT NOT NULL, client_id TEXT NOT NULL, brand_id TEXT NOT NULL,
            workspace_id TEXT NOT NULL, installation_id TEXT NOT NULL, campaign_id TEXT NOT NULL,
            connection_id TEXT NOT NULL, selection_id TEXT NOT NULL,
            settings_hash TEXT NOT NULL, request_hash TEXT NOT NULL,
            reserved_nanos INTEGER NOT NULL CHECK(reserved_nanos>=0), actual_nanos TEXT,
            actual_cost TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL, utc_day TEXT NOT NULL,
            state TEXT NOT NULL, in_flight INTEGER NOT NULL, generation_id TEXT, receipt TEXT,
            anomaly INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(run_id,position))""",
        'CREATE INDEX inference_actor ON inference_ledger(installation_id,actor_id,created_at)',
        'CREATE INDEX inference_tenant ON inference_ledger(installation_id,client_id,utc_day)',
        'CREATE INDEX inference_run ON inference_ledger(installation_id,run_id)',
        'CREATE INDEX inference_actor_day ON inference_ledger(installation_id,actor_id,utc_day)',
        "CREATE INDEX inference_unresolved_actor ON inference_ledger(installation_id,actor_id,utc_day) WHERE actual_nanos IS NULL AND state!='released_unsent'",
        "CREATE INDEX inference_unresolved_tenant ON inference_ledger(installation_id,client_id,utc_day) WHERE actual_nanos IS NULL AND state!='released_unsent'",
        'CREATE INDEX inference_inflight ON inference_ledger(installation_id,actor_id,client_id) WHERE in_flight=1',
        'CREATE INDEX inference_anomaly ON inference_ledger(installation_id,actor_id,client_id) WHERE anomaly=1',
    )),
    ('trusted-task-measurement', TASK_MEASUREMENT_DDL),
    ('package-approval-lifecycle', APPROVAL_LIFECYCLE_DDL),
    ('review-command-recovery', REVIEW_COMMAND_DDL),
    ('workspace-knowledge', KNOWLEDGE_DDL),
    ('campaign-learning-decisions', LEARNING_DDL),
    ('campaign-intake', INTAKE_DDL),

)


def _checksum(statements):
    return hashlib.sha256('\n'.join(statements).encode()).hexdigest()


def versions(db):
    exists = db.execute("SELECT 1 FROM sqlite_master WHERE name='product_schema_migrations' AND type='table'").fetchone()
    rows = db.execute('SELECT version,name,checksum FROM product_schema_migrations ORDER BY version').fetchall() if exists else []
    for expected, (version, name, checksum) in enumerate(rows, 1):
        if (version != expected or version > len(MIGRATIONS)
                or (name, checksum) != (MIGRATIONS[version-1][0], _checksum(MIGRATIONS[version-1][1]))):
            raise SchemaConflict('Unknown, incomplete or changed storage migration history. Use the matching application release.')
    if rows:
        _check_ownership_schema(db, allow_missing=False)
    return len(rows)


def _check_ownership_schema(db, *, allow_missing):
    expected = {
        'brand_workspaces': (('client_id', 'brand_id', 'workspace_id', 'installation_id'),
                             ('client_id', 'brand_id'), {'client_id', 'brand_id', 'workspace_id', 'installation_id'}),
        # Preserve the original SQLite TEXT PRIMARY KEY declaration for campaign_id;
        # it reports notnull=0. Native provisioning rejects null IDs, and admission
        # below also refuses any existing null identity instead of inventing an owner.
        'campaign_owners': (('campaign_id', 'client_id', 'brand_id'), ('campaign_id',), {'client_id', 'brand_id'}),
    }
    for table, (columns, primary_key, required_nonnull) in expected.items():
        existing = db.execute(f'PRAGMA table_info({table})').fetchall()
        if not existing and allow_missing:
            continue
        actual_pk = tuple(row[1] for row in sorted(existing, key=lambda row: row[5]) if row[5])
        nonnull = {row[1] for row in existing if row[3]}
        unique_keys = set()
        for name, unique, partial in db.execute('SELECT name,"unique",partial FROM pragma_index_list(?)', (table,)):
            if unique and not partial:
                # Partial/expression/composite alternatives cannot substitute for
                # a full key. Bind legacy index names as data, not SQL identifiers.
                key = db.execute('SELECT name,coll FROM pragma_index_xinfo(?) WHERE key=1 ORDER BY seqno', (name,)).fetchall()
                if all(column is not None and collation == 'BINARY' for column, collation in key):
                    unique_keys.add(tuple(column for column, _ in key))
        required_unique = {primary_key} | ({('workspace_id',)} if table == 'brand_workspaces' else set())
        if (tuple(row[1] for row in existing) != columns or actual_pk != primary_key
                or any(row[2].upper() != 'TEXT' for row in existing)
                or not required_nonnull <= nonnull or not required_unique <= unique_keys):
            raise SchemaConflict('Ownership schema keys, uniqueness or nullability need explicit reconciliation before migration.')
        if db.execute(f'SELECT 1 FROM {table} WHERE ' + ' OR '.join(f'{column} IS NULL' for column in columns)).fetchone():
            raise SchemaConflict('Ownership has null identities; migration cannot infer their owner.')
    owners = db.execute("SELECT 1 FROM sqlite_master WHERE name='campaign_owners' AND type='table'").fetchone()
    brands = db.execute("SELECT 1 FROM sqlite_master WHERE name='brand_workspaces' AND type='table'").fetchone()
    if owners and db.execute('SELECT 1 FROM campaign_owners LIMIT 1').fetchone():
        if not brands or db.execute('''SELECT 1 FROM campaign_owners c WHERE NOT EXISTS (
            SELECT 1 FROM brand_workspaces b WHERE b.client_id=c.client_id AND b.brand_id=c.brand_id)''').fetchone():
            raise SchemaConflict('Legacy ownership has unbound brands; migration cannot infer their owner.')


def migrate(db, *, target=None):
    """Caller holds BEGIN IMMEDIATE; DDL and journal entries commit together."""
    if not db.in_transaction:
        raise ValueError('Migrations require an explicit write transaction.')
    current = versions(db)
    target = len(MIGRATIONS) if target is None else target
    if type(target) is not int or not current <= target <= len(MIGRATIONS):
        raise SchemaConflict('Only supported forward migrations are allowed; restore a backup for rollback.')
    if current == 0:
        _check_ownership_schema(db, allow_missing=True)
    db.execute('''CREATE TABLE IF NOT EXISTS product_schema_migrations (
        version INTEGER PRIMARY KEY, name TEXT NOT NULL, checksum TEXT NOT NULL,
        applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
    for index in range(current, target):
        name, statements = MIGRATIONS[index]
        for sql in statements:
            db.execute(sql)
        db.execute('INSERT INTO product_schema_migrations(version,name,checksum) VALUES(?,?,?)',
                   (index+1, name, _checksum(statements)))
    return target


def migrate_path(path, *, target=None):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        return migrate(db, target=target)
