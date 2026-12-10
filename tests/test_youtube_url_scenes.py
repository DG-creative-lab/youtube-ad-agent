"""Public URL scan through real campaign commands and foreground accounting; no providers."""
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
import io
import json
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4
from urllib.error import URLError
from unittest.mock import patch

from campaign_agent.bootstrap.runtime import create_runtime, DEMO_MEDIA_DIR
from campaign_agent.bootstrap.intake import LocalCampaignIntake
from campaign_agent.domain.errors import PackageConflict
from campaign_agent.domain import youtube_scenes
from campaign_agent.application.youtube_video_policy import MODEL, select_video_endpoint
from campaign_agent.ports.inference import ProviderError
from scripts.evaluate_live_capability import PreviewDriver, TrialFailure
from tests.support.brief_provider import BriefProvider


class YoutubeURLTests(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(TemporaryDirectory()));self.path=self.root/'campaign.sqlite3'
        self.app=LocalCampaignIntake(create_runtime(self.path,media_dir=DEMO_MEDIA_DIR))
        self.view=self.app.create(dict(request='Generate and play narration for an 8 second clip.',
            operation_id=uuid4().hex,store_id=self.app.source.drafts.command_store()))
        self.campaign=self.view['draft']['campaign_id']
        self.view=self.app.shortlist(self.campaign,dict(request='Shortlist https://youtu.be/demoEdit001',**self.common()))
        self.shortlist=self.view['draft']['preparation_drafts'][-1]['id']
        self.provider=BriefProvider();self.provider.enable_video()
        self.driver=PreviewDriver(self.path,self.provider.metadata.keys[0],self.provider.metadata,self.provider.transport)
        self.prefix='/api/campaign/intake/'+self.campaign

    def common(self):return dict(operation_id=uuid4().hex,store_id=self.view['store_id'],revision=self.view['draft']['revision'])

    def source(self):
        command=dict(action='attach_url',shortlist_id=self.shortlist,video_id='demoEdit001',
            permission_reference='Authored public source-use attestation; no ownership asserted.',expires_at=None,**self.common())
        self.view=self.app.scene(self.campaign,command)
        return command['operation_id']

    def selection(self,max_run_cost_usd='1.00'):
        tab=uuid4().hex
        connection=self.driver.request(self.prefix+'/openrouter/connect',dict(operation_id=uuid4().hex,tab_id=tab))['connection_id']
        base=dict(connection_id=connection,tab_id=tab)
        catalog=self.driver.request(self.prefix+'/openrouter/models',dict(**base,search=MODEL,cursor=None))
        return self.driver.request(self.prefix+'/openrouter/select',dict(**base,operation_id=uuid4().hex,
            model_id=MODEL,catalogue_revision=catalog['catalogue_revision'],profile='youtube_video',max_run_cost_usd=max_run_cost_usd))

    def scan(self,source,selection):
        command=dict(request='Analyse this public video for the saved task.',scene_id=source,
            after_message=0,model=selection['model'],provider_selection_id=selection['selection_id'],**self.common())
        result=self.driver.request(self.prefix+'/run',command)
        self.view=result
        return command,result

    def test_url_to_scan_review_handoff_reopen_and_received_recovery(self):
        source=self.source();selection=self.selection();command,result=self.scan(source,selection)
        self.assertEqual(len(self.provider.calls),1)
        body=self.provider.calls[0];parts=body['messages'][1]['content']
        self.assertEqual(parts[1],{'type':'video_url','video_url':{'url':'https://www.youtube.com/watch?v=demoEdit001','processing':'static'}})
        self.assertEqual(body['provider']['only'],['google-ai-studio']);self.assertFalse(body['provider']['allow_fallbacks'])
        self.assertNotIn('Authored public source-use',str(body))
        rows=[a for a in result['draft']['preparation_drafts'] if a.get('kind')=='scene_assessment']
        self.assertEqual(len(rows),2);self.assertEqual(rows[0]['result']['start_ms'],4000)
        self.assertFalse(rows[0]['result']['semantic_boundary_verified'])
        recovered=self.driver.request(self.prefix+'/run',dict(run_id=command['operation_id'],store_id=result['store_id']))
        self.assertEqual(len(self.provider.calls),1)
        self.assertEqual(recovered['draft']['revision'],result['draft']['revision'])
        review=dict(action='review',assessment_id=rows[0]['id'],decision='select',previewed=True,claim_indices=[],**self.common())
        self.view=self.app.scene(self.campaign,review)
        self.view=self.app.scene(self.campaign,dict(action='export',review_id=review['operation_id'],**self.common()))
        handoff=self.view['draft']['preparation_drafts'][-1]['handoff']
        self.assertEqual(handoff['source_url'],'https://www.youtube.com/watch?v=demoEdit001')
        self.assertNotIn('media_sha256',handoff)
        self.assertEqual(handoff['approval'],'unapproved_production_brief')
        reopened=LocalCampaignIntake(create_runtime(self.path,media_dir=DEMO_MEDIA_DIR)).read(self.campaign)
        self.assertEqual(reopened['draft'],self.view['draft'])
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM inference_ledger').fetchone()[0],1)
            self.assertNotIn('Authored public source-use','\n'.join(db.iterdump()))
        self.assertFalse(list(self.app.scene_store.root.rglob('*.mp4')))
        self.view=self.app.scene(self.campaign,dict(action='forget',evidence_id=source,**self.common()))
        self.assertFalse(any(a.get('handoff') for a in self.view['draft']['preparation_drafts']))

    def test_source_membership_revision_and_direct_transcript_shortcut_are_rejected(self):
        with self.assertRaises(ValueError):
            self.app.scene(self.campaign,dict(action='attach_url',shortlist_id=self.shortlist,video_id='WRONG000001',permission_reference='Permitted',expires_at=None,**self.common()))
        source=self.source()
        with self.assertRaises(ValueError):self.app.scene(self.campaign,dict(action='assess',evidence_id=source,**self.common()))
        with self.assertRaises(PackageConflict):self.app.scene(self.campaign,dict(action='attach_url',shortlist_id=self.shortlist,video_id='demoEdit001',permission_reference='Permitted',expires_at=None,**(self.common()|{'revision':1})))
        self.assertEqual(self.provider.calls,[])

    def test_route_requires_ai_studio_bounded_prices_current_capability_and_no_fallback(self):
        endpoint=deepcopy(self.provider.metadata.endpoint)
        selected=select_video_endpoint(MODEL,[endpoint],100)
        self.assertEqual(selected['max_calls'],1)
        for changes in ({'tag':'google-vertex/global'},{'provider_name':'Google'},{'service_tier':'priority'},
                {'context_length':True},{'pricing':{'prompt':'0','completion':'0','unknown_video_fee':'1'}}):
            with self.subTest(changes=changes),self.assertRaises(ProviderError):
                select_video_endpoint(MODEL,[endpoint|changes],100)
        with self.assertRaises(ProviderError):select_video_endpoint(MODEL,[endpoint],3700,previous=selected)

    def test_current_endpoint_pricing_selects_and_reserves_without_discount_credit(self):
        source=self.source()
        # The existing quarter-dollar allowance cannot cover the full-context scan.
        with self.assertRaises(TrialFailure) as denied:self.selection('0.25')
        self.assertEqual(str(denied.exception),'budget_exhausted')
        self.assertEqual(self.provider.calls,[])
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM provider_selections').fetchone()[0],0)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM inference_ledger').fetchone()[0],0)
        selection=self.selection()
        self.assertEqual(selection['prices']['prompt'],'0.00000075')
        self.assertEqual(selection['prices']['input_cache_write'],'0.000000041666666667')
        self.assertEqual(Decimal(selection['prices']['discount']),Decimal('0.5'))
        command,_=self.scan(source,selection)
        with sqlite3.connect(self.path) as db:
            reserved=db.execute('SELECT reserved_nanos FROM inference_ledger WHERE run_id=?',(command['operation_id'],)).fetchone()[0]
        # ceil(1,048,064 * (0.00000075 + 0.000000041666666667)
        #      + 512 * 0.00000375), in nanodollars, with no discount credit.
        self.assertEqual(reserved,831637334)
        self.assertEqual(len(self.provider.calls),1)

    def test_precise_endpoint_rates_round_up_and_raw_price_drift_is_not_hidden(self):
        endpoint=deepcopy(self.provider.metadata.endpoint)
        legacy=endpoint|{'pricing':{'prompt':'0','completion':'0','discount':0}}
        selected=select_video_endpoint(MODEL,[legacy],100)
        self.assertEqual(selected['prices'],{'prompt':'0','completion':'0','discount':'0'})
        self.assertEqual(select_video_endpoint(MODEL,[legacy],100,previous=selected),selected)
        for raw in ('0.0000000416666666666667','0.000000041666666666666667',
                    '0.000000041666666667','0.0000000000000000001'):
            with self.subTest(raw=raw):
                endpoint['pricing']['input_cache_write']=raw
                selected=select_video_endpoint(MODEL,[endpoint],100)
                normalized=Decimal(selected['prices']['input_cache_write'])
                self.assertGreaterEqual(normalized,Decimal(raw))
                self.assertLess(normalized-Decimal(raw),Decimal('0.000000000000000001'))
        endpoint['pricing']['input_cache_write']='0.0000000416666666666667'
        selected=select_video_endpoint(MODEL,[endpoint],100)
        endpoint['pricing']['input_cache_write']='0.000000041666666666666667'
        # Both round to the same ceiling; the exact endpoint fingerprint still changes.
        with self.assertRaises(ProviderError):select_video_endpoint(MODEL,[endpoint],100,previous=selected)

    def test_invalid_endpoint_rates_remain_unqualified(self):
        endpoint=deepcopy(self.provider.metadata.endpoint)
        for key,value in (('discount',True),('discount',-0.5),('discount',1.5),('discount',float('nan')),
                          ('discount',float('inf')),('prompt',0.00000075),('input_cache_write','-0.1'),
                          ('input_cache_write','NaN'),('input_cache_write','1e-7'),
                          ('input_cache_write','0.'+'1'*65)):
            with self.subTest(key=key,value=value),self.assertRaises(ProviderError):
                select_video_endpoint(MODEL,[endpoint|{'pricing':endpoint['pricing']|{key:value}}],100)

    def test_intervals_no_match_unknown_and_invalid_model_prose(self):
        source=youtube_scenes.source('demoEdit001',200000,'Permitted public source.',None,0)
        row=dict(task_fit='match',interruption='proposed_break',currency='unknown',reason='task_demonstrated',start_ms=4000,end_ms=16000)
        for bad in (row|{'start_ms':True},row|{'end_ms':300000},row|{'end_ms':35001},row|{'quotation':'source prose'}):
            with self.assertRaises(ValueError):youtube_scenes.scan(dict(status='proposed',scenes=[bad]),source)
        with self.assertRaises(ValueError):youtube_scenes.scan(dict(status='proposed',scenes=[row,row]),source)
        for status in ('no_match','insufficient_evidence'):
            self.assertFalse(youtube_scenes.results(dict(status=status,scenes=[]),source)[0]['selectable'])

    def test_only_one_scan_operation_per_reference_and_chat_unchanged(self):
        source=self.source();selection=self.selection();self.scan(source,selection)
        with self.assertRaises(TrialFailure):self.scan(source,selection)
        self.assertEqual(len(self.provider.calls),1)
        self.assertEqual(len(self.app.read(self.campaign)['conversations']),1)  # Dedicated scans do not retarget chat.

    def test_price_drift_fails_before_dispatch(self):
        source=self.source();selection=self.selection()
        self.provider.metadata.endpoint['pricing']['prompt']='0.001'
        try:self.scan(source,selection)
        except TrialFailure:pass
        self.assertEqual(self.provider.calls,[])
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM inference_ledger').fetchone()[0],0)

    def test_expired_connection_fails_before_dispatch(self):
        source=self.source();selection=self.selection()
        with sqlite3.connect(self.path) as db:
            db.execute('UPDATE provider_connections SET expires_at=0 WHERE id=?',(selection['connection_id'],))
        with self.assertRaises(TrialFailure):self.scan(source,selection)
        self.assertEqual(self.provider.calls,[])

    def test_source_expiry_during_route_preflight_prevents_paid_dispatch(self):
        clock=[1000000000]
        with patch('campaign_agent.bootstrap.intake.time',lambda:clock[0]):
            command=dict(action='attach_url',shortlist_id=self.shortlist,video_id='demoEdit001',
                permission_reference='Permitted until this fixed deadline.',expires_at=clock[0]+1,**self.common())
            self.view=self.app.scene(self.campaign,command);selection=self.selection()
            original=self.provider.metadata.models
            def expire(*args,**kwargs):
                result=original(*args,**kwargs);clock[0]+=2;return result
            self.provider.metadata.models=expire
            try:self.scan(command['operation_id'],selection)
            except TrialFailure:pass
        self.assertEqual(self.provider.calls,[])
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM inference_ledger WHERE state!='released_unsent'").fetchone()[0],0)

    def test_lost_provider_reply_keeps_unknown_reservation_and_does_not_retry(self):
        source=self.source();selection=self.selection();calls=[]
        def lost(*args,**kwargs):calls.append(1);raise URLError('Authored lost response')
        self.driver.transport=lost
        command=dict(request='Analyse this public video.',scene_id=source,after_message=0,
            model=selection['model'],provider_selection_id=selection['selection_id'],**self.common())
        try:self.driver.request(self.prefix+'/run',command)
        except TrialFailure:pass
        for _ in range(2):
            try:self.driver.request(self.prefix+'/run',dict(run_id=command['operation_id'],store_id=self.view['store_id']))
            except TrialFailure:pass
        self.assertEqual(len(calls),1)
        with sqlite3.connect(self.path) as db:
            row=db.execute('SELECT state,actual_nanos,receipt FROM inference_ledger').fetchone()
        self.assertIsNotNone(row);self.assertIsNone(row[1]);self.assertIsNone(row[2])

    def test_wrong_provider_and_source_prose_never_commit_a_scene(self):
        source=self.source();selection=self.selection();original=self.provider.transport
        def wrong(request,**kwargs):
            data=json.loads(original(request,**kwargs).read());data['provider']='Google Vertex'
            data['choices'][0]['message']['content']='PRIVATE_VIDEO_TRANSCRIPT'
            return io.BytesIO(json.dumps(data).encode())
        self.driver.transport=wrong
        try:self.scan(source,selection)
        except TrialFailure:pass
        self.assertFalse(any(a.get('kind')=='scene_assessment' for a in self.app.read(self.campaign)['draft']['preparation_drafts']))
        with sqlite3.connect(self.path) as db:
            self.assertNotIn('PRIVATE_VIDEO_TRANSCRIPT','\n'.join(db.iterdump()))
            self.assertEqual(db.execute('SELECT COUNT(*) FROM inference_ledger WHERE actual_nanos IS NOT NULL').fetchone()[0],1)

    def test_withdrawal_during_response_blocks_late_commit_and_handoff(self):
        source=self.source();selection=self.selection();original=self.provider.transport
        def withdrawn(request,**kwargs):
            result=original(request,**kwargs)
            self.app.scene(self.campaign,dict(action='forget',evidence_id=source,**self.common()))
            return result
        self.driver.transport=withdrawn
        try:self.scan(source,selection)
        except TrialFailure:pass
        latest=self.app.read(self.campaign)
        self.assertFalse(any(a.get('kind')=='scene_assessment' for a in latest['draft']['preparation_drafts']))
        self.assertEqual(len(self.provider.calls),1)
        self.assertFalse(list(self.app.scene_store.root.rglob('*.mp4')))
