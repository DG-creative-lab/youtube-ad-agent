"""Explicit local-only assembly for conversational working briefs."""
import re
import json
import hashlib
from pathlib import Path
from time import time, monotonic
from campaign_agent.application.intake import CampaignIntake
from campaign_agent.adapters.local_access import LocalDemoAccess
from campaign_agent.adapters.sqlite_intake import SQLiteIntakeStorage
from campaign_agent.bootstrap.runtime import create_runtime, DEMO_MEDIA_DIR
from campaign_agent.domain.access_binding import LOCAL_CONTEXT, LOCAL_OPERATOR
from campaign_agent.domain.briefs import request_text
from campaign_agent.domain.knowledge import context as knowledge_context
from campaign_agent.domain.errors import PackageConflict
from campaign_agent.domain.fingerprints import package_fingerprint
from campaign_agent.adapters.openrouter_reviews import OpenRouterPlanner
from campaign_agent.ports.inference import ProviderError
from campaign_agent.application.shortlists import CampaignShortlists
from campaign_agent.application.agent_discovery import AgentDiscovery
from campaign_agent.application.video_discovery import VideoDiscovery
from campaign_agent.adapters.authored_video_metadata import AuthoredVideoMetadata
from campaign_agent.adapters.video_metadata import MemoryMetadataCache
from campaign_agent.ports.live_metadata import MetadataAccessError
from campaign_agent.domain.discovery_plans import plan as discovery_plan
from campaign_agent.application.scenes import CampaignScenes
from campaign_agent.application.scene_batches import CampaignSceneBatches
from campaign_agent.domain import scene_batches
from campaign_agent.ports.intake import BRIEF_MODEL_PROMPT
from campaign_agent.adapters.scene_evidence import FileSceneEvidence
from campaign_agent.agent.brief_models import brief_request_body


class LocalCampaignIntake:
    def __init__(self, runtime, *, simulator=None, live_metadata=None):
        if (runtime.operator != LOCAL_OPERATOR or runtime.drafts.context != LOCAL_CONTEXT or runtime.foreground is not None
                or not isinstance(runtime.drafts.access, LocalDemoAccess)):
            raise PermissionError('Working-brief creation is available only in the explicit local workspace.')
        self.source, self.simulator = runtime, simulator
        self.commands = CampaignIntake(runtime.drafts, SQLiteIntakeStorage(runtime.drafts.path))
        self.video_discovery = VideoDiscovery(AuthoredVideoMetadata(), MemoryMetadataCache(), clock=time, timer=monotonic)
        self.live_metadata = live_metadata
        self.scene_store = FileSceneEvidence(str(runtime.drafts.path) + '.scene-evidence')

    @staticmethod
    def scene_example():
        folder = Path(__file__).resolve().parents[2] / 'examples/scene-tutorial'
        evidence = (folder / 'evidence.json').read_bytes()
        media = (folder / 'tutorial.mp4').read_bytes()
        manifest = json.loads((folder / 'manifest.json').read_text())
        if (manifest.get('schema') != 'original-scene-tutorial/v1'
                or manifest.get('evidence_sha256') != hashlib.sha256(evidence).hexdigest()
                or manifest.get('media_sha256') != hashlib.sha256(media).hexdigest()):
            raise ValueError('The original tutorial pairing changed. Regenerate it before loading the example.')
        return json.loads(evidence), media

    def shortlist_result(self, runtime, key):
        draft=runtime.drafts.read()
        artifact=next((x for x in draft['preparation_drafts'] if x['id']==key and x.get('kind')=='video_shortlist'),None)
        if artifact is None or artifact['status']!='current':raise LookupError('The current shortlist is unavailable.')
        result=artifact['result']
        if result.get('schema')=='video-shortlist-reference/v1':
            if self.live_metadata is None:raise LookupError('The original metadata capture is unavailable.')
            projection=self.live_metadata.read(runtime.drafts.command_store(),runtime.drafts.campaign_id,result)
            if projection['availability']!='available':raise LookupError('The original metadata capture expired or is unavailable. Refresh and plan again.')
            result=projection['result']
        return result

    def analysis(self, campaign, data, *, foreground=None):
        scene_batches.command(data)
        runtime,_=self.runtime(campaign)
        if foreground is not None:
            c=foreground.context
            if (c.campaign_id!=campaign or c.actor_id!=runtime.operator.id or c.native!=runtime.drafts.context
                    or foreground.path!=runtime.drafts.path):raise PermissionError('Use the original campaign and provider context.')
            foreground.guard_data(data);foreground.attach(runtime)
        service=runtime.scene_batches;action=data['action']
        if action=='plan':service.plan(data)
        elif action=='cancel':service.cancel(data)
        else:
            if foreground is None:raise ProviderError('waiting_for_credentials')
            if action=='authorize':
                settings=foreground.settings(data['provider_selection_id'],scene_batches.MODEL,'youtube_video',BRIEF_MODEL_PROMPT)
                service.authorize(data,settings)
            else:
                with runtime.drafts._storage.read() as records:
                    runtime.drafts.require('youtube:campaign.read');runtime.drafts._require_store(records,data['store_id'])
                    current=runtime.drafts.read_from(records);batch=service.find(current,data['batch_id'])
                    entry=next((e for e in batch['entries'] if e['evidence_id']==data['entry_id']),None)
                    if entry is None or entry['run_id']!=data['operation_id']:raise PackageConflict('Use the exact original batch child.')
                existing=runtime.planner.owns(entry['run_id'])
                if existing:
                    foreground.use_run(entry['run_id']);settings=foreground.settings_bound
                    if service.completed(current,batch,entry,settings):return self.read(campaign)
                else:settings=foreground.settings(batch['selection_id'],scene_batches.MODEL,'youtube_video',BRIEF_MODEL_PROMPT)
                service.prepare_entry(data,settings)
                foreground.policy.refresh()  # Our admitted source attachment committed a native revision.
                if existing:
                    self.message(campaign,{'run_id':entry['run_id'],'store_id':data['store_id']},foreground=foreground)
                else:
                    self.message(campaign,{'request':'Analyse this public YouTube video for the saved product task.',
                        'operation_id':entry['run_id'],'revision':runtime.drafts.read()['revision'],'after_message':0,
                        'store_id':data['store_id'],'scene_id':entry['evidence_id'],
                        'model':settings['model'],'provider_selection_id':settings['selection_id']},foreground=foreground)
        return self.read(campaign)

    def scene_service(self, runtime):
        def candidates(key):
            draft=runtime.drafts.read()
            artifact=next((x for x in draft['preparation_drafts'] if x['id']==key),None)
            if not artifact or artifact['status']!='current':
                return set()
            result=artifact['result']
            if result.get('schema')=='video-shortlist-reference/v1':
                if self.live_metadata is None:return {}
                try:projection=self.live_metadata.read(runtime.drafts.command_store(),runtime.drafts.campaign_id,result)
                except MetadataAccessError:return {}
                if projection['availability']!='available':return {}
                result=projection['result']
            return {x['video_id']:x for x in result.get('candidates', [])}
        return CampaignScenes(runtime.drafts, self.scene_store,
            lambda: {(r['id'], r['version']) for r in knowledge_context(runtime.knowledge.read()['records'])['sources']},
            candidates, self.scene_example, time)

    def scene(self, campaign, command):
        runtime, _ = self.runtime(campaign)
        runtime.scenes.command(command)
        return self.read(campaign)

    def scene_media(self, campaign, evidence_id):
        runtime, _ = self.runtime(campaign)
        runtime.scenes.pin(evidence_id)
        return self.scene_store.media(runtime.scenes.scope(), evidence_id)

    def scene_frames(self, campaign, inspection_id):
        runtime, _ = self.runtime(campaign)
        return runtime.scenes.frames(inspection_id)

    def shortlist(self, campaign, command):
        runtime, _ = self.runtime(campaign)
        sources = lambda: {(r['id'], r['version']) for r in knowledge_context(runtime.knowledge.read()['records'])['sources']}
        CampaignShortlists(runtime.drafts, self.video_discovery, sources,live=self.live_metadata).command(command)
        return self.read(campaign)

    def forget_metadata(self, campaign, command):
        if (not isinstance(command,dict) or set(command) != {'operation_id','store_id'}
                or not isinstance(command['operation_id'],str) or not re.fullmatch('[0-9a-f]{32}',command['operation_id'])
                or not isinstance(command['store_id'],str)):
            raise ValueError('Bind metadata deletion to its original operation and campaign store.')
        runtime,_ = self.runtime(campaign)
        with runtime.drafts._storage.read() as records:
            runtime.drafts.require('youtube:campaign.read')
            runtime.drafts._require_store(records,command['store_id'])
            runtime.drafts.read_from(records)
        if self.live_metadata:
            self.live_metadata.forget(command['store_id'],command['operation_id'],package_fingerprint(command))
        return self.read(campaign)

    @staticmethod
    def advance(runtime, run):
        if runtime.foreground is None:
            return runtime.planner.resume(run, max_steps=4)
        # Foreground admission refreshes its exact native permit after each
        # committed turn. Use that boundary before advancing another turn.
        for _ in range(4):
            outcome = runtime.planner.resume(run, max_steps=1)
            if outcome['status'] != 'running':
                return outcome
        return outcome

    def runtime(self, campaign):
        item = self.commands.find(campaign)
        remote = self.source.planner.remote
        native_model = type(remote) is OpenRouterPlanner
        runtime = create_runtime(self.source.drafts.path, media_dir=DEMO_MEDIA_DIR, campaign_id=campaign,
                                 operator=self.source.operator, context=self.source.drafts.context,
                                 access=self.source.drafts.access, initialize=False, planner_simulator=self.simulator,
                                 web=self.source.web, brief_mode=True,
                                 main_models=remote.models if native_model else (),
                                 main_transport=remote.transport if native_model else None)
        sources=lambda: {(r['id'],r['version']) for r in knowledge_context(runtime.knowledge.read()['records'])['sources']}
        runtime.agent_discovery=AgentDiscovery(CampaignShortlists(runtime.drafts,self.video_discovery,sources,live=self.live_metadata))
        runtime.scenes = self.scene_service(runtime)
        def batch_run(key):
            if not runtime.planner.owns(key):raise LookupError('The original child has not started.')
            return runtime.planner.read(key)
        runtime.scene_batches=CampaignSceneBatches(runtime.drafts,runtime.scenes,batch_run,
            lambda key:self.shortlist_result(runtime,key),time)
        runtime.planner.remote.scene_service = runtime.scenes
        runtime.planner.remote.request_body = lambda c, h, s: brief_request_body(c, h, s, scene_loader=runtime.scenes.model_evidence)
        return runtime, item

    def create(self, data):
        if isinstance(data, dict) and data.get('model', 'simulated') not in ('simulated', 'provider'):
            remote = self.source.planner.remote
            if self.source.web or type(remote) is not OpenRouterPlanner or data['model'] not in remote.models:
                raise PermissionError('Use a currently admitted model for this campaign; browser inference requires its own qualification.')
        result = self.commands.create(data)
        if result.get('model') == 'provider':
            # Admit the working campaign first. Its own provider connection is
            # qualified afterward; the source campaign grants no inference.
            return self.read(result['campaign_id'])
        # The campaign/receipt already exist atomically. This initialization is
        # restartable and never makes a provider request or creates another campaign.
        runtime, _ = self.runtime(result['campaign_id'])
        return self.message(result['campaign_id'], {
            'request': result['request'], 'operation_id': result['run_id'], 'revision': 1,
            'after_message': 0, 'store_id': runtime.drafts.command_store()})

    def read(self, campaign, conversation_id=None):
        runtime, item = self.runtime(campaign)
        conversations = runtime.planner.conversations.list(include_video=False)
        if conversation_id is not None and (not isinstance(conversation_id, str) or not re.fullmatch('[0-9a-f]{32}', conversation_id)):
            raise ValueError('Choose a valid saved conversation.')
        selected = conversation_id or (conversations[0]['id'] if conversations else item['session_id'])
        try:
            conversation = runtime.planner.conversations.read(selected)
        except LookupError:
            if conversation_id is not None:
                raise
            conversation = None
        run = runtime.planner.read(conversation['latest_run_id']) if conversation and conversation['latest_run_id'] else None
        draft = runtime.drafts.read()
        for artifact in draft.get('preparation_drafts', []):
            if artifact.get('kind') == 'video_shortlist':
                if artifact['result'].get('schema') == 'video-shortlist-reference/v1':
                    reference = artifact['result']
                    try:
                        projection = (self.live_metadata.read(runtime.drafts.command_store(),campaign,reference)
                                      if self.live_metadata else {'availability':'unavailable','reason':'configuration_unavailable'})
                    except MetadataAccessError as error:
                        projection = {'availability':'unavailable','reason':error.code}
                    artifact['metadata_reference'] = reference
                    artifact['availability'] = projection['availability']
                    artifact['metadata_reason'] = projection.get('reason','')
                    artifact['result'] = projection.get('result',reference)
                    artifact['metadata_freshness'] = 'fresh' if projection['availability'] == 'available' else 'unavailable'
                    continue
                expired = artifact['result']['metadata_expires_at'] <= self.video_discovery.clock()
                artifact['metadata_freshness'] = 'stale' if expired else 'fresh'
                for candidate in artifact['result']['candidates']:
                    candidate['freshness'] = artifact['metadata_freshness']
        current_sources = knowledge_context(runtime.knowledge.read()['records'])['sources']
        effective = {(r['id'], r['version']) for r in current_sources}
        context_changed = bool(draft['brief'].get('task')) and {(r['id'], r['version']) for r in draft['brief'].get('sources', [])} != effective
        if context_changed:
            for artifact in draft['preparation_drafts']:
                if artifact['status'] == 'current':
                    artifact.update(status='stale', stale_reason='A reviewed source changed or was retired.')
        projected = {x['id']: x for x in runtime.scenes.project(draft)}
        draft['preparation_drafts'] = [projected.get(x['id'], x) for x in draft['preparation_drafts']]
        try:
            metadata_capability = self.live_metadata.capability(campaign) if self.live_metadata else None
        except MetadataAccessError as error:
            metadata_capability = {'state':'unavailable','preferred':'youtube_api','reason':error.code}
        return {'draft': draft, 'analysis_batches':runtime.scene_batches.project(draft), 'conversation': conversation, 'conversations': conversations,
                **({'discovery_defaults':discovery_plan(draft['brief'],dict(query=None,country=None,language=None))} if draft['brief'].get('task') else {}),
                **({'metadata_capability':metadata_capability} if metadata_capability is not None else {}),
                'initial_session_id': item['session_id'], 'run': run, 'context_changed': context_changed,
                'initial_request': item if conversation is None else None,
                'campaigns': self.commands.list(), 'mode': 'offline_text_baseline' if item.get('model', 'simulated') == 'simulated' else 'model_proposal',
                'model': item.get('model', 'simulated'),
                'store_id': runtime.drafts.command_store()}

    def message(self, campaign, data, *, foreground=None):
        def bind(runtime):
            if foreground is not None:
                c = foreground.context
                if (c.campaign_id != campaign or c.actor_id != runtime.operator.id
                        or c.native != runtime.drafts.context or foreground.path != runtime.drafts.path):
                    raise PermissionError('Use the exact campaign and store provider context.')
                foreground.attach(runtime)
            return runtime
        if isinstance(data, dict) and set(data) == {'run_id', 'store_id'}:
            if not isinstance(data['run_id'], str) or not re.fullmatch('[0-9a-f]{32}', data['run_id']) or not isinstance(data['store_id'], str):
                raise ValueError('Supply the original run and store identity.')
            runtime, item = self.runtime(campaign)
            runtime = bind(runtime)
            if runtime.drafts.command_store() != data['store_id']:
                raise PackageConflict('This request belongs to a different store.')
            existing = runtime.planner.read(data['run_id'])
            session_id = existing['planner']['session_id']
            runtime.planner.conversations.read(session_id)  # Same actor/workspace/campaign ownership.
            if existing['planner']['settings'].get('foreground'):
                if foreground is None:
                    raise ProviderError('waiting_for_credentials')
                foreground.use_run(data['run_id'])
            outcome=self.advance(runtime, data['run_id'])
            discovery=runtime.agent_discovery.continue_run(outcome)
            return {**self.read(campaign,session_id),**({'agent_discovery':discovery} if discovery else {})}
        discovery_fields=({'discovery'} & set(data)) if isinstance(data,dict) else set()
        fields = {'request','operation_id','revision','after_message','store_id'}
        provider_fields = fields | {'model', 'provider_selection_id'}
        scene_fields = ({'scene_id', 'scene_inspection_id'} & set(data)) if isinstance(data, dict) else set()
        if not isinstance(data, dict) or set(data) - scene_fields - discovery_fields not in (
                fields, provider_fields, provider_fields | {'conversation_id'},
                provider_fields | {'conversation_id', 'conversation_nonce'}):
            raise ValueError('Send an exact working-brief request and its original references.')
        request_text(data['request'])
        if (type(data['revision']) is not int or data['revision'] < 1
                or type(data['after_message']) is not int or data['after_message'] < 0
                or not isinstance(data['store_id'], str)
                or not isinstance(data['operation_id'], str) or not re.fullmatch('[0-9a-f]{32}', data['operation_id'])
                or 'conversation_id' in data and (not isinstance(data['conversation_id'], str)
                                                   or not re.fullmatch('[0-9a-f]{32}', data['conversation_id']))):
            raise ValueError('Supply current campaign, conversation and store references.')
        runtime, item = self.runtime(campaign)
        runtime = bind(runtime)
        discovery_binding=None
        if discovery_fields:
            if scene_fields:raise ValueError('Discovery and scene analysis are separate operations.')
            if not (item.get('model')=='provider' or self.simulator is not None):
                raise ValueError('The keyless rules baseline uses the ordinary shortlist command.')
        scene_binding = None
        if scene_fields:
            if (not isinstance(data.get('scene_id'), str) or not re.fullmatch('[0-9a-f]{32}', data['scene_id'])):
                raise ValueError('Use a qualified campaign model for this scene assessment.')
            inspection_id = data.get('scene_inspection_id')
            if inspection_id is not None and (not isinstance(inspection_id, str) or not re.fullmatch('[0-9a-f]{32}', inspection_id)):
                raise ValueError('Choose a current scene inspection.')
            scene_binding = runtime.scenes.pin(data['scene_id'], model=True, inspection_id=inspection_id)
            if item.get('model')!='provider' and scene_binding.get('contract')!='youtube-url-scene-assessment/v1':
                raise ValueError('Use a qualified campaign model for this scene assessment.')
        video=scene_binding is not None and scene_binding.get('contract')=='youtube-url-scene-assessment/v1'
        if video and (inspection_id is not None or 'conversation_id' in data or 'conversation_nonce' in data or data['after_message']!=0):
            raise ValueError('A YouTube scan has its own original operation, without a chat conversation override.')
        if runtime.drafts.command_store() != data['store_id']:
            raise PackageConflict('This request belongs to a different store. Reload before continuing.')
        existing = runtime.planner.read(data['operation_id']) if runtime.planner.owns(data['operation_id']) else None
        if discovery_fields:
            # Original commands validate their pinned scope in planner.start below.
            # Only new work needs a fresh allowance; continuation still authorizes pending effects.
            discovery_binding=(runtime.agent_discovery.scope(data['discovery'],data['request']) if existing else
                               runtime.agent_discovery.admit(data['discovery'],data['request']))
        session_id = (existing['planner']['session_id'] if existing else
            package_fingerprint({'youtube_scan':data['operation_id'],'campaign':campaign})[:32] if video else data.get('conversation_id', item['session_id']))
        if existing and 'conversation_id' in data and data['conversation_id'] != session_id:
            raise PackageConflict('Recover this operation in its original conversation.')
        if 'conversation_nonce' in data:
            nonce = data['conversation_nonce']
            if (not isinstance(nonce, str) or not re.fullmatch('[0-9a-f]{32}', nonce)
                    or session_id != package_fingerprint('working-brief-conversation/v1:'+campaign+':'+nonce)[:32]):
                raise ValueError('Use a fresh conversation identity bound to this campaign.')
        # The retained conversation column is a context identity for briefs,
        # not a catalog. Brief preparation performs no discovery or catalog write.
        catalog = package_fingerprint({'working_brief': campaign})[:32]
        try:
            conversation = runtime.planner.conversations.read(session_id)
        except LookupError:
            conversation = None
        if conversation is None and session_id != item['session_id'] and 'conversation_nonce' not in data and not video:
            raise ValueError('A new conversation requires its campaign-bound identity.')
        if conversation:
            original = next((m for m in conversation['messages']
                             if m['role'] == 'user' and m['run_id'] == data['operation_id']), None)
            if original:
                catalog = original['catalog_id']  # Recover pre-upgrade admitted jobs unchanged.
        permission = (existing['planner']['draft_permission'] if existing else
                      'knowledge' if request_text(data['request']).casefold().startswith('remember ') else 'brief')
        provider = item.get('model') == 'provider' or video
        if provider and (foreground is None or set(data) - scene_fields - discovery_fields not in (
                provider_fields, provider_fields | {'conversation_id'}, provider_fields | {'conversation_id', 'conversation_nonce'})):
            raise ProviderError('waiting_for_credentials')
        if not provider and (set(data)-discovery_fields != fields or foreground is not None and foreground.credential is not None):
            raise ProviderError('invalid_request')
        run = runtime.planner.start(data['request'], data['model'] if provider else item.get('model', 'simulated'), session_id, data['operation_id'], catalog,
                                    after_message=data['after_message'], draft_permission=permission,
                                    provider_selection_id=data['provider_selection_id'] if provider else None,
                                    expected_revision=data['revision'], scene_binding=scene_binding,discovery_binding=discovery_binding)
        if provider:
            foreground.use_run(run)
        outcome = self.advance(runtime, run)
        discovery=runtime.agent_discovery.continue_run(outcome)
        return {**self.read(campaign, item['session_id'] if video else session_id), 'run': outcome,**({'agent_discovery':discovery} if discovery else {})}
