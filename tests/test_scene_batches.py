"""Real native batch mandates and existing foreground scans; authored transports only."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3
import unittest
from unittest.mock import patch
from uuid import uuid4
import test_youtube_url_scenes as fixtures
from campaign_agent.adapters.sqlite_drafts import SQLiteDraftRepository
from campaign_agent.ports.inference import ProviderError
from scripts.evaluate_live_capability import TrialFailure


class SceneBatchTests(unittest.TestCase):
    def setUp(self):
        self.f=f=fixtures.YoutubeURLTests();f.setUp();self.addCleanup(f.doCleanups)
        f.view=f.app.shortlist(f.campaign,dict(request='Shortlist https://youtu.be/demoEdit001 https://youtu.be/demoEdit002',**f.common()))
        self.shortlist=f.view['draft']['preparation_drafts'][-1]['id']
        self.prefix=f.prefix+'/analysis'
        self.view=f.view

    def command(self,action,**values):
        return dict(action=action,operation_id=uuid4().hex,store_id=self.view['store_id'],revision=self.view['draft']['revision'],**values)

    def send(self,command,credential=False):
        self.view=self.f.driver.request(self.prefix,command,credential=credential)
        return self.view

    def batch(self):return self.view['analysis_batches'][-1]

    def plan(self,limit=2):
        self.send(self.command('plan',shortlist_id=self.shortlist,max_candidates=limit));return self.batch()

    def authorization_command(self,budget='2.00'):
        selected=self.f.selection()
        return self.command('authorize',batch_id=self.batch()['id'],permission_reference='Authored analysis permission for this exact public set.',max_total_usd=budget,provider_selection_id=selected['selection_id'])

    def authorize(self,budget='2.00'):
        command=self.authorization_command(budget)
        self.send(command,True);return command

    def private_consent(self,command):
        runtime,_=self.f.app.runtime(self.f.campaign)
        return runtime.scenes.store.read(runtime.scenes.scope(),command['operation_id'])

    def advance(self,entry=None):
        entry=entry or self.batch()['entries'][0]
        return self.command('advance',batch_id=self.batch()['id'],entry_id=entry['evidence_id'])|{'operation_id':entry['run_id']}

    def test_plan_authorize_scan_replay_and_complete_population(self):
        plan=self.plan();self.assertEqual(plan['population'],dict(retrieved=2,eligible=2,selected=2,ineligible=0,deferred=0,upstream_exclusions=0,analyzed=0,not_evaluated=2))
        self.assertEqual(self.f.provider.calls,[]);self.assertEqual(plan['required_total_usd'],'2.00')
        auth=self.authorize();self.assertEqual(self.f.provider.calls,[])
        self.send(auth,True)
        first,second=list(self.batch()['entries'])
        command=self.advance(first);self.send(command,True)
        self.assertEqual(len(self.f.provider.calls),1);self.send(command,True);self.assertEqual(len(self.f.provider.calls),1)
        self.send(self.advance(second),True);self.assertEqual(len(self.f.provider.calls),2)
        self.assertEqual(self.batch()['state'],'complete');self.assertEqual(self.batch()['population']['analyzed'],2)
        self.assertEqual(self.batch()['population']['not_evaluated'],0)
        with closing(sqlite3.connect(self.f.path)) as db:
            rows=db.execute('SELECT snapshot FROM campaign_revisions').fetchall()
            for raw, in rows:
                own=[a for a in json.loads(raw).get('preparation_drafts',[]) if a.get('kind') in {'analysis_batch','scene_evidence'}]
                for value in ('demoEdit001','demoEdit002','Authored analysis permission'):
                    self.assertNotIn(value,json.dumps(own))

    def test_undersized_envelope_does_not_authorize_or_dispatch(self):
        self.plan();selected=self.f.selection()
        with self.assertRaises(TrialFailure):self.send(self.command('authorize',batch_id=self.batch()['id'],permission_reference='Authored consent',max_total_usd='1.00',provider_selection_id=selected['selection_id']),True)
        self.assertEqual(self.f.provider.calls,[])
        self.assertEqual(self.f.app.read(self.f.campaign)['analysis_batches'][-1]['state'],'planned')

    def test_native_assessment_failure_recovers_original_receipt_without_second_call(self):
        self.plan(1);self.authorize('1.00');command=self.advance()
        original=SQLiteDraftRepository.append_snapshot
        def fail(repository,campaign,revision,snapshot):
            if any(a.get('scan_id')==command['operation_id'] for a in json.loads(snapshot)['preparation_drafts']):raise OSError('Authored assessment save failure')
            return original(repository,campaign,revision,snapshot)
        with patch.object(SQLiteDraftRepository,'append_snapshot',fail):
            with self.assertRaises(TrialFailure):self.send(command,True)
        self.assertEqual(len(self.f.provider.calls),1)
        self.send(command,True);self.assertEqual(len(self.f.provider.calls),1);self.assertEqual(self.batch()['state'],'complete')

    def test_cancel_fences_inflight_reply_and_remaining_children(self):
        self.plan();self.authorize();command=self.advance()
        original=self.f.provider.transport
        def cancel(request,**kwargs):
            # The provider response arrives after another request withdraws the mandate.
            cancellation=self.command('cancel',batch_id=self.batch()['id'])
            self.f.driver.request(self.prefix,cancellation,credential=False)
            return original(request,**kwargs)
        self.f.driver.transport=cancel
        # PreviewDriver rebuilds its handler with .transport for every command.
        self.send(command,True)
        latest=self.f.app.read(self.f.campaign);self.assertEqual(latest['analysis_batches'][-1]['state'],'cancelled')
        self.assertEqual(latest['analysis_batches'][-1]['population']['analyzed'],0)
        with self.assertRaises(TrialFailure):self.send(self.advance(self.batch()['entries'][1]),True)
        self.assertEqual(len(self.f.provider.calls),1)

    def test_foreign_store_changed_scope_and_unapproved_batch_make_no_call(self):
        self.plan(1);selected=self.f.selection();entry=self.batch()['entries'][0]
        with self.assertRaises(TrialFailure):self.send(self.advance(),True)
        self.authorize('1.00');command=self.advance()
        for changed in (command|{'store_id':'foreign'},command|{'entry_id':uuid4().hex},command|{'operation_id':uuid4().hex}):
            with self.assertRaises(TrialFailure):self.send(changed,True)
        self.assertEqual(self.f.provider.calls,[])

    def test_alternate_manual_scan_cannot_bypass_fixed_child_or_account(self):
        self.plan(1);self.authorize('1.00');command=self.advance()
        # Interrupt after source admission, before the normal child runner starts.
        with patch.object(type(self.f.app),'message',side_effect=OSError('Authored gap')):
            with self.assertRaises(TrialFailure):self.send(command,True)
        self.f.view=self.f.app.read(self.f.campaign)
        with self.assertRaises(TrialFailure):self.f.scan(self.batch()['entries'][0]['evidence_id'],self.f.selection())
        self.assertEqual(self.f.provider.calls,[])
        self.send(command,True);self.assertEqual(len(self.f.provider.calls),1)

    def test_invalid_duration_and_limit_keep_the_full_population_visible(self):
        from campaign_agent.adapters.authored_video_metadata import VIDEOS
        with patch.dict(VIDEOS['demoEdit002']['contentDetails'],duration='PT11M'):
            # Fetch a fresh supplied-source shortlist after the fixture changes.
            from campaign_agent.adapters.video_metadata import MemoryMetadataCache
            self.f.app.video_discovery.cache=MemoryMetadataCache()
            self.f.view=self.f.app.shortlist(self.f.campaign,dict(request='Shortlist https://youtu.be/demoEdit001 https://youtu.be/demoEdit002',**self.f.common()))
            self.shortlist=self.f.view['draft']['preparation_drafts'][-1]['id'];self.view=self.f.view
            plan=self.plan(1)
        self.assertEqual(plan['population']['retrieved'],2);self.assertEqual(plan['population']['ineligible'],1)
        self.assertEqual(plan['population']['selected'],1);self.assertEqual(self.f.provider.calls,[])

    def test_changed_brief_prevents_scan_and_cancellation_still_works(self):
        self.plan(1);self.authorize('1.00');command=self.advance()
        runtime,_=self.f.app.runtime(self.f.campaign)
        with runtime.drafts._storage.write() as unit:
            draft=runtime.drafts.read_from(unit.drafts);draft['revision']+=1;draft['brief']['task']='A corrected product task'
            runtime.scenes.append(unit.drafts,draft);unit.commit()
        with self.assertRaises(TrialFailure):self.send(command,True)
        self.send(self.command('cancel',batch_id=self.batch()['id']))
        self.assertEqual(self.batch()['state'],'cancelled');self.assertEqual(self.f.provider.calls,[])

    def test_expired_plan_blocks_scan_without_requalifying_or_expanding_expiry(self):
        self.plan(1);self.authorize('1.00');command=self.advance()
        with patch('campaign_agent.bootstrap.intake.time',return_value=self.batch()['expires_at']+1):
            with self.assertRaises(TrialFailure):self.send(command,True)
        self.assertEqual(self.f.provider.calls,[])

    def test_missing_candidate_during_execution_cannot_shrink_the_expected_population(self):
        self.plan();self.authorize();command=self.advance()
        original=type(self.f.app).shortlist_result
        def incomplete(app,runtime,key):
            result=deepcopy(original(app,runtime,key));result['candidates']=result['candidates'][:1];return result
        with patch.object(type(self.f.app),'shortlist_result',incomplete):
            with self.assertRaises(TrialFailure):self.send(command,True)
        self.assertEqual(self.f.provider.calls,[])
        self.assertEqual(self.f.app.read(self.f.campaign)['analysis_batches'][-1]['population']['selected'],2)

    def test_withdrawn_source_denies_its_original_scan(self):
        self.plan(1);self.authorize('1.00');command=self.advance()
        with patch.object(type(self.f.app),'message',side_effect=OSError('Authored gap before runner')):
            with self.assertRaises(TrialFailure):self.send(command,True)
        self.view=self.f.app.read(self.f.campaign)
        self.f.app.scene(self.f.campaign,self.command('forget',evidence_id=command['entry_id']))
        with self.assertRaises(TrialFailure):self.send(command,True)
        self.assertEqual(self.f.provider.calls,[])

    def test_unknown_provider_outcome_keeps_original_reservation_without_retry(self):
        from urllib.error import URLError
        self.plan(1);self.authorize('1.00');command=self.advance()
        calls=[]
        def unknown(request,**kwargs):calls.append(request);raise URLError('Authored uncertain send')
        self.f.driver.transport=unknown
        with self.assertRaises(TrialFailure):self.send(command,True)
        with self.assertRaises(TrialFailure):self.send(command,True)
        self.assertEqual(len(calls),1)
        with closing(sqlite3.connect(self.f.path)) as db:
            row=db.execute('SELECT state,actual_nanos,reserved_nanos FROM inference_ledger WHERE run_id=?',(command['operation_id'],)).fetchone()
        self.assertEqual(row[0],'unknown');self.assertIsNone(row[1]);self.assertGreater(row[2],0)

    def test_empty_population_remains_zero_and_cannot_be_authorized(self):
        runtime,_=self.f.app.runtime(self.f.campaign)
        with runtime.drafts._storage.write() as unit:
            draft=runtime.drafts.read_from(unit.drafts);draft['revision']+=1
            runtime.scenes.find(draft,self.shortlist)['result']['candidates']=[]
            runtime.scenes.append(unit.drafts,draft);unit.commit()
        self.view=self.f.app.read(self.f.campaign);plan=self.plan()
        self.assertEqual(plan['population']['retrieved'],0);self.assertEqual(plan['population']['not_evaluated'],0)
        with self.assertRaises(TrialFailure):self.authorize()
        self.assertEqual(self.f.provider.calls,[])

    def test_partial_discovery_keeps_source_exclusions_visible(self):
        self.f.view=self.f.app.shortlist(self.f.campaign,dict(request='Shortlist https://youtu.be/demoEdit001 https://youtu.be/missing0001',**self.f.common()))
        self.shortlist=self.f.view['draft']['preparation_drafts'][-1]['id'];self.view=self.f.view
        plan=self.plan()
        self.assertEqual(plan['population']['retrieved'],1);self.assertEqual(plan['population']['upstream_exclusions'],1)
        self.assertEqual(plan['discovery_coverage'],'partial');self.assertEqual(plan['population']['selected'],1)

    def test_no_match_and_interrupted_second_video_cannot_certify_a_complete_batch(self):
        from urllib.error import URLError
        self.plan();self.authorize();first,second=self.batch()['entries']
        self.f.provider.forced_tool=('save_scene_assessment',{'proposal':{'status':'no_match','scenes':[]}})
        self.send(self.advance(first),True)
        self.assertEqual(self.batch()['entries'][0]['state'],'no_match')
        self.assertEqual(self.batch()['population']['analyzed'],1)
        def unknown(request,**kwargs):raise URLError('Authored interruption of second video')
        self.f.driver.transport=unknown
        with self.assertRaises(TrialFailure):self.send(self.advance(second),True)
        result=self.f.app.read(self.f.campaign)['analysis_batches'][-1]
        self.assertEqual(result['state'],'authorized');self.assertEqual(result['population']['selected'],2)
        self.assertEqual(result['population']['analyzed'],1);self.assertEqual(result['population']['not_evaluated'],1)


    def test_invalid_candidate_limits_and_malformed_money_cannot_create_effects(self):
        for limit in (0,4,True):
            with self.assertRaises(TrialFailure):self.send(self.command('plan',shortlist_id=self.shortlist,max_candidates=limit))
        self.plan(1);selected=self.f.selection()
        for allowance in ('4.01','1e1','-1','1.001'):
            with self.assertRaises(TrialFailure):self.send(self.command('authorize',batch_id=self.batch()['id'],permission_reference='Authored consent',max_total_usd=allowance,provider_selection_id=selected['selection_id']),True)
        self.assertEqual(self.f.provider.calls,[])


    def test_existing_daily_limit_stops_the_next_child_without_shrinking_the_batch(self):
        import io
        self.plan();self.authorize();first,second=self.batch()['entries']
        original=self.f.provider.transport
        def paid_fixture(request,**kwargs):
            value=json.loads(original(request,**kwargs).read());value['usage']['cost']=0.6
            return io.BytesIO(json.dumps(value).encode())
        self.f.driver.transport=paid_fixture
        self.send(self.advance(first),True)
        with self.assertRaises(TrialFailure):self.send(self.advance(second),True)
        self.assertEqual(len(self.f.provider.calls),1)
        result=self.f.app.read(self.f.campaign)['analysis_batches'][-1]
        self.assertEqual(result['population']['selected'],2);self.assertEqual(result['population']['analyzed'],1)
        self.assertEqual(result['population']['not_evaluated'],1);self.assertEqual(result['required_total_cents'],200)

    def test_new_reviewed_knowledge_withholds_the_original_batch(self):
        self.plan(1);self.authorize('1.00');command=self.advance()
        knowledge=self.f.app.source.knowledge
        store=self.f.app.source.drafts.command_store()
        note=knowledge.command(dict(action='save',id=uuid4().hex,expected_version=0,operation_id=uuid4().hex,
            store_id=store,title='New product fact',kind='product_note',text='A newly reviewed product task.',source_url=''))
        knowledge.command(dict(action='review',id=note['id'],expected_version=1,operation_id=uuid4().hex,store_id=store))
        with self.assertRaises(TrialFailure):self.send(command,True)
        self.assertEqual(self.f.provider.calls,[])

    def test_lost_plan_and_authorization_acknowledgements_recover_the_originals(self):
        plan=self.command('plan',shortlist_id=self.shortlist,max_candidates=1)
        with patch.object(type(self.f.app),'read',side_effect=OSError('Authored lost plan acknowledgement')):
            with self.assertRaises(TrialFailure):self.send(plan)
        self.send(plan);self.assertEqual(len(self.view['analysis_batches']),1)
        selected=self.f.selection()
        auth=self.command('authorize',batch_id=self.batch()['id'],permission_reference='Authored original consent',max_total_usd='1.00',provider_selection_id=selected['selection_id'])
        with patch.object(type(self.f.app),'read',side_effect=OSError('Authored lost authorization acknowledgement')):
            with self.assertRaises(TrialFailure):self.send(auth,True)
        self.send(auth,True);self.assertEqual(self.batch()['state'],'authorized');self.assertEqual(self.f.provider.calls,[])
        with self.assertRaises(TrialFailure):self.send(auth|{'max_total_usd':'2.00'},True)


    def test_rejected_plan_identity_collision_cannot_erase_an_authorized_consent(self):
        self.plan(1);auth=self.authorize('1.00');batch=self.batch();command=self.advance()
        collision=self.command('plan',shortlist_id=self.shortlist,max_candidates=1)|{'operation_id':auth['operation_id']}
        with self.assertRaises(TrialFailure):self.send(collision)
        self.send(command,True)
        self.assertEqual(self.batch()['state'],'complete');self.assertEqual(len(self.f.provider.calls),1)


    def reject_source_substitution(self, *, replace_video):
        self.plan(1);auth=self.authorize('1.00');entry=self.batch()['entries'][0]
        other='demoEdit001' if entry['video_id']=='demoEdit002' else 'demoEdit002'
        command=self.command('attach_url',shortlist_id=self.shortlist,
            video_id=other if replace_video else entry['video_id'],
            permission_reference=auth['permission_reference'] if replace_video else 'Different source-use consent.',
            expires_at=self.batch()['expires_at'])|{'operation_id':entry['evidence_id']}
        self.f.app.scene(self.f.campaign,command)
        with self.assertRaises(TrialFailure):self.send(self.advance(entry),True)
        self.assertEqual(self.f.provider.calls,[])
        with closing(sqlite3.connect(self.f.path)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM planner_jobs WHERE run_id=?',(entry['run_id'],)).fetchone()[0],0)

    def test_ordinary_attachment_cannot_substitute_an_unapproved_url_for_a_batch_entry(self):
        self.reject_source_substitution(replace_video=True)

    def test_ordinary_attachment_cannot_substitute_the_approved_source_use_consent(self):
        self.reject_source_substitution(replace_video=False)

    def test_completed_child_acknowledgement_recovers_after_batch_expiry_without_new_effects(self):
        self.plan(1);self.authorize('1.00');command=self.advance();self.send(command,True)
        with patch('campaign_agent.bootstrap.intake.time',return_value=self.batch()['expires_at']+1):self.send(command,True)
        self.assertEqual(self.batch()['state'],'expired');self.assertEqual(self.batch()['population']['analyzed'],1)
        self.assertEqual(len(self.f.provider.calls),1)


    def test_authorization_rollback_discards_unreferenced_consent_before_and_after_cancel(self):
        self.plan(1);command=self.authorization_command('1.00')
        with patch.object(SQLiteDraftRepository,'append_snapshot',side_effect=OSError('Authored authorization rollback')):
            with self.assertRaises(TrialFailure):self.send(command,True)
        self.view=self.f.app.read(self.f.campaign)
        self.assertEqual(self.batch()['state'],'planned');self.assertNotIn('permission_id',self.batch())
        with self.assertRaises(LookupError):self.private_consent(command)
        self.send(self.command('cancel',batch_id=self.batch()['id']))
        with self.assertRaises(LookupError):self.private_consent(command)
        self.assertEqual(self.f.provider.calls,[])

    def test_authorization_commit_exception_preserves_committed_consent_and_original_recovery(self):
        from campaign_agent.adapters.sqlite_drafts import _DraftUnit
        self.plan(1);command=self.authorization_command('1.00');original=_DraftUnit.commit
        def committed_then_lost(unit):
            original(unit);raise OSError('Authored uncertain acknowledgement after native commit')
        with patch.object(_DraftUnit,'commit',committed_then_lost):
            with self.assertRaises(TrialFailure):self.send(command,True)
        self.view=self.f.app.read(self.f.campaign)
        self.assertEqual(self.batch()['state'],'authorized')
        self.assertEqual(self.batch()['permission_id'],command['operation_id'])
        self.assertEqual(self.private_consent(command),{'reference':command['permission_reference']})
        self.send(command,True);self.assertEqual(self.batch()['state'],'authorized');self.assertEqual(self.f.provider.calls,[])

    def test_unavailable_rollback_confirmation_preserves_consent_for_original_recovery(self):
        from campaign_agent.adapters.sqlite_drafts import SQLiteDraftStorage
        self.plan(1);command=self.authorization_command('1.00');failed=[False]
        original_read=SQLiteDraftStorage.read
        def fail_append(*args,**kwargs):
            failed[0]=True;raise OSError('Authored failed native authorization')
        def unavailable(storage):
            if failed[0]:raise OSError('Authored unavailable commit confirmation')
            return original_read(storage)
        with patch.object(SQLiteDraftRepository,'append_snapshot',fail_append),patch.object(SQLiteDraftStorage,'read',unavailable):
            with self.assertRaises(TrialFailure):self.send(command,True)
        self.view=self.f.app.read(self.f.campaign)
        self.assertEqual(self.batch()['state'],'planned');self.assertNotIn('permission_id',self.batch())
        self.assertEqual(self.private_consent(command),{'reference':command['permission_reference']})
        self.send(command,True);self.assertEqual(self.batch()['state'],'authorized');self.assertEqual(self.f.provider.calls,[])

    def test_rejected_consent_write_cannot_erase_the_existing_plan_manifest(self):
        self.plan(1);command=self.authorization_command('1.00')|{'operation_id':self.batch()['id']}
        with self.assertRaises(TrialFailure):self.send(command,True)
        self.assertEqual(self.private_consent(command)['contract'],'youtube-analysis-batch/v1')
        self.authorize('1.00');self.assertEqual(self.batch()['state'],'authorized');self.assertEqual(self.f.provider.calls,[])

    def test_rollback_cannot_erase_consent_referenced_by_another_saved_authorization(self):
        self.plan(1);original=self.authorize('1.00')
        self.send(self.command('cancel',batch_id=self.batch()['id']))
        self.plan(1);command=self.authorization_command('1.00')|{'operation_id':original['operation_id']}
        with patch.object(SQLiteDraftRepository,'append_snapshot',side_effect=OSError('Authored second authorization rollback')):
            with self.assertRaises(TrialFailure):self.send(command,True)
        self.view=self.f.app.read(self.f.campaign)
        self.assertEqual(self.batch()['state'],'planned');self.assertNotIn('permission_id',self.batch())
        self.assertEqual(self.private_consent(original),{'reference':original['permission_reference']})
        self.assertEqual(self.f.provider.calls,[])


class LiveSceneBatchTests(unittest.TestCase):
    def setUp(self):
        import test_agent_discovery as discovery_fixtures
        self.f=f=discovery_fixtures.AgentDiscoveryTests();f.setUp();self.addCleanup(f.doCleanups)
        self.c=f.c
        provider=self.c.provider
        original_row=deepcopy(provider.metadata.rows[0]);original_endpoint=deepcopy(provider.metadata.endpoint)
        provider.enable_video();video_endpoint=deepcopy(provider.metadata.endpoint)
        provider.metadata.rows.append(original_row)
        provider.metadata.endpoints=lambda credential,model:[video_endpoint if model=='google/gemini-3.7-flash' else original_endpoint]
        self.fixture,grant=f.live()
        # A separately qualified text conversation has a nonzero ceiling, even though the authored observed cost is zero.
        _,catalog=self.c.call('POST',f.prefix+'/openrouter/models',f.connection|dict(search='',cursor=None),**f.key)
        status,selected=self.c.call('POST',f.prefix+'/openrouter/select',f.connection|dict(operation_id=uuid4().hex,
            model_id='fixture/tool-model',catalogue_revision=catalog['catalogue_revision'],profile='planner',max_run_cost_usd='0.25'),**f.key)
        self.assertEqual(status,200,selected);f.selected=selected
        from campaign_agent.domain.fingerprints import package_fingerprint
        nonce=uuid4().hex;conversation=package_fingerprint('working-brief-conversation/v1:'+f.view['draft']['campaign_id']+':'+nonce)[:32]
        f.view=f.call(f.command(discovery=grant,conversation_id=conversation,conversation_nonce=nonce,after_message=0))
        self.prefix=f.prefix+'/analysis';self.view=f.view
        self.shortlist=f.shortlists(f.view)[0]['id']

    def command(self,action,**values):return dict(action=action,operation_id=uuid4().hex,store_id=self.view['store_id'],revision=self.view['draft']['revision'],**values)
    def send(self,command,status=200,credential=False):
        actual,result=self.c.call('POST',self.prefix,command,**(self.f.key if credential else {}))
        self.assertEqual(actual,status,result)
        if status==200:self.view=result
        return result
    def batch(self):return self.view['analysis_batches'][-1]
    def plan(self):self.send(self.command('plan',shortlist_id=self.shortlist,max_candidates=2))
    def selection(self):
        _,catalog=self.c.call('POST',self.f.prefix+'/openrouter/models',self.f.connection|dict(search='google/gemini-3.7-flash',cursor=None),**self.f.key)
        status,result=self.c.call('POST',self.f.prefix+'/openrouter/select',self.f.connection|dict(operation_id=uuid4().hex,
            model_id='google/gemini-3.7-flash',catalogue_revision=catalog['catalogue_revision'],profile='youtube_video',max_run_cost_usd='1.00'),**self.f.key)
        self.assertEqual(status,200,result);return result
    def authorize(self):
        selected=self.selection()
        self.send(self.command('authorize',batch_id=self.batch()['id'],permission_reference='Authored public API-set attestation.',
            max_total_usd='2.25',provider_selection_id=selected['selection_id']),credential=True)
    def advance(self,entry):
        return self.command('advance',batch_id=self.batch()['id'],entry_id=entry['evidence_id'])|{'operation_id':entry['run_id']}

    def test_discovery_ceiling_and_complete_live_population_survive_scan_and_receipt_recovery(self):
        from support.live_metadata import TITLE,DESCRIPTION,DISCOVERED,KEY
        self.plan();batch=self.batch();self.assertEqual(batch['required_total_usd'],'2.25')
        self.assertEqual(batch['planning_allowance_cents'],25)
        selected=self.selection()
        self.send(self.command('authorize',batch_id=batch['id'],permission_reference='Authored consent',max_total_usd='2.00',provider_selection_id=selected['selection_id']),status=400,credential=True)
        self.authorize();before=list(self.fixture.calls);first,second=self.batch()['entries']
        command=self.advance(first);self.send(command,credential=True);self.send(command,credential=True)
        self.send(self.advance(second),credential=True)
        self.assertEqual(self.fixture.calls,before);self.assertEqual(len(self.c.provider.calls),3)
        self.assertEqual(self.batch()['population']['analyzed'],2);self.assertEqual(self.batch()['required_total_cents'],225)
        with closing(sqlite3.connect(self.c.path)) as db:
            history='\n'.join(db.iterdump())
        for canary in (TITLE,DESCRIPTION.splitlines()[0],KEY):
            self.assertNotIn(canary,history);self.assertNotIn(canary,json.dumps(self.c.provider.calls))
        self.assertNotIn(DISCOVERED,history)
        self.assertTrue(any(DISCOVERED in json.dumps(call) for call in self.c.provider.calls)) # The authorized canonical URL is the video input.

    def test_forgotten_capture_denies_pending_batch_without_fallback_or_new_reads(self):
        self.plan();self.authorize();entry=self.batch()['entries'][0];before=(len(self.fixture.calls),len(self.c.provider.calls))
        status,result=self.c.call('POST',self.f.prefix+'/shortlist/forget',dict(operation_id=uuid4().hex,store_id=self.view['store_id']))
        self.assertEqual(status,200,result)
        self.send(self.advance(entry),status=404,credential=True)
        self.assertEqual((len(self.fixture.calls),len(self.c.provider.calls)),before)
