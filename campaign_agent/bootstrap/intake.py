"""Explicit local-only assembly for conversational working briefs."""
import re
from campaign_agent.application.intake import CampaignIntake
from campaign_agent.adapters.local_access import LocalDemoAccess
from campaign_agent.adapters.sqlite_intake import SQLiteIntakeStorage
from campaign_agent.bootstrap.runtime import create_runtime, DEMO_MEDIA_DIR
from campaign_agent.domain.access_binding import LOCAL_CONTEXT, LOCAL_OPERATOR
from campaign_agent.domain.briefs import request_text
from campaign_agent.domain.knowledge import context as knowledge_context
from campaign_agent.domain.errors import PackageConflict


class LocalCampaignIntake:
    def __init__(self, runtime, *, simulator=None):
        if (runtime.operator != LOCAL_OPERATOR or runtime.drafts.context != LOCAL_CONTEXT or runtime.foreground is not None
                or not isinstance(runtime.drafts.access, LocalDemoAccess)):
            raise PermissionError('Working-brief creation is available only in the explicit local workspace.')
        self.source, self.simulator = runtime, simulator
        self.commands = CampaignIntake(runtime.drafts, SQLiteIntakeStorage(runtime.drafts.path))

    def runtime(self, campaign):
        item = self.commands.find(campaign)
        runtime = create_runtime(self.source.drafts.path, media_dir=DEMO_MEDIA_DIR, campaign_id=campaign,
                                 operator=self.source.operator, context=self.source.drafts.context,
                                 access=self.source.drafts.access, initialize=False, planner_simulator=self.simulator)
        return runtime, item

    def create(self, data):
        result = self.commands.create(data)
        # The campaign/receipt already exist atomically. This initialization is
        # restartable and never makes a provider request or creates another campaign.
        runtime, _ = self.runtime(result['campaign_id'])
        return self.message(result['campaign_id'], {
            'request': result['request'], 'operation_id': result['run_id'], 'revision': 1,
            'after_message': 0, 'store_id': runtime.drafts.command_store()})

    def read(self, campaign):
        runtime, item = self.runtime(campaign)
        try:
            conversation = runtime.planner.conversations.read(item['session_id'])
        except LookupError:
            conversation = None
        run = runtime.planner.read(conversation['latest_run_id']) if conversation and conversation['latest_run_id'] else None
        draft = runtime.drafts.read()
        current_sources = knowledge_context(runtime.knowledge.read()['records'])['sources']
        effective = {(r['id'], r['version']) for r in current_sources}
        context_changed = {(r['id'], r['version']) for r in draft['brief'].get('sources', [])} != effective
        if context_changed:
            for artifact in draft['preparation_drafts']:
                if artifact['status'] == 'current':
                    artifact.update(status='stale', stale_reason='A reviewed source changed or was retired.')
        return {'draft': draft, 'conversation': conversation, 'run': run, 'context_changed': context_changed,
                'initial_request': item if conversation is None else None,
                'campaigns': self.commands.list(), 'mode': 'offline_text_baseline',
                'store_id': runtime.drafts.command_store()}

    def message(self, campaign, data):
        if isinstance(data, dict) and set(data) == {'run_id', 'store_id'}:
            if not isinstance(data['run_id'], str) or not re.fullmatch('[0-9a-f]{32}', data['run_id']) or not isinstance(data['store_id'], str):
                raise ValueError('Supply the original run and store identity.')
            runtime, item = self.runtime(campaign)
            if runtime.drafts.command_store() != data['store_id']:
                raise PackageConflict('This request belongs to a different store.')
            existing = runtime.planner.read(data['run_id'])
            if existing['planner']['session_id'] != item['session_id']:
                raise PermissionError('Resume the original campaign conversation.')
            runtime.planner.resume(data['run_id'], max_steps=4)
            return self.read(campaign)
        if not isinstance(data, dict) or set(data) != {'request','operation_id','revision','after_message','store_id'}:
            raise ValueError('Send an exact working-brief request and its original references.')
        request_text(data['request'])
        if (type(data['revision']) is not int or data['revision'] < 1
                or type(data['after_message']) is not int or data['after_message'] < 0
                or not isinstance(data['store_id'], str)):
            raise ValueError('Supply current campaign, conversation and store references.')
        runtime, item = self.runtime(campaign)
        if runtime.drafts.command_store() != data['store_id']:
            raise PackageConflict('This request belongs to a different store. Reload before continuing.')
        catalog = runtime.planner.catalogs.register('Intake placeholder; no discovery performed', [
            {'video_id': 'BRIEF000001', 'description': 'No video has been selected. This placeholder is not scene evidence.',
             'source': 'synthetic'}])
        run = runtime.planner.start(data['request'], 'simulated', item['session_id'], data['operation_id'], catalog,
                                    after_message=data['after_message'], draft_permission='brief',
                                    expected_revision=data['revision'])
        outcome = runtime.planner.resume(run, max_steps=4)
        return {**self.read(campaign), 'run': outcome}
