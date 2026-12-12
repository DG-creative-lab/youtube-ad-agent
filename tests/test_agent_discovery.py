"""Agent proposals and application discovery share real native/HTTP recovery boundaries."""
from contextlib import closing
from copy import deepcopy
from dataclasses import replace
from functools import partial
import json
from pathlib import Path
import sqlite3
import unittest
from unittest.mock import patch
from uuid import uuid4
import test_campaign_intake as fixtures
from support.live_metadata import LiveMetadataFixture,TITLE,DESCRIPTION,DISCOVERED,KEY
from campaign_agent.bootstrap.runtime import DEMO_MEDIA_DIR,create_provider_sessions
from campaign_agent.bootstrap.live_metadata import initialize_metadata_ledger
from campaign_agent.application.shortlists import CampaignShortlists
from scripts.placement_review import build_handler


class AgentDiscoveryTests(unittest.TestCase):
    def setUp(self):
        c=self.c=fixtures.CampaignIntakeHttpTests();c.setUp();self.addCleanup(c.doCleanups)
        note=c.runtime.knowledge.command(dict(action='save',id=uuid4().hex,expected_version=0,
            operation_id=uuid4().hex,store_id=c.body['store_id'],title='Narration product',kind='product_note',
            text='Generate and play narration for an eight-second clip.',source_url=''))
        c.runtime.knowledge.command(dict(action='review',id=note['id'],expected_version=1,operation_id=uuid4().hex,store_id=c.body['store_id']))
        status,view=c.call('POST','/api/campaign/intake',c.body|{'model':'provider'})
        self.assertEqual(status,200,view);self.prefix='/api/campaign/intake/'+view['draft']['campaign_id']
        self.key,self.connection,self.selected=c.qualified(self.prefix)
        first=dict(request=view['initial_request']['request'],operation_id=view['initial_request']['run_id'],revision=1,
                   after_message=0,store_id=view['store_id'],model=self.selected['model'],provider_selection_id=self.selected['selection_id'])
        status,self.view=c.call('POST',self.prefix+'/run',first,**self.key)
        self.assertEqual(status,200,self.view);self.assertTrue(self.view['draft']['brief']['task'])
        self.c.provider.calls.clear()

    def command(self,**changes):
        return dict(request='Find relevant videos for this brief.',operation_id=uuid4().hex,
            revision=self.view['draft']['revision'],after_message=self.view['conversation']['latest_message'],
            conversation_id=self.view['conversation']['id'],store_id=self.view['store_id'],
            model=self.selected['model'],provider_selection_id=self.selected['selection_id'],
            discovery=dict(contract='agent-video-discovery/v1',source='authored_fixture',metadata_authorization=None,
                           options=dict(query=None,country=None,language=None)))|changes

    def call(self,command,status=200):
        actual,result=self.c.call('POST',self.prefix+'/run',command,**self.key)
        self.assertEqual(actual,status,result)
        return result

    def counts(self):
        with closing(sqlite3.connect(self.c.path)) as db:
            return {t:db.execute('SELECT COUNT(*) FROM '+t).fetchone()[0] for t in ('inference_ledger','planner_turns','campaign_revisions')}

    def plans(self,view):return [a for a in view['draft']['preparation_drafts'] if a.get('kind')=='discovery_plan']
    def shortlists(self,view):return [a for a in view['draft']['preparation_drafts'] if a.get('kind')=='video_shortlist']

    def live(self, *, max_searches=4):
        folder=Path(self.c.path).parent
        fixture=LiveMetadataFixture(folder,self.c.runtime.drafts,[self.view['draft']['campaign_id']],lambda:self.c.clock[0])
        fixture.config.update(schema='youtube-metadata-access/v2',max_searches_24h=max_searches);fixture.write()
        initialize_metadata_ledger(self.c.runtime.drafts,fixture.config_path,clock=lambda:self.c.clock[0])
        profiles=tuple(replace(p,expires_at=self.c.clock[0]+86400) for p in self.c.provider.metadata.profiles)
        self.c.handler=build_handler(False,self.c.path,operator_token='authored',media_dir=DEMO_MEDIA_DIR,initialize=False,register_catalogs=False,
            provider_metadata=self.c.provider.metadata,provider_profiles=profiles,provider_completion_transport=self.c.provider.transport,
            provider_sessions_factory=partial(create_provider_sessions,clock=lambda:self.c.clock[0]),
            youtube_metadata_config=fixture.config_path,youtube_metadata_transport=fixture.transport,
            youtube_metadata_clock=lambda:self.c.clock[0],youtube_metadata_maintenance=False)
        self.addCleanup(self.c.handler.close_metadata)
        _,self.view=self.c.call('GET',self.prefix)
        cap=self.view['metadata_capability']
        self.assertTrue(cap['search_enabled'])
        return fixture,dict(contract='agent-video-discovery/v1',source='youtube_api',metadata_authorization=cap['authorization'],
                            options=dict(query=None,country='GB',language='en'))

    def test_model_query_invokes_existing_discovery_and_replay_has_no_new_effect(self):
        command=self.command();view=self.call(command)
        self.assertEqual(len(self.c.provider.calls),1)
        plan=self.plans(view)[0];shortlist=self.shortlists(view)[0]
        self.assertEqual(plan['proposal']['query'],'narration timing video editing tutorial')
        self.assertEqual(shortlist['discovery_plan']['query_source'],'agent_proposal')
        self.assertEqual(shortlist['discovery_plan']['agent_plan_id'],plan['id'])
        self.assertEqual(plan['search_command']['operation_id'],shortlist['id'])
        self.assertEqual(view['agent_discovery']['state'],'saved')
        before=self.counts();self.call(command);self.call({'run_id':command['operation_id'],'store_id':command['store_id']})
        self.assertEqual(self.counts(),before);self.assertEqual(len(self.c.provider.calls),1)
        wire=self.c.provider.calls[0];names={t['function']['name'] for t in wire['tools']}
        self.assertEqual(names,{'read_campaign','discover_videos','ask_brief_question'})

    def test_plan_commit_ack_loss_recovers_received_proposal_without_second_model_call(self):
        command=self.command()
        with patch.object(CampaignShortlists,'command',side_effect=OSError('Authored interruption after plan commit')):
            self.call(command,status=503)
        before=len(self.c.provider.calls)
        view=self.call({'run_id':command['operation_id'],'store_id':command['store_id']})
        self.assertEqual(len(self.c.provider.calls),before);self.assertEqual(len(self.plans(view)),1);self.assertEqual(len(self.shortlists(view)),1)

    def test_live_results_stay_out_of_model_receipts_and_native_history(self):
        fixture,grant=self.live()
        def assert_outside_transaction(resource):
            with closing(sqlite3.connect(self.c.path,timeout=0)) as db:
                db.execute('BEGIN IMMEDIATE');db.rollback()
        fixture.hook=assert_outside_transaction
        command=self.command(discovery=grant);view=self.call(command)
        self.assertEqual([resource for resource,_ in fixture.calls],['search','videos'])
        search=fixture.calls[0][1];self.assertEqual((search['q'],search['regionCode'],search['relevanceLanguage'],search['maxResults']),('narration timing video editing tutorial','GB','en','10'))
        self.assertEqual(self.shortlists(view)[0]['result']['source'],'youtube_api')
        before=list(fixture.calls);self.call({'run_id':command['operation_id'],'store_id':command['store_id']});self.assertEqual(fixture.calls,before)
        with closing(sqlite3.connect(self.c.path)) as db:wire='\n'.join(db.iterdump())
        for canary in (TITLE,DESCRIPTION.splitlines()[0],DISCOVERED,KEY):
            self.assertNotIn(canary,wire);self.assertNotIn(canary,json.dumps(self.c.provider.calls))
        self.assertEqual(len(self.c.provider.calls),1)

    def test_original_command_recovers_final_search_after_lost_shortlist_ack(self):
        self.recover_final_search(native_failure=False)

    def test_original_command_recovers_final_search_after_failed_native_commit(self):
        self.recover_final_search(native_failure=True)

    def recover_final_search(self, *, native_failure):
        fixture,grant=self.live(max_searches=1);command=self.command(discovery=grant)
        if native_failure:
            from campaign_agent.adapters.sqlite_drafts import SQLiteDraftRepository
            original=SQLiteDraftRepository.append_snapshot
            def fail(repository,campaign,revision,snapshot):
                if any(a.get('kind')=='video_shortlist' for a in json.loads(snapshot)['preparation_drafts']):
                    raise OSError('Authored interrupted native shortlist commit')
                return original(repository,campaign,revision,snapshot)
            failure=patch.object(SQLiteDraftRepository,'append_snapshot',fail)
        else:
            original=CampaignShortlists.command
            def lost(service,data):
                original(service,data);raise OSError('Authored lost response after shortlist commit')
            failure=patch.object(CampaignShortlists,'command',lost)
        with failure:self.call(command,status=503)
        _,pending=self.c.call('GET',self.prefix)
        self.assertEqual(pending['metadata_capability']['remaining_searches'],0)
        self.assertEqual(len(self.shortlists(pending)),0 if native_failure else 1)
        self.assertEqual([r for r,_ in fixture.calls],['search','videos'])
        before=(len(fixture.calls),len(self.c.provider.calls))
        # The browser retains the full original command, rather than a run-ID-only resume.
        view=self.call(command)
        self.assertEqual((len(fixture.calls),len(self.c.provider.calls)),before)
        self.assertEqual(len(self.shortlists(view)),1)
        self.assertEqual(view['agent_discovery']['state'],'saved')
        saved=self.counts();self.call(command)
        self.assertEqual(self.counts(),saved)
        # Recovery does not create another grant or authorize a different original request.
        fresh=self.command(operation_id=uuid4().hex,revision=view['draft']['revision'],
            after_message=view['conversation']['latest_message'],discovery=grant)
        error=self.call(fresh,status=503);self.assertEqual(error['code'],'quota_exhausted')
        changed=deepcopy(command);changed['discovery']['options']['country']='US'
        for altered in (changed,command|{'request':'Find videos about a different product.'},
                        command|{'revision':command['revision']+1}):
            self.call(altered,status=400)
        self.call(command|{'store_id':'foreign'},status=409)
        self.assertEqual((len(fixture.calls),len(self.c.provider.calls)),before)

    def test_wrong_store_scope_or_changed_grant_is_rejected_before_model_and_api(self):
        fixture,grant=self.live()
        for changes,status in (({'store_id':'foreign'},409),({'discovery':grant|{'metadata_authorization':'f'*64}},503),({'discovery':grant|{'source':'invented'}},400)):
            self.call(self.command(discovery=grant)|changes,status=status)
        self.assertEqual(self.c.provider.calls,[]);self.assertEqual(fixture.calls,[])

    def test_material_clarification_has_no_discovery_effect(self):
        self.c.provider.discovery_reply=('ask_brief_question',{'reason':'material_constraint'})
        view=self.call(self.command());self.assertEqual(view['run']['status'],'needs_input')
        self.assertEqual(self.plans(view),[]);self.assertEqual(self.shortlists(view),[])

    def test_changed_brief_stales_an_unfinished_plan_and_never_retrieves(self):
        command=self.command()
        with patch.object(CampaignShortlists,'command',side_effect=OSError('Authored pending discovery')):self.call(command,status=503)
        _,view=self.c.call('GET',self.prefix)
        # The ordinary keyless correction path on the same draft preserves histories.
        from campaign_agent.bootstrap.intake import LocalCampaignIntake
        runtime,_=LocalCampaignIntake(self.c.runtime).runtime(view['draft']['campaign_id'])
        with runtime.drafts._storage.write() as unit:
            draft=runtime.drafts.read_from(unit.drafts);draft['revision']+=1;draft['brief']['task']='Another task'
            unit.drafts.append_snapshot(runtime.drafts.campaign_id,draft['revision'],json.dumps(draft));unit.commit()
        with patch.object(CampaignShortlists,'command',side_effect=AssertionError('Must not retrieve')):
            self.call({'run_id':command['operation_id'],'store_id':command['store_id']},status=409)

    def test_explicit_query_and_scope_override_are_pinned_and_cannot_be_rewritten(self):
        fixture,grant=self.live()
        command=self.command(request='Find videos: CapCut narration tutorial; Country: US; Language: fr',discovery=grant|{'options':dict(query=None,country=None,language=None)})
        view=self.call(command)
        self.assertEqual(self.plans(view)[0]['proposal']['query'],'CapCut narration tutorial')
        search=fixture.calls[0][1];self.assertEqual((search['q'],search['regionCode'],search['relevanceLanguage']),('CapCut narration tutorial','US','fr'))

    def test_exhausted_search_allowance_denies_before_query_planning(self):
        fixture,grant=self.live()
        # A v2 configuration can explicitly disable searches; it must not spend model tokens first.
        fixture.config['max_searches_24h']=0;fixture.write()
        self.call(self.command(discovery=grant),status=503)
        self.assertEqual(self.c.provider.calls,[]);self.assertEqual(fixture.calls,[])

    def test_missing_or_fabricated_evidence_never_reaches_retrieval(self):
        fixture,grant=self.live()
        self.c.provider.discovery_reply=('discover_videos',{'proposal':{
            'query':'invented query','context':'A proposed context','reason':'An unsupported reason',
            'evidence':[{'source':'brief','quote':'A fabricated quote absent from all sources'}]}})
        view=self.call(self.command(discovery=grant))
        self.assertEqual(view['run']['status'],'running');self.assertEqual(self.plans(view),[])
        view=self.call({'run_id':view['run']['run_id'],'store_id':view['store_id']})
        self.assertEqual(view['run']['status'],'needs_input');self.assertEqual(self.plans(view),[])
        self.assertEqual(fixture.calls,[])

    def test_changed_knowledge_between_proposal_and_commit_withholds_plan(self):
        command=self.command()
        # The handler retains the provider object; its callback mutates current Knowledge during the model receipt.
        class Calls(list):
            def append(inner,value):
                super().append(value)
                records=self.c.runtime.knowledge.read()['records'];note=next(r for r in records if r['kind']=='product_note')
                self.c.runtime.knowledge.command(dict(action='retire',id=note['id'],expected_version=note['version'],
                    operation_id=uuid4().hex,store_id=self.c.body['store_id']))
        self.c.provider.calls=Calls()
        self.call(command,status=409)
        _,view=self.c.call('GET',self.prefix);self.assertEqual(self.plans(view),[]);self.assertEqual(self.shortlists(view),[])

    def test_unscoped_original_request_cannot_invoke_discovery_tool(self):
        command=self.command(request='Summarise this campaign.')
        command.pop('discovery')
        self.c.provider.forced_tool=('discover_videos',{'proposal':{
            'query':'narration tutorial','context':'Narration','reason':'Proposed','evidence':[{'source':'request','quote':command['request']}]}})
        view=self.call(command)
        self.assertEqual(view['run']['status'],'running');self.assertEqual(self.plans(view),[]);self.assertEqual(self.shortlists(view),[])
        from campaign_agent.agent.brief_models import brief_request_body
        body=brief_request_body({'brief_intake':True,'request':'Inspect the brief.','revision':2,'draft_permission':'brief'},[],{'prompt_version':'campaign-brief-v1'})
        self.assertNotIn('discover_videos',{t['function']['name'] for t in body['tools']})

    def test_tool_commit_rollback_recovers_the_received_model_receipt(self):
        from campaign_agent.application.agent_discovery import AgentDiscovery
        command=self.command();original=AgentDiscovery.save_from
        def failed(service,*args,**kwargs):
            original(service,*args,**kwargs);raise OSError('Authored rollback before native tool commit')
        with patch.object(AgentDiscovery,'save_from',failed):self.call(command,status=503)
        self.assertEqual(len(self.c.provider.calls),1)
        _,view=self.c.call('GET',self.prefix);self.assertEqual(self.plans(view),[])
        view=self.call({'run_id':command['operation_id'],'store_id':command['store_id']})
        self.assertEqual(len(self.c.provider.calls),1);self.assertEqual(len(self.plans(view)),1);self.assertEqual(len(self.shortlists(view)),1)

    def test_completed_operation_cannot_change_its_discovery_scope(self):
        command=self.command();self.call(command);before=len(self.c.provider.calls)
        changed=deepcopy(command);changed['discovery']['options']['country']='US'
        self.call(changed,status=400);self.assertEqual(len(self.c.provider.calls),before)

    def test_current_provider_secret_cannot_enter_a_discovery_plan(self):
        command=self.command();command['discovery']['options']['query']=self.c.provider.metadata.keys[0]
        self.call(command,status=400);self.assertEqual(self.c.provider.calls,[])
        with closing(sqlite3.connect(self.c.path)) as db:
            self.assertNotIn(self.c.provider.metadata.keys[0],'\n'.join(db.iterdump()))

    def test_empty_live_search_is_saved_as_an_empty_bounded_result(self):
        import io
        original=LiveMetadataFixture.transport
        def empty(fixture,request,**kwargs):
            response=original(fixture,request,**kwargs)
            if request.full_url.split('?',1)[0].endswith('/search'):
                response.close();return io.BytesIO(b'{"items":[]}')
            return response
        with patch.object(LiveMetadataFixture,'transport',empty):
            fixture,grant=self.live();view=self.call(self.command(discovery=grant))
        result=self.shortlists(view)[0]['result']
        self.assertEqual(result['candidates'],[]);self.assertEqual([r for r,_ in fixture.calls],['search'])
        self.assertTrue(any(e['status']=='no_search_results' for e in result['excluded']))

    def test_scoped_discovery_cannot_prepare_an_unrelated_handoff(self):
        self.c.provider.forced_tool=('prepare_campaign_handoff',{})
        view=self.call(self.command())
        self.assertEqual(view['run']['status'],'running')
        self.assertEqual(view['draft']['revision'],self.view['draft']['revision'])
        self.assertEqual(view['draft']['preparation_drafts'],self.view['draft']['preparation_drafts'])

    def test_changed_metadata_grant_blocks_original_pending_search_without_replanning(self):
        fixture,grant=self.live();command=self.command(discovery=grant)
        with patch.object(CampaignShortlists,'command',side_effect=OSError('Authored pending search')):
            self.call(command,status=503)
        fixture.config['max_searches_24h']=3;fixture.write()
        self.call(command,status=503)
        self.call({'run_id':command['operation_id'],'store_id':command['store_id']},status=503)
        fixture.config.update(max_searches_24h=4,expires_at=self.c.clock[0]+1);fixture.write()
        self.c.clock[0]+=2
        self.call(command,status=503)
        self.assertEqual(len(self.c.provider.calls),1);self.assertEqual(fixture.calls,[])
        _,view=self.c.call('GET',self.prefix);self.assertEqual(self.shortlists(view),[])

    def test_missing_saved_task_can_clarify_with_new_reviewed_sources_without_search(self):
        from campaign_agent.bootstrap.intake import LocalCampaignIntake
        runtime,_=LocalCampaignIntake(self.c.runtime).runtime(self.view['draft']['campaign_id'])
        with runtime.drafts._storage.write() as unit:
            draft=runtime.drafts.read_from(unit.drafts);draft['revision']+=1
            draft['brief']['task']='';draft['brief']['sources']=[]
            unit.drafts.append_snapshot(runtime.drafts.campaign_id,draft['revision'],json.dumps(draft));unit.commit()
        _,self.view=self.c.call('GET',self.prefix)
        self.c.provider.discovery_reply=('ask_brief_question',{'reason':'product_task'})
        with patch.object(CampaignShortlists,'command',side_effect=AssertionError('No task; no retrieval')):
            view=self.call(self.command())
        self.assertEqual(view['run']['status'],'needs_input');self.assertEqual(self.plans(view),[])
