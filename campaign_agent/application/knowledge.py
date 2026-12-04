"""Human-reviewed workspace sources and frozen planner context."""
import json
from campaign_agent.domain import knowledge as rules
from campaign_agent.domain.errors import PackageConflict
from campaign_agent.domain.fingerprints import package_fingerprint
from campaign_agent.ports.knowledge import KnowledgeRecords, KnowledgeStorage


class WorkspaceKnowledge:
    def __init__(self, drafts, storage: KnowledgeStorage):
        self.drafts, self.storage = drafts, storage
        context = drafts.context
        self.scope = (drafts.scope.client_id, drafts.scope.brand_id, context.workspace_id, context.installation_id)

    def require(self, unit: KnowledgeRecords, *, write=False):
        c = self.drafts.context
        if self.scope != (self.drafts.scope.client_id, self.drafts.scope.brand_id, c.workspace_id, c.installation_id):
            raise PermissionError('Knowledge belongs to another workspace context.')
        self.drafts.require('youtube:campaign.read')
        if write:
            self.drafts.require('youtube:campaign.draft')
        self.drafts._require_owner(unit.drafts)

    def read(self, record_id=None):
        if record_id is not None:
            rules.identity(record_id)
        with self.storage.read() as unit:
            self.require(unit)
            records = unit.knowledge.heads(self.scope)
            result = {'scope': dict(zip(('client_id', 'brand_id', 'workspace_id', 'installation_id'), self.scope)),
                      'records': records, 'limit': rules.MAX_RECORDS}
            if record_id is not None:
                result['history'] = unit.knowledge.versions(self.scope, record_id)
                if not result['history']:
                    raise LookupError('Knowledge record unavailable in this workspace.')
            try:
                self.require(unit, write=True)
                result['can_edit'] = True
            except PermissionError:
                result['can_edit'] = False
            self.require(unit)
            return result

    def command(self, data):
        with self.storage.write(data) as unit:
            result = self.command_from(unit, data)
            unit.commit()
            return result

    def command_from(self, unit: KnowledgeRecords, data, *, proposed_by_agent=False):
        self.require(unit, write=True)
        common = {'action', 'id', 'expected_version', 'operation_id', 'store_id'}
        if not isinstance(data, dict) or not isinstance(data.get('action'), str):
            raise ValueError('Send an exact Knowledge command.')
        action = data['action']
        required = common | ({'title', 'kind', 'text', 'source_url'} if action == 'save' else set())
        if action not in ('save', 'review', 'retire') or set(data) != required:
            raise ValueError('Send an exact Knowledge command.')
        if proposed_by_agent and action != 'save':
            raise PermissionError('Agent proposals require human review in Knowledge base.')
        record_id, operation = rules.identity(data['id']), rules.identity(data['operation_id'])
        expected = data['expected_version']
        if type(expected) is not int or not 0 <= expected < 2**63-1 or not isinstance(data['store_id'], str):
            raise ValueError('Supply the expected Knowledge version and original store.')
        self.drafts._require_store(unit.drafts, data['store_id'])
        digest = package_fingerprint({'command': data, 'agent': proposed_by_agent})
        actor = self.drafts.operator.id
        prior = unit.knowledge.receipt(self.scope, actor, operation)
        if prior:
            if prior[0] != digest:
                raise PackageConflict('This operation belongs to a different Knowledge command.')
            self.require(unit, write=True)
            return json.loads(prior[1])
        heads = unit.knowledge.heads(self.scope)
        current = next((r for r in heads if r['id'] == record_id), None)
        if expected != (current['version'] if current else 0):
            raise PackageConflict('Knowledge changed. Reload its latest version before continuing.')
        if current and current['status'] == 'retired':
            raise PackageConflict('This Knowledge record is retired. Add a new record to replace it.')
        if action == 'save':
            if current is None and len(heads) >= rules.MAX_RECORDS:
                raise ValueError('This workspace has reached its Knowledge record limit.')
            fields = rules.content(**{k: data[k] for k in ('title', 'kind', 'text', 'source_url')})
            record = {**fields, 'status': 'proposed', 'origin': 'agent' if proposed_by_agent else 'human'}
        else:
            if current is None or action == 'review' and current['status'] != 'proposed':
                raise PackageConflict('Review the exact proposed version before making it effective.')
            record = {k: current[k] for k in ('title', 'kind', 'text', 'source_url', 'origin')}
            record['status'] = 'effective' if action == 'review' else 'retired'
        record.update(id=record_id, version=expected+1, actor_id=actor)
        self.require(unit, write=True)
        unit.knowledge.append(self.scope, record)
        unit.knowledge.append_receipt(self.scope, actor, operation, digest, json.dumps(record))
        self.require(unit, write=True)
        return record

    def pin(self, unit: KnowledgeRecords):
        self.require(unit)
        heads = unit.knowledge.heads(self.scope)
        return {**rules.context(heads), 'scope': dict(zip(
            ('client_id', 'brand_id', 'workspace_id', 'installation_id'), self.scope)),
            'effective_generation': package_fingerprint([(r['id'], r['version']) for r in heads if r['status'] == 'effective'])}

    def validate(self, unit: KnowledgeRecords, pinned):
        current = self.pin(unit)
        if (pinned.get('scope') != current['scope']
                or pinned.get('effective_generation') != current['effective_generation']):
            raise PackageConflict('Reviewed Knowledge changed. Start a new request using its current versions.')
