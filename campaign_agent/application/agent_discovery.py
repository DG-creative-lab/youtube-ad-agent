"""Save an agent proposal atomically; continue its original shortlist outside the runner transaction."""
from copy import deepcopy
import json
from campaign_agent.domain.agent_discovery import CONTRACT, binding, proposal, requested
from campaign_agent.domain.discovery_plans import plan as baseline_plan, request_options
from campaign_agent.domain.fingerprints import package_fingerprint
from campaign_agent.domain.errors import PackageConflict
from campaign_agent.ports.live_metadata import MetadataAccessError


class AgentDiscovery:
    def __init__(self, shortlists):
        self.shortlists=shortlists
        self.drafts=shortlists.drafts

    @staticmethod
    def scope(value, request):
        if not requested(request):raise ValueError('Discovery requires an explicit find-videos request.')
        grant=binding(value)
        grant['options']=request_options(request,grant['options'])
        return grant

    def admit(self, value, request):
        grant=self.scope(value,request)
        self.drafts.require('youtube:agent.run');self.drafts.require('youtube:campaign.draft')
        current=self.drafts.read()
        if current['brief'].get('task'):
            baseline_plan(current['brief'],grant['options'])
            self.shortlists._sources(current)
        if grant['source']=='youtube_api':
            if self.shortlists.live is None:raise MetadataAccessError('configuration_unavailable')
            cap=self.shortlists.live.capability(self.drafts.campaign_id)
            if cap.get('state')!='available' or cap.get('authorization')!=grant['metadata_authorization']:
                raise MetadataAccessError('configuration_changed')
            if not cap.get('search_enabled'):raise MetadataAccessError('search_not_authorized')
            if cap.get('remaining_searches')==0 or cap.get('remaining_units')==0:raise MetadataAccessError('quota_exhausted')
        return grant

    def save_from(self, records, source, operation, value):
        self.drafts.require('youtube:agent.run');self.drafts.require('youtube:campaign.draft')
        grant=binding(source.get('discovery_binding'))
        if source.get('draft_permission')!='brief':raise PermissionError('Discovery needs scoped draft permission.')
        current=self.drafts.read_from(records)
        if current['revision']!=source['revision']:raise PackageConflict('The campaign changed before discovery planning.')
        self.shortlists._sources(current)
        proposed=proposal(value,current['brief'],source['request'],source.get('knowledge_context',{}),grant)
        ident=package_fingerprint({'run':operation,'stage':CONTRACT})[:32]
        child=package_fingerprint({'plan':ident,'stage':'shortlist'})[:32]
        saved=deepcopy(current);saved['revision']+=1
        options={k:proposed['search'][k] for k in ('query','country','language')}
        # Explicit any prevents a later default from being re-inherited as a hidden filter.
        options={k:('any' if v is None and k!='query' else v) for k,v in options.items()}
        command={'request':source['request'],'operation_id':child,'revision':saved['revision'],
                 'store_id':self.drafts._store_from(records),'discovery':options,'agent_plan_id':ident}
        if grant['source']=='youtube_api':command.update(source='youtube_api',metadata_authorization=grant['metadata_authorization'],refresh=False)
        artifact={'id':ident,'kind':'discovery_plan','title':'Agent video discovery plan','status':'current',
                  'actor_id':self.drafts.operator.id,'run_id':operation,'brief_revision':current['brief']['revision'],
                  'brief_fingerprint':package_fingerprint(current['brief']),'proposal':proposed,'source':grant['source'],
                  'search_command':command}
        for old in saved['preparation_drafts']:
            if old.get('kind')=='discovery_plan' and old.get('status')=='current':old['status']='superseded'
        saved['preparation_drafts'].append(artifact)
        wire=json.dumps(saved)
        if len(wire.encode())>2_000_000:raise ValueError('The campaign artifact limit is reached.')
        records.append_snapshot(self.drafts.campaign_id,saved['revision'],wire)
        self.drafts.require('youtube:campaign.draft');self.drafts.require('youtube:agent.run')
        return {'revision':saved['revision'],'plan_id':ident,'query':proposed['query'],
                'message':'Search plan saved: '+proposed['query']+'. Retrieval is a separate bounded application step; inspect the shortlist for its outcome.',
                'reply_version':1,'reply_code':'discovery_plan_saved'},'ready_for_review'

    def continue_run(self, outcome):
        result=outcome.get('result') or {}
        if result.get('reply_code')!='discovery_plan_saved':return None
        self.drafts.require('youtube:agent.run');self.drafts.require('youtube:campaign.draft')
        current=self.drafts.read()
        plan=next((a for a in current['preparation_drafts'] if a['id']==result['plan_id'] and a.get('kind')=='discovery_plan'),None)
        if plan is None or plan.get('actor_id')!=self.drafts.operator.id or plan.get('run_id')!=outcome['run_id']:
            raise PackageConflict('The original discovery plan is unavailable.')
        command=plan['search_command']
        prior=next((a for a in current['preparation_drafts'] if a['id']==command['operation_id'] and a.get('kind')=='video_shortlist'),None)
        if prior is not None:
            return {'plan_id':plan['id'],'shortlist_id':prior['id'],'state':'saved' if prior['status']=='current' else 'stale'}
        if plan['status']!='current' or plan['brief_fingerprint']!=package_fingerprint(current['brief']):
            raise PackageConflict('This discovery plan is stale. Plan again from the current brief.')
        artifact=self.shortlists.command(command)
        return {'plan_id':plan['id'],'shortlist_id':artifact['id'],'state':'saved'}
