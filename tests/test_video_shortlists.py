"""Metadata uncertainty, source permission and native shortlist commit/replay boundaries."""
from copy import deepcopy
from contextlib import closing
import io
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from time import time, monotonic
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from campaign_agent.adapters.authored_video_metadata import AuthoredVideoMetadata, CHANNEL, VIDEOS
from campaign_agent.adapters.video_metadata import MemoryMetadataCache, YouTubeMetadata
from campaign_agent.application.shortlists import CampaignShortlists
from campaign_agent.application.video_discovery import DiscoveryLimits, VideoDiscovery
from campaign_agent.bootstrap.intake import LocalCampaignIntake
from campaign_agent.bootstrap.runtime import create_runtime, DEMO_MEDIA_DIR
from campaign_agent.domain.errors import PackageConflict
from campaign_agent.domain.video_sources import source_reference
from campaign_agent.ports.video_metadata import MetadataUnavailable

REQUEST = 'Shortlist these sources: https://youtu.be/demoEdit001 @authored-editing https://youtube.com/watch?v=missing0001'
TASK = 'Let viewers generate and play voice narration for a video clip.'


class VideoDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000.
        self.metadata = AuthoredVideoMetadata()
        self.fetch = Mock(wraps=self.metadata.fetch)
        self.metadata.fetch = self.fetch
        self.cache = MemoryMetadataCache()
        self.discovery = VideoDiscovery(self.metadata, self.cache, clock=lambda:self.now, timer=monotonic)

    def test_explicit_resolution_uploads_duplicates_baseline_and_omissions(self):
        result = self.discovery.collect(REQUEST+' https://youtube.com/shorts/demoEdit001', TASK, 'scope-a')
        self.assertEqual([x['video_id'] for x in result['candidates']], ['demoEdit001','demoEdit002'])
        self.assertEqual(result['coverage'], 'partial')
        self.assertIn('unavailable_missing_private_deleted_or_inaccessible', {x['status'] for x in result['excluded']})
        self.assertIn('no_description_overlap', {x['status'] for x in result['excluded']})
        self.assertEqual(result['usage'], {'requests':4,'quota_units':4,'cache_hits':0,'pages':2})
        self.assertEqual(result['candidates'][0]['chapter_hints'][1]['time'], '0:32')
        self.assertEqual(result['candidates'][0]['chapter_hints'][1]['verification'], 'unverified description hint')
        self.assertEqual(result['candidates'][0]['source'], 'authored_fixture')
        self.assertEqual(len(result['candidates'][0]['discovered_from']), 2)

    def test_urls_abstain_without_following_redirects_or_guessing_custom_channels(self):
        for value, expected in [('https://youtu.be/demoEdit001?t=4', {'kind':'video','id':'demoEdit001'}),
            ('https://www.youtube.com/shorts/demoEdit001', {'kind':'video','id':'demoEdit001'}),
            ('https://youtube.com/channel/'+CHANNEL, {'kind':'channel','id':CHANNEL}),
            ('https://youtube.com/@authored-editing/videos', {'kind':'handle','id':'@authored-editing'})]:
            self.assertEqual(source_reference(value),expected)
        for value in ['https://youtube.com.evil.test/watch?v=demoEdit001','https://evil.test/@authored-editing',
                      'https://user@youtube.com/watch?v=demoEdit001','https://youtube.com:444/watch?v=demoEdit001']:
            self.assertEqual(source_reference(value)['kind'],'unsupported')
        for value in ['https://youtube.com/c/Editing','https://youtube.com/user/Editing']:
            self.assertEqual(source_reference(value)['kind'],'unresolved_channel')
        result=self.discovery.collect('Shortlist https://youtube.com/c/Editing https://evil.test/video',TASK,'a')
        self.assertEqual(result['candidates'],[])
        self.fetch.assert_not_called()
        with self.assertRaises(ValueError): self.discovery.collect('Shortlist without explicit sources',TASK,'a')

    def test_cache_is_fresh_bounded_partitioned_by_scope_and_source(self):
        first=self.discovery.collect(REQUEST,TASK,'a')
        second=self.discovery.collect(REQUEST,TASK,'a')
        self.assertEqual(first['candidates'],second['candidates'])
        self.assertEqual(second['usage']['requests'],0)
        self.assertEqual(second['usage']['cache_hits'],4)
        self.discovery.collect(REQUEST,TASK,'b')
        self.assertEqual(self.fetch.call_count,8)
        self.now+=3601
        expired=self.discovery.collect(REQUEST,TASK,'a')
        self.assertEqual(expired['usage']['cache_hits'],0)
        self.assertEqual(expired['candidates'][0]['fetched_at'],4601)
        self.metadata.source_kind='youtube_api'
        api=self.discovery.collect(REQUEST,TASK,'a')
        self.assertEqual(api['usage']['cache_hits'],0)
        self.assertTrue(all(x['ranking']=='not_evaluated_source_policy' and x['fit'] is None and not x['chapter_hints'] for x in api['candidates']))
        self.assertIn('demoBake001',{x['video_id'] for x in api['candidates']})

    def test_page_result_quota_and_time_limits_preserve_partial_coverage(self):
        for limits, status in [(DiscoveryLimits(pages_per_channel=1),'page_limit'),
                               (DiscoveryLimits(videos=1),'result_limit'),
                               (DiscoveryLimits(requests=1),'quota_limit')]:
            self.cache=MemoryMetadataCache()
            self.discovery.cache=self.cache
            result=self.discovery.collect(REQUEST,TASK,'a',limits=limits)
            self.assertEqual(result['coverage'],'partial')
            self.assertIn(status,{x['status'] for x in result['excluded']})
            self.assertLessEqual(result['usage']['quota_units'],limits.requests)
            self.assertLessEqual(len(result['candidates']),limits.videos)
        self.discovery.timer=Mock(side_effect=[0,11,11])
        result=self.discovery.collect('Shortlist @authored-editing',TASK,'a')
        self.assertEqual(result['usage']['requests'],0)
        self.assertEqual(result['excluded'][0]['status'],'time_limit')

    def test_quota_denial_empty_missing_and_malformed_remain_distinct(self):
        for code in ['quota_exhausted','access_denied','unavailable']:
            self.fetch.reset_mock()
            self.fetch.side_effect=MetadataUnavailable(code)
            result=self.discovery.collect('Shortlist @first-channel @second-channel https://youtu.be/demoEdit001',TASK,code)
            self.assertIn(code,{x['status'] for x in result['excluded']})
            if code!='unavailable': self.assertEqual(self.fetch.call_count,1)
        self.fetch.side_effect=lambda resource, parameters, **kwargs: (
            AuthoredVideoMetadata().fetch(resource,parameters,**kwargs) if resource=='channels' else {'items':[]})
        result=self.discovery.collect('Shortlist @authored-editing',TASK,'empty')
        self.assertEqual(result['excluded'],[{'reference':'@authored-editing','status':'empty_channel'}])
        self.assertEqual(result['coverage'],'complete_for_bounded_inputs')
        self.fetch.side_effect=lambda *args,**kwargs: {'items':[{'id':[]}]}
        malformed=self.discovery.collect('Shortlist https://youtu.be/demoEdit001',TASK,'malformed')
        self.assertIn('invalid_response',{x['status'] for x in malformed['excluded']})

    def test_repeating_page_tokens_and_private_metadata_are_not_a_complete_result(self):
        original=AuthoredVideoMetadata().fetch
        def repeat(resource,parameters,**kw):
            value=original(resource,parameters,**kw)
            if resource=='playlistItems': value['nextPageToken']='repeat'
            return value
        self.fetch.side_effect=repeat
        result=self.discovery.collect('Shortlist @authored-editing',TASK,'cycle')
        self.assertIn('pagination_cycle',{x['status'] for x in result['excluded']})
        raw=deepcopy(VIDEOS['demoEdit001']);raw['status']['privacyStatus']='private'
        self.fetch.side_effect=lambda *args,**kwargs:{'items':[raw]}
        private=self.discovery.collect('Shortlist https://youtu.be/demoEdit001',TASK,'private')
        self.assertEqual(private['candidates'],[])
        self.assertEqual(private['excluded'][0]['status'],'private')

    def test_official_adapter_uses_fixed_resources_batched_ids_header_key_and_sanitized_errors(self):
        def respond(request,**kwargs):
            url=urlsplit(request.full_url)
            parameters={k:v[0] for k,v in parse_qs(url.query).items()}
            value=AuthoredVideoMetadata().fetch(url.path.rsplit('/',1)[1],parameters,timeout=kwargs['timeout'])
            return io.BytesIO(json.dumps(value).encode())
        transport=Mock(side_effect=respond)
        adapter=YouTubeMetadata('authored-key',transport=transport)
        discovery=VideoDiscovery(adapter,MemoryMetadataCache(),clock=time,timer=monotonic)
        result=discovery.collect(REQUEST,TASK,'api')
        self.assertEqual(result['usage']['requests'],4)
        self.assertTrue(all(row['fit'] is None for row in result['candidates']))
        queries=[parse_qs(urlsplit(call.args[0].full_url).query) for call in transport.call_args_list]
        self.assertEqual(queries[0]['forHandle'],['@authored-editing'])
        self.assertEqual(queries[2]['pageToken'],['second'])
        request=transport.call_args.args[0]
        self.assertEqual(urlsplit(request.full_url).netloc,'www.googleapis.com')
        self.assertEqual(set(parse_qs(urlsplit(request.full_url).query)['id'][0].split(',')),{'demoEdit001','demoEdit002','demoBake001','missing0001'})
        self.assertNotIn('authored-key',request.full_url)
        self.assertEqual(request.get_header('X-goog-api-key'),'authored-key')
        def fail(*args,**kwargs):
            raise HTTPError('https://example.test/?secret=authored-key',403,'private provider body',{},
                io.BytesIO(b'{"error":{"errors":[{"reason":"quotaExceeded"}]}}'))
        adapter._transport=fail
        with self.assertRaisesRegex(MetadataUnavailable,'^quota_exhausted$'):
            adapter.fetch('videos',{'id':'demoEdit001','part':'snippet'},timeout=1)
        with self.assertRaises(ValueError): adapter.fetch('https://evil.test',{},timeout=1)


class NativeShortlistTests(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(TemporaryDirectory()))
        self.path=self.root/'shortlists.sqlite3'
        self.runtime=create_runtime(self.path,media_dir=DEMO_MEDIA_DIR)
        self.intake=LocalCampaignIntake(self.runtime)
        self.view=self.intake.create({'request':TASK,'operation_id':uuid4().hex,'store_id':self.runtime.drafts.command_store()})
        self.campaign=self.view['draft']['campaign_id']
        self.scoped,_=self.intake.runtime(self.campaign)
        self.discovery=self.intake.video_discovery
        self.fetch=Mock(wraps=self.discovery.metadata.fetch)
        self.discovery.metadata.fetch=self.fetch
        self.command={'request':REQUEST,'operation_id':uuid4().hex,'revision':self.view['draft']['revision'],'store_id':self.view['store_id']}
        self.sources=set()
        self.service=CampaignShortlists(self.scoped.drafts,self.discovery,lambda:self.sources)

    def test_save_restart_replay_correction_and_handoff_preparation_preserve_history(self):
        artifact=self.service.command(self.command)
        saved=self.intake.read(self.campaign)
        self.assertEqual(saved['draft']['revision'],self.view['draft']['revision']+1)
        self.assertEqual(saved['conversation'],self.view['conversation'])
        self.assertEqual(self.service.command(self.command),artifact)
        self.assertEqual(self.fetch.call_count,4)
        reopened=LocalCampaignIntake(create_runtime(self.path,media_dir=DEMO_MEDIA_DIR)).read(self.campaign)
        self.assertEqual(saved,reopened)
        prepared=self.intake.message(self.campaign,{'request':'Prepare those drafts again.','operation_id':uuid4().hex,
            'revision':saved['draft']['revision'],'after_message':saved['conversation']['latest_message'],'store_id':saved['store_id']})
        self.assertEqual(next(x for x in prepared['draft']['preparation_drafts'] if x['id']==artifact['id'])['status'],'current')
        changed=self.intake.message(self.campaign,{'request':'Change the clip to 6 seconds.','operation_id':uuid4().hex,
            'revision':prepared['draft']['revision'],'after_message':prepared['conversation']['latest_message'],'store_id':prepared['store_id']})
        self.assertEqual(next(x for x in changed['draft']['preparation_drafts'] if x['id']==artifact['id'])['status'],'stale')
        self.assertIn('Sourced video shortlist',changed['run']['result']['stale_drafts'])
        self.assertEqual(self.intake.read(self.campaign)['draft']['preparation_drafts'][1]['result'],artifact['result'])
        self.assertEqual(self.scoped.drafts.read(self.view['draft']['revision']),self.view['draft'])

    def test_wrong_store_stale_revision_and_operation_substitution_reject_before_lookup(self):
        other=self.intake.create({'request':TASK,'operation_id':uuid4().hex,'store_id':self.runtime.drafts.command_store()})
        for command in [self.command|{'store_id':other['store_id']},self.command|{'revision':1}]:
            with self.assertRaises(PackageConflict):self.service.command(command)
        self.fetch.assert_not_called()
        self.service.command(self.command)
        before=self.fetch.call_count
        with self.assertRaises(PackageConflict):self.service.command(self.command|{'request':REQUEST+' changed'})
        self.assertEqual(self.fetch.call_count,before)

    def test_live_source_is_rejected_before_dispatch_and_no_api_text_can_enter_native_history(self):
        self.discovery.metadata.source_kind='youtube_api'
        with self.assertRaises(PermissionError):self.service.command(self.command)
        self.fetch.assert_not_called()
        self.assertEqual(self.intake.read(self.campaign)['draft'],self.view['draft'])

    def test_late_draft_or_source_revocation_rolls_back_without_an_artifact(self):
        original=self.scoped.drafts.require
        draft_checks=[]
        def require(capability):
            if capability=='youtube:campaign.draft':
                draft_checks.append(capability)
                if len(draft_checks)==4:raise PermissionError('revoked at final commit')
            original(capability)
        with patch.object(self.scoped.drafts,'require',side_effect=require):
            with self.assertRaises(PermissionError):self.service.command(self.command)
        self.assertEqual(self.intake.read(self.campaign)['draft'],self.view['draft'])
        self.fetch.reset_mock()
        self.sources={('changed-source',2)}
        with self.assertRaises(PackageConflict):self.service.command(self.command)
        self.fetch.assert_not_called()
        self.assertEqual(self.intake.read(self.campaign)['draft'],self.view['draft'])

    def test_concurrent_revision_or_source_change_during_collection_cannot_commit(self):
        original=self.discovery.collect
        def change(*args,**kwargs):
            result=original(*args,**kwargs)
            self.sources={('late-source',3)}
            return result
        with patch.object(self.discovery,'collect',side_effect=change):
            with self.assertRaises(PackageConflict):self.service.command(self.command)
        self.assertEqual(self.intake.read(self.campaign)['draft'],self.view['draft'])

    def test_brief_correction_during_collection_cannot_be_overwritten(self):
        original=self.discovery.collect
        def change(*args,**kwargs):
            result=original(*args,**kwargs)
            self.intake.message(self.campaign,{'request':'Change to 6 seconds.','operation_id':uuid4().hex,
                'revision':self.view['draft']['revision'],'after_message':self.view['conversation']['latest_message'],'store_id':self.view['store_id']})
            return result
        with patch.object(self.discovery,'collect',side_effect=change):
            with self.assertRaises(PackageConflict):self.service.command(self.command)
        saved=self.intake.read(self.campaign)['draft']
        self.assertEqual(saved['brief']['constraints']['clip_seconds'],6)
        self.assertFalse(any(x.get('kind')=='video_shortlist' for x in saved['preparation_drafts']))

    def test_expired_metadata_is_projected_as_stale_without_rewriting_history(self):
        artifact=self.service.command(self.command)
        self.discovery.clock=lambda:artifact['result']['metadata_expires_at']+1
        view=self.intake.read(self.campaign)
        projected=view['draft']['preparation_drafts'][-1]
        self.assertEqual(projected['metadata_freshness'],'stale')
        self.assertEqual(projected['result']['candidates'][0]['freshness'],'stale')
        self.assertEqual(self.scoped.drafts.read()['preparation_drafts'][-1],artifact)
        self.assertEqual(self.service.command(self.command),artifact)
        self.assertEqual(self.fetch.call_count,4)

    def test_append_failure_leaves_no_partial_receipt_and_retry_saves_once(self):
        from campaign_agent.adapters.sqlite_drafts import SQLiteDraftRepository
        with patch.object(SQLiteDraftRepository,'append_snapshot',side_effect=RuntimeError('authored interruption')):
            with self.assertRaises(RuntimeError):self.service.command(self.command)
        self.assertEqual(self.intake.read(self.campaign)['draft'],self.view['draft'])
        self.service.command(self.command)
        self.assertEqual(self.fetch.call_count,4)  # Retry uses the same scoped fresh metadata cache.
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM campaign_revisions WHERE campaign_id=?',(self.campaign,)).fetchone()[0],3)
