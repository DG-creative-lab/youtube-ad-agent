"""One authority/commit path for internal shortlist artifacts, without model inference."""
from copy import deepcopy
import json
import re

from campaign_agent.application.video_discovery import VideoDiscovery
from campaign_agent.domain.briefs import SCHEMA, request_text
from campaign_agent.domain.errors import PackageConflict
from campaign_agent.domain.fingerprints import package_fingerprint
from campaign_agent.ports.live_metadata import MetadataAccessError
from campaign_agent.domain.discovery_plans import plan as discovery_plan, request_options


class CampaignShortlists:
    def __init__(self, drafts, discovery: VideoDiscovery, current_sources, *, live=None):
        self.drafts, self.discovery, self.current_sources = drafts, discovery, current_sources
        self.live = live

    def _sources(self, current):
        expected = {(r['id'], r['version']) for r in current['brief'].get('sources', [])}
        if self.current_sources() != expected:
            raise PackageConflict('Reviewed sources changed. Revise the brief before preparing a shortlist.')

    def _current(self, records, command):
        self.drafts.require('youtube:campaign.read')
        self.drafts.require('youtube:campaign.draft')
        self.drafts._require_store(records, command['store_id'])
        current = self.drafts.read_from(records)
        if current['brief'].get('schema') != SCHEMA or not current['brief'].get('task', '').strip():
            raise ValueError('Save a product task in this working brief before preparing a shortlist.')
        return current

    @staticmethod
    def _replay(current, operation, digest):
        found = next((x for x in current['preparation_drafts'] if x['id'] == operation), None)
        if found is not None:
            if found.get('kind') != 'video_shortlist' or found.get('input_hash') != digest:
                raise PackageConflict('This operation belongs to a different original request.')
            return found

    def command(self, command):
        fields = {'request', 'operation_id', 'revision', 'store_id'}
        live_fields = fields | {'source','metadata_authorization','refresh'}
        agent_fields={'agent_plan_id'} & set(command) if isinstance(command,dict) else set()
        if (not isinstance(command, dict) or set(command)-agent_fields not in (fields,live_fields,fields|{'discovery'},live_fields|{'discovery'})
                or type(command['revision']) is not int or command['revision'] < 1
                or not isinstance(command['store_id'], str)
                or not isinstance(command['operation_id'], str) or not re.fullmatch('[0-9a-f]{32}', command['operation_id'])):
            raise ValueError('Supply the exact shortlist request and current campaign/store references.')
        request_text(command['request'])
        live = 'source' in command
        if live and (command['source'] != 'youtube_api' or type(command['refresh']) is not bool
                or not isinstance(command['metadata_authorization'], str) or not re.fullmatch('[0-9a-f]{64}', command['metadata_authorization'])):
            raise ValueError('Bind this read to the visible metadata configuration and source.')
        if not live and self.discovery.metadata.source_kind != 'authored_fixture':
            raise PermissionError('Live metadata persistence requires its separate source-use and retention contract.')
        digest = package_fingerprint(command)
        with self.drafts._storage.read() as records:
            current = self._current(records, command)
            original = self._replay(current, command['operation_id'], digest)
            if original:
                return original
            self._sources(current)
            if current['revision'] != command['revision']:
                raise PackageConflict('The campaign changed. Reopen the brief before preparing a shortlist.')
        if agent_fields:
            plan_record=next((a for a in current['preparation_drafts'] if a.get('kind')=='discovery_plan' and a['id']==command['agent_plan_id']),None)
            if (plan_record is None or plan_record['status']!='current' or plan_record.get('actor_id')!=self.drafts.operator.id
                    or plan_record.get('search_command')!=command):
                raise PackageConflict('Use the exact current agent discovery plan and its original search operation.')
        lookup = None
        plan=discovery_plan(current['brief'],request_options(command['request'],command['discovery'])) if 'discovery' in command else None
        if agent_fields and plan is not None:
            plan.update(query_source='agent_proposal',agent_plan_id=command['agent_plan_id'])
        if live:
            if self.live is None:
                raise MetadataAccessError('configuration_unavailable')
            def check():
                with self.drafts._storage.read() as records:
                    latest = self._current(records,command)
                    self._sources(latest)
                    if package_fingerprint(latest) != package_fingerprint(current):
                        raise PackageConflict('The campaign changed during discovery. Prepare again from its latest revision.')
            result,lookup = self.live.prepare(command,self.drafts.campaign_id,current['brief']['task'],check,discovery_plan=plan)
        else:
            result = self.discovery.collect(command['request'], current['brief']['task'], command['store_id'],discovery_plan=plan)
            if result['source'] != 'authored_fixture' or any(x['source'] != 'authored_fixture' for x in result['candidates']):
                raise PermissionError('This source is unavailable for permanent shortlist artifacts.')
        artifact = {'id': command['operation_id'], 'kind': 'video_shortlist', 'title': 'Sourced video shortlist',
            'status': 'current', 'input_hash': digest, 'request': command['request'],
            'brief_revision': current['brief']['revision'], 'brief_fingerprint': package_fingerprint(current['brief']),
            'result': result}
        if plan is not None:artifact.update(discovery_plan=plan,discovery_options=command['discovery'])
        with self.drafts._storage.write() as unit:
            latest = self._current(unit.drafts, command)
            original = self._replay(latest, command['operation_id'], digest)
            if original:
                return original
            self._sources(latest)
            if package_fingerprint(latest) != package_fingerprint(current):
                raise PackageConflict('The campaign changed during discovery. Prepare again from its latest revision.')
            if lookup:
                lookup.validate()
            saved = deepcopy(latest)
            for old in saved['preparation_drafts']:
                if old.get('kind') == 'video_shortlist' and old['status'] == 'current':
                    old['status'] = 'superseded'
            saved['preparation_drafts'].append(artifact)
            saved['revision'] += 1
            snapshot = json.dumps(saved)
            if len(snapshot.encode()) > 2_000_000:
                raise ValueError('This campaign has reached the bounded artifact storage limit.')
            self.drafts.require('youtube:campaign.draft')
            unit.drafts.append_snapshot(self.drafts.campaign_id, saved['revision'], snapshot)
            self.drafts.require('youtube:campaign.draft')
            self.drafts.require('youtube:campaign.read')
            if lookup:
                lookup.validate()
            unit.commit()
        if lookup:
            lookup.committed()
        return artifact
