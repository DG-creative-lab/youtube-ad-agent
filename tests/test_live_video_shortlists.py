"""Real native/metadata boundaries with authored transport and private temporary ledgers."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Event
from time import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from campaign_agent.bootstrap.runtime import create_runtime, DEMO_MEDIA_DIR
from campaign_agent.bootstrap.intake import LocalCampaignIntake
from campaign_agent.adapters.live_metadata import BoundMetadataLookup
from campaign_agent.adapters.metadata_access import SQLiteMetadataLedger
from campaign_agent.application.shortlists import CampaignShortlists
from campaign_agent.domain.errors import PackageConflict
from campaign_agent.ports.live_metadata import MetadataAccessError
from support.live_metadata import LiveMetadataFixture, KEY, TITLE, DESCRIPTION, DISCOVERED, REQUEST


class LiveShortlistTests(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(TemporaryDirectory()))
        self.path=self.root/'native.sqlite3'
        self.runtime=create_runtime(self.path,media_dir=DEMO_MEDIA_DIR)
        self.intake=LocalCampaignIntake(self.runtime)
        self.view=self.intake.create({'request':'Generate and play narration for an 8 second clip.',
            'operation_id':uuid4().hex,'store_id':self.runtime.drafts.command_store()})
        self.campaign=self.view['draft']['campaign_id']
        self.now=[time()]
        self.fixture=LiveMetadataFixture(self.root,self.runtime.drafts,[self.campaign],lambda:self.now[0])
        self.source=self.fixture.source()
        self.addCleanup(lambda:self.source.close())
        self.intake.live_metadata=self.source

    def command(self, view=None, **changes):
        view=view or self.intake.read(self.campaign)
        return {'request':REQUEST,'operation_id':uuid4().hex,'revision':view['draft']['revision'],'store_id':view['store_id'],
            'source':'youtube_api','metadata_authorization':self.source.capability(self.campaign)['authorization'],'refresh':False}|changes

    def reservations(self):
        with closing(sqlite3.connect(self.fixture.ledger_path)) as db:
            return db.execute('SELECT COUNT(*) FROM metadata_reservations').fetchone()[0]

    def prepare(self, command=None):
        return self.intake.shortlist(self.campaign,command or self.command())

    def test_real_configured_path_saves_only_references_reloads_and_replays_without_lookup(self):
        command=self.command()
        saved=self.prepare(command)
        artifact=saved['draft']['preparation_drafts'][-1]
        self.assertEqual(artifact['availability'],'available')
        self.assertEqual(len(artifact['result']['candidates']),2)
        self.assertTrue(all(x['fit'] is None and x['chapter_hints']==[] for x in artifact['result']['candidates']))
        self.assertEqual(artifact['result']['usage']['quota_units'],3)
        self.assertEqual(len(self.fixture.calls),3)
        self.assertEqual(saved['conversation'],self.view['conversation'])
        self.assertEqual(self.prepare(command),saved)
        self.assertEqual(self.intake.read(self.campaign),saved)
        self.assertEqual(self.reservations(),3)
        for path in [self.path,self.fixture.ledger_path]:
            data=path.read_bytes()
            for canary in [TITLE,DESCRIPTION.splitlines()[0],DISCOVERED,KEY]:
                self.assertNotIn(canary.encode(),data)
        scoped,_=self.intake.runtime(self.campaign)
        stored=scoped.drafts.read()['preparation_drafts'][-1]
        self.assertEqual(stored['result']['schema'],'video-shortlist-reference/v1')
        self.assertNotIn('candidates',stored['result'])

    def test_refresh_bypasses_query_cache_and_preserves_older_reference(self):
        first=self.prepare()
        self.fixture.title='API_REFRESHED_TITLE'
        refreshed=self.prepare(self.command(first,refresh=True))
        self.assertEqual(len(self.fixture.calls),6)
        self.assertEqual(refreshed['draft']['preparation_drafts'][-1]['result']['candidates'][0]['title'],'API_REFRESHED_TITLE')
        self.assertEqual(refreshed['draft']['preparation_drafts'][-2]['result']['candidates'][0]['title'],TITLE)
        self.assertEqual(refreshed['draft']['preparation_drafts'][-2]['status'],'superseded')
        self.assertEqual(self.reservations(),6)

    def test_expiry_and_restart_report_unavailable_without_query_or_history_rewrite(self):
        saved=self.prepare()
        scoped,_=self.intake.runtime(self.campaign)
        native=scoped.drafts.read()
        self.now[0]+=3601
        expired=self.intake.read(self.campaign)
        self.assertEqual(expired['draft']['preparation_drafts'][-1]['availability'],'expired')
        self.assertNotIn('candidates',expired['draft']['preparation_drafts'][-1]['result'])
        self.source.close();self.source=self.fixture.source();self.intake.live_metadata=self.source
        restarted=self.intake.read(self.campaign)
        self.assertEqual(restarted['draft']['preparation_drafts'][-1]['availability'],'unavailable')
        self.assertEqual(len(self.fixture.calls),3)
        self.assertEqual(scoped.drafts.read(),native)

    def test_received_result_survives_native_failure_without_another_api_call(self):
        command=self.command()
        with patch('campaign_agent.adapters.sqlite_drafts.SQLiteDraftRepository.append_snapshot',side_effect=RuntimeError('authored interruption')):
            with self.assertRaises(RuntimeError):self.prepare(command)
        self.assertEqual(self.intake.read(self.campaign)['draft'],self.view['draft'])
        self.assertEqual(len(self.fixture.calls),3)
        recovered=self.prepare(command)
        self.assertEqual(recovered['draft']['preparation_drafts'][-1]['availability'],'available')
        self.assertEqual(len(self.fixture.calls),3)
        self.assertEqual(self.reservations(),3)

    def test_unknown_lookup_after_process_restart_never_redispatches(self):
        command=self.command()
        with patch.object(BoundMetadataLookup,'receive',side_effect=RuntimeError('interrupted before receipt')):
            with self.assertRaises(RuntimeError):self.prepare(command)
        self.source.close();self.source=self.fixture.source();self.intake.live_metadata=self.source
        with self.assertRaisesRegex(MetadataAccessError,'recovery_unavailable'):self.prepare(command)
        self.assertEqual(len(self.fixture.calls),3)
        self.assertEqual(self.reservations(),3)
        self.assertEqual(self.intake.read(self.campaign)['draft'],self.view['draft'])

    def test_forget_fences_old_capture_and_replay_preserves_later_metadata(self):
        first=self.prepare()
        forget={'operation_id':uuid4().hex,'store_id':first['store_id']}
        deleted=self.intake.forget_metadata(self.campaign,forget)
        self.assertEqual(deleted['draft']['preparation_drafts'][-1]['availability'],'deleted')
        self.assertFalse(self.source.runtime.cache.rows)
        later=self.prepare(self.command(deleted))
        self.assertEqual(len(self.fixture.calls),6)
        replay=self.intake.forget_metadata(self.campaign,forget)
        self.assertEqual(replay['draft']['preparation_drafts'][-1]['availability'],'available')
        self.assertEqual(replay['draft']['preparation_drafts'][-2]['availability'],'deleted')
        self.assertEqual(replay['draft']['revision'],later['draft']['revision'])

    def test_forget_while_response_is_in_flight_prevents_cache_and_native_publication(self):
        command=self.command()
        def forget(resource):
            if resource=='videos':
                self.intake.forget_metadata(self.campaign,{'operation_id':uuid4().hex,'store_id':command['store_id']})
        self.fixture.hook=forget
        with self.assertRaisesRegex(MetadataAccessError,'metadata_forgotten'):self.prepare(command)
        self.assertEqual(self.intake.read(self.campaign)['draft'],self.view['draft'])
        self.assertFalse(self.source.runtime.cache.rows)
        self.assertFalse(self.source.runtime.slots)

    def test_quota_is_shared_across_restarts_and_denial_is_partial_not_a_complete_shortlist(self):
        self.fixture.config['max_units_24h']=1;self.fixture.write()
        self.source.close();self.source=self.fixture.source();self.intake.live_metadata=self.source
        result=self.prepare()
        artifact=result['draft']['preparation_drafts'][-1]
        self.assertEqual(len(self.fixture.calls),1)
        self.assertEqual(artifact['result']['usage']['quota_units'],1)
        self.assertEqual(artifact['result']['coverage'],'partial')
        self.assertIn('quota_exhausted',{x['status'] for x in artifact['result']['excluded']})
        self.source.close();self.source=self.fixture.source();self.intake.live_metadata=self.source
        later=self.prepare(self.command(result,refresh=True))
        self.assertEqual(later['draft']['preparation_drafts'][-1]['result']['usage']['quota_units'],0)
        self.assertEqual(len(self.fixture.calls),1)
        self.assertEqual(self.reservations(),1)

    def test_wrong_store_campaign_configuration_expiry_rotation_and_google_key_are_denied_before_dispatch(self):
        other=self.intake.create({'request':'Generate a line.','operation_id':uuid4().hex,'store_id':self.runtime.drafts.command_store()})
        with self.assertRaises(PackageConflict):self.prepare(self.command(store_id=other['store_id']))
        with self.assertRaisesRegex(MetadataAccessError,'authorization_changed'):self.prepare(self.command(metadata_authorization='f'*64))
        wrong=self.command(other)
        with self.assertRaisesRegex(MetadataAccessError,'campaign_not_authorized'):self.intake.shortlist(other['draft']['campaign_id'],wrong)
        with self.assertRaises(ValueError):self.prepare(self.command(request='Shortlist '+KEY))
        self.fixture.key_path.write_text(json.dumps({'key':'AIza'+'b'*35}))
        with self.assertRaisesRegex(MetadataAccessError,'authorization_changed'):self.prepare(self.command())
        self.assertEqual(self.fixture.calls,[])
        self.assertEqual(self.reservations(),0)

    def test_missing_or_replaced_ledger_fails_closed_instead_of_resetting_allowance(self):
        old=self.fixture.ledger_path.with_suffix('.old')
        self.fixture.ledger_path.rename(old)
        with self.assertRaisesRegex(MetadataAccessError,'quota_unavailable'):self.prepare(self.command())
        self.assertFalse(self.fixture.ledger_path.exists())
        SQLiteMetadataLedger.initialize(self.fixture.ledger_path,uuid4().hex)
        with self.assertRaisesRegex(MetadataAccessError,'quota_unavailable'):self.prepare(self.command())
        self.assertEqual(self.fixture.calls,[])

    def test_parallel_copies_of_one_operation_dispatch_once(self):
        command=self.command()
        entered,release=Event(),Event()
        def wait(resource):
            if resource=='channels':entered.set();release.wait(5)
        self.fixture.hook=wait
        with ThreadPoolExecutor(max_workers=2) as pool:
            first=pool.submit(self.prepare,command)
            self.assertTrue(entered.wait(5))
            try:
                with self.assertRaisesRegex(MetadataAccessError,'operation_running'):self.prepare(command)
            finally:release.set()
            saved=first.result(10)
        self.assertEqual(self.prepare(command),saved)
        self.assertEqual(len(self.fixture.calls),3)
        self.assertEqual(self.reservations(),3)

    def test_shared_quota_reservation_is_atomic_for_distinct_operations(self):
        ledger=self.source.runtime.ledger
        captures=[ledger.admit(self.view['store_id'],uuid4().hex,uuid4().hex,self.source.runtime.access.reference,self.now[0])[0] for _ in range(8)]
        def reserve(capture):
            try:
                ledger.reserve(capture,'authored-api-project',1,12,self.now[0]);return True
            except MetadataAccessError as error:
                self.assertEqual(error.code,'quota_exhausted');return False
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(reserve,captures)),1)
        self.assertEqual(self.reservations(),1)

    def test_authority_or_configuration_change_during_response_prevents_publication(self):
        scoped,_=self.intake.runtime(self.campaign)
        service=CampaignShortlists(scoped.drafts,self.intake.video_discovery,lambda:set(),live=self.source)
        denied=[False]
        original=scoped.drafts.require
        def require(capability):
            if denied[0] and capability=='youtube:campaign.draft':raise PermissionError('revoked')
            original(capability)
        self.fixture.hook=lambda resource:denied.__setitem__(0,True) if resource=='videos' else None
        command=self.command()
        with patch.object(scoped.drafts,'require',side_effect=require):
            with self.assertRaises(PermissionError):service.command(command)
        self.assertEqual(self.intake.read(self.campaign)['draft'],self.view['draft'])
        self.assertEqual(self.reservations(),3)
        self.fixture.hook=lambda resource:self.fixture.config_path.unlink() if resource=='videos' else None
        with self.assertRaisesRegex(MetadataAccessError,'configuration_unavailable'):
            self.prepare(self.command(refresh=True))
        self.source.runtime.maintain()
        self.assertFalse(self.source.runtime.slots)
        self.assertFalse(self.source.runtime.cache.rows)

    def test_configuration_expiry_and_changed_source_store_reject_before_dispatch(self):
        command=self.command()
        self.now[0]+=7201
        with self.assertRaisesRegex(MetadataAccessError,'authorization_expired'):self.prepare(command)
        self.now[0]-=7201
        other=create_runtime(self.root/'other.sqlite3',media_dir=DEMO_MEDIA_DIR)
        with patch.object(self.runtime.drafts,'command_store',return_value=other.drafts.command_store()):
            with self.assertRaisesRegex(MetadataAccessError,'authorization_changed'):self.prepare(command)
        self.assertEqual(self.fixture.calls,[])

    def test_committed_native_reference_recovers_after_phase_acknowledgement_failure(self):
        command=self.command()
        with patch.object(BoundMetadataLookup,'committed',side_effect=MetadataAccessError('quota_unavailable')):
            with self.assertRaises(MetadataAccessError):self.prepare(command)
        native=self.intake.read(self.campaign)
        self.assertEqual(native['draft']['revision'],self.view['draft']['revision']+1)
        self.assertEqual(self.prepare(command),native)
        self.assertEqual(len(self.fixture.calls),3)

    def test_echoed_server_key_is_not_cached_persisted_or_returned(self):
        self.fixture.title=KEY
        saved=self.prepare()
        self.assertNotIn(KEY,json.dumps(saved))
        self.assertNotIn(KEY,json.dumps([row.value for row in self.source.runtime.cache.rows.values()]))
        self.assertEqual(saved['draft']['preparation_drafts'][-1]['result']['candidates'],[])
        self.assertNotIn(KEY.encode(),self.path.read_bytes())

    def test_forget_conflict_preserves_later_capture_and_unavailable_ledger_still_clears_memory(self):
        first=self.prepare()
        forget={'operation_id':uuid4().hex,'store_id':first['store_id']}
        self.intake.forget_metadata(self.campaign,forget)
        later=self.prepare()
        with self.assertRaisesRegex(MetadataAccessError,'operation_conflict'):
            self.source.runtime.forget(first['store_id'],forget['operation_id'],'changed')
        self.assertEqual(self.intake.read(self.campaign),later)
        self.fixture.ledger_path.rename(self.fixture.ledger_path.with_suffix('.unavailable'))
        with self.assertRaisesRegex(MetadataAccessError,'quota_unavailable'):
            self.intake.forget_metadata(self.campaign,{'operation_id':uuid4().hex,'store_id':first['store_id']})
        self.assertFalse(self.source.runtime.slots)
        self.assertFalse(self.source.runtime.cache.rows)

    def test_periodic_maintenance_purges_expired_captures_and_raw_query_cache(self):
        self.prepare()
        self.assertTrue(self.source.runtime.cache.rows)
        self.now[0]+=3601
        self.source.runtime.maintain()
        self.assertFalse(self.source.runtime.slots)
        self.assertFalse(self.source.runtime.cache.rows)
        self.assertEqual(len(self.fixture.calls),3)

    def test_material_correction_during_lookup_prevents_late_native_commit(self):
        command=self.command()
        def correct(resource):
            if resource=='videos':
                self.intake.message(self.campaign,{'request':'Change the clip to 6 seconds.',
                    'operation_id':uuid4().hex,'revision':self.view['draft']['revision'],
                    'after_message':self.view['conversation']['latest_message'],'store_id':self.view['store_id']})
        self.fixture.hook=correct
        with self.assertRaises(PackageConflict):self.prepare(command)
        current=self.intake.read(self.campaign)
        self.assertEqual(current['draft']['brief']['constraints']['clip_seconds'],6)
        self.assertFalse(any(x.get('kind')=='video_shortlist' for x in current['draft']['preparation_drafts']))


class LiveShortlistHttpTests(unittest.TestCase):
    def setUp(self):
        from scripts.placement_review import build_handler
        LiveShortlistTests.setUp(self)
        self.clock=self.now
        self.handler=build_handler(False,self.path,operator_token='authored',media_dir=DEMO_MEDIA_DIR,
            initialize=False,register_catalogs=False,youtube_metadata_config=self.fixture.config_path,
            youtube_metadata_transport=self.fixture.transport,youtube_metadata_clock=lambda:self.now[0],youtube_metadata_maintenance=False)
        self.addCleanup(self.handler.close_metadata)
        self.target='/api/campaign/intake/'+self.campaign

    def call(self,*args,**kwargs):
        from test_campaign_intake import CampaignIntakeHttpTests
        return CampaignIntakeHttpTests.call(self,*args,**kwargs)

    command=LiveShortlistTests.command

    def test_real_http_binding_origin_credentials_replay_and_forget(self):
        command=self.command()
        for headers in ({'Origin':'https://foreign.example'},{'X-Local-Operator':'wrong'},{'X-OpenRouter-Key':'authored-key'}):
            self.assertEqual(self.call('POST',self.target+'/shortlist',command,**headers)[0],403)
        self.assertEqual(self.fixture.calls,[])
        status,saved=self.call('POST',self.target+'/shortlist',command)
        self.assertEqual(status,200,saved)
        self.assertEqual(saved['draft']['preparation_drafts'][-1]['availability'],'available')
        self.assertEqual(self.call('POST',self.target+'/shortlist',command)[1],saved)
        self.assertEqual(self.call('GET',self.target)[1],saved)
        self.assertEqual(len(self.fixture.calls),3)
        forget={'operation_id':uuid4().hex,'store_id':self.view['store_id']}
        self.assertEqual(self.call('POST',self.target+'/shortlist/forget',forget,**{'X-OpenRouter-Key':'authored-key'})[0],403)
        self.assertEqual(self.call('POST',self.target+'/shortlist/forget',forget|{'store_id':'wrong'})[0],409)
        status,deleted=self.call('POST',self.target+'/shortlist/forget',forget)
        self.assertEqual(status,200,deleted)
        self.assertEqual(deleted['draft']['preparation_drafts'][-1]['availability'],'deleted')
        self.assertEqual(self.call('POST',self.target+'/shortlist/forget',forget)[1],deleted)
        self.assertEqual(len(self.fixture.calls),3)

    def test_expired_binding_returns_sanitized_error_without_fallback_or_query(self):
        command=self.command()
        self.now[0]+=7201
        status,error=self.call('POST',self.target+'/shortlist',command)
        self.assertEqual(status,503,error)
        self.assertEqual(error['code'],'authorization_expired')
        self.assertNotIn(str(self.root),json.dumps(error))
        self.assertNotIn(KEY,json.dumps(error))
        self.assertEqual(self.fixture.calls,[])
        self.assertEqual(self.call('GET',self.target)[1]['draft'],self.view['draft'])
