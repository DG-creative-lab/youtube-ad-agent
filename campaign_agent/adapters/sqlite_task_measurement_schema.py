"""Dedicated native task tables; existing migrations and JSON histories stay intact."""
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


DDL = (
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
