"""Admit distinct working campaigns using current workspace provisioning authority."""
import json
import re
from campaign_agent.access import require_access
from campaign_agent.domain.briefs import request_text, seed
from campaign_agent.domain.fingerprints import package_fingerprint
from campaign_agent.domain.errors import PackageConflict
from campaign_agent.ports.intake import IntakeStorage


class CampaignIntake:
    def __init__(self, drafts, storage: IntakeStorage):
        self.drafts, self.storage = drafts, storage
        c = drafts.context
        self.scope = (c.scope.client_id, c.scope.brand_id, c.workspace_id, c.installation_id)

    def require(self, unit, *, create=False):
        self.drafts.require('youtube:campaign.read')
        self.drafts._require_owner(unit.drafts)
        if create:
            self.drafts.require('youtube:workspace.configure')
            self.drafts.require('youtube:campaign.draft')

    def target_access(self, campaign, *, create=False):
        for capability in (('youtube:workspace.configure', 'youtube:campaign.draft') if create else ('youtube:campaign.read',)):
            require_access(self.drafts.operator, self.drafts.context, self.drafts.access, capability, campaign)

    def create(self, data):
        if not isinstance(data, dict) or set(data) not in (
                {'request', 'operation_id', 'store_id'}, {'request', 'operation_id', 'store_id', 'model'}):
            raise ValueError('Send a brief, original operation and store identity.')
        model = data.get('model', 'simulated')
        if not isinstance(model, str) or not model.strip() or len(model) > 200:
            raise ValueError('Choose a supported brief model.')
        request = request_text(data['request'])
        if not isinstance(data['store_id'], str) or not data['store_id']:
            raise ValueError('Supply the current store identity.')
        operation = data['operation_id']
        if not isinstance(operation, str) or not re.fullmatch('[0-9a-f]{32}', operation):
            raise ValueError('Supply the original campaign operation.')
        with self.storage.write() as unit:
            self.require(unit, create=True)
            self.drafts._require_store(unit.drafts, data['store_id'])
            digest = package_fingerprint(data)
            prior = unit.receipt(self.scope, self.drafts.operator.id, operation)
            if prior:
                if prior[0] != digest:
                    raise PackageConflict('This operation belongs to another brief.')
                self.require(unit, create=True)
                result = json.loads(prior[1])
                self.target_access(result['campaign_id'], create=True)
                return result
            identity = package_fingerprint({'scope': self.scope, 'actor': self.drafts.operator.id, 'operation': operation})[:32]
            campaign = 'campaign-' + identity
            result = {'campaign_id': campaign, 'session_id': identity, 'run_id': package_fingerprint({'campaign': campaign, 'phase': 'initial-brief'})[:32],
                      'request': request, 'model': model}
            self.target_access(campaign, create=True)
            unit.create_campaign(self.drafts.context, campaign, json.dumps(seed(campaign)))
            unit.append_receipt(self.scope, self.drafts.operator.id, operation, digest, json.dumps(result))
            self.require(unit, create=True)
            self.target_access(campaign, create=True)
            unit.commit()
            return result

    def find(self, campaign):
        self.target_access(campaign)
        with self.storage.read() as unit:
            self.require(unit)
            item = unit.find_campaign(self.scope, self.drafts.operator.id, campaign)
            if item is None:
                raise LookupError('Working campaign unavailable in this workspace.')
            return item

    def list(self):
        with self.storage.read() as unit:
            self.require(unit)
            visible = []
            for item in unit.campaigns(self.scope, self.drafts.operator.id):
                try:
                    self.target_access(item['campaign_id'])
                except PermissionError:
                    continue
                visible.append(item)
            return visible
