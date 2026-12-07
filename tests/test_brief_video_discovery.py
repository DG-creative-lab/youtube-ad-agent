"""Brief-led discovery through real native commands, scoped quota and authored Google wire."""
from copy import deepcopy
from contextlib import closing
import json
import sqlite3
import unittest
from uuid import uuid4

import test_live_video_shortlists as native
from support.live_metadata import TITLE, DESCRIPTION, DISCOVERED, KEY
from campaign_agent.domain.discovery_plans import plan, explicit_scope
from campaign_agent.ports.live_metadata import MetadataAccessError
from campaign_agent.adapters.metadata_access import SQLiteMetadataLedger


class BriefVideoDiscoveryTests(unittest.TestCase):
    def setUp(self):
        native.LiveShortlistTests.setUp(self)
        self.fixture.config.update(schema='youtube-metadata-access/v2',max_searches_24h=2,max_units_24h=8)
        self.fixture.write();self.source.close();self.source=self.fixture.source();self.intake.live_metadata=self.source

    def command(self, **changes):
        return native.LiveShortlistTests.command(self,request='Find videos for this brief.',
            discovery=dict(query=None,country=None,language=None),**changes)

    def test_saved_brief_discovers_without_seed_links_replays_and_never_persists_api_data(self):
        command=self.command()
        saved=self.intake.shortlist(self.campaign,command)
        artifact=saved['draft']['preparation_drafts'][-1]
        self.assertEqual([x[0] for x in self.fixture.calls],['search','videos'])
        self.assertIn('narration',self.fixture.calls[0][1]['q'])
        self.assertEqual(artifact['result']['candidates'][0]['video_id'],DISCOVERED)
        self.assertIsNone(artifact['result']['candidates'][0]['fit'])
        self.assertEqual(artifact['discovery_plan']['query_source'],'brief_task_baseline')
        self.assertEqual(self.intake.shortlist(self.campaign,command),saved)
        self.assertEqual(self.intake.read(self.campaign),saved)
        self.assertEqual(len(self.fixture.calls),2)
        for canary in [TITLE,DESCRIPTION.splitlines()[0],KEY,DISCOVERED]:self.assertNotIn(canary.encode(),self.path.read_bytes())
        self.source.close();self.source=self.fixture.source();self.intake.live_metadata=self.source
        reopened=self.intake.read(self.campaign)['draft']['preparation_drafts'][-1]
        self.assertEqual(reopened['availability'],'unavailable')
        self.assertEqual(reopened['discovery_plan'],artifact['discovery_plan'])
        self.assertEqual(len(self.fixture.calls),2)

    def test_country_language_constraints_survive_other_corrections_and_drive_exact_search_parameters(self):
        first=self.intake.message(self.campaign,dict(request='Country: UK; language: English',operation_id=uuid4().hex,
            revision=self.view['draft']['revision'],after_message=self.view['conversation']['latest_message'],store_id=self.view['store_id']))
        current=self.intake.message(self.campaign,dict(request='Change the clip to 6 seconds.',operation_id=uuid4().hex,
            revision=first['draft']['revision'],after_message=first['conversation']['latest_message'],store_id=first['store_id']))
        self.assertEqual(current['draft']['brief']['constraints']['discovery'],dict(country='GB',language='en'))
        saved=self.intake.shortlist(self.campaign,self.command())
        self.assertEqual(self.fixture.calls[0][1]['regionCode'],'GB')
        self.assertEqual(self.fixture.calls[0][1]['relevanceLanguage'],'en')
        self.assertEqual(saved['draft']['preparation_drafts'][-1]['discovery_plan']['country'],'GB')

    def test_explicit_query_override_and_scope_do_not_turn_into_a_viewer_identity_claim(self):
        command=self.command();command['request']='Find videos: narration timing tutorial; Country: DE; Language: de'
        saved=self.intake.shortlist(self.campaign,command)
        query=saved['draft']['preparation_drafts'][-1]['discovery_plan']
        self.assertEqual(query['query'],'narration timing tutorial')
        self.assertEqual(query['query_source'],'explicit_request')
        self.assertEqual(self.fixture.calls[0][1]['regionCode'],'DE')
        self.assertIn('Neither establishes viewer',query['caveat'])

    def test_v1_configuration_denies_search_before_admission_or_dispatch(self):
        self.fixture.config['schema']='youtube-metadata-access/v1';del self.fixture.config['max_searches_24h'];self.fixture.write()
        self.source.close();self.source=self.fixture.source();self.intake.live_metadata=self.source
        with self.assertRaisesRegex(MetadataAccessError,'search_not_authorized'):self.intake.shortlist(self.campaign,self.command())
        self.assertEqual(self.fixture.calls,[])
        with closing(sqlite3.connect(self.fixture.ledger_path)) as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM metadata_operations').fetchone()[0],0)

    def test_search_bucket_is_separate_durable_and_conservative_on_denial(self):
        first=self.intake.shortlist(self.campaign,self.command())
        self.intake.shortlist(self.campaign,self.command(refresh=True))
        self.assertEqual(len(self.fixture.calls),4)
        self.source.close();self.source=self.fixture.source();self.intake.live_metadata=self.source
        exhausted=self.intake.shortlist(self.campaign,self.command(refresh=True))['draft']['preparation_drafts'][-1]
        self.assertEqual(exhausted['result']['coverage'],'partial')
        self.assertEqual(exhausted['result']['candidates'],[])
        self.assertEqual(len(self.fixture.calls),4)
        self.assertEqual(self.source.capability(self.campaign)['remaining_searches'],0)
        self.assertEqual(self.source.capability(self.campaign)['remaining_units'],4)

    def test_explicit_ledger_upgrade_preserves_old_reservations_and_identity(self):
        with closing(sqlite3.connect(self.fixture.ledger_path)) as db,db:
            db.execute('ALTER TABLE metadata_reservations DROP COLUMN bucket')
            db.execute('INSERT INTO metadata_reservations VALUES(?,?,?,?)',('authored-api-project','old-scope','old-op',self.now[0]))
        with self.assertRaisesRegex(MetadataAccessError,'quota_unavailable'):self.intake.shortlist(self.campaign,self.command())
        self.assertEqual(self.fixture.calls,[])
        SQLiteMetadataLedger.initialize(self.fixture.ledger_path,self.fixture.config['ledger_identity'])
        with closing(sqlite3.connect(self.fixture.ledger_path)) as db:
            self.assertEqual(db.execute('SELECT bucket FROM metadata_reservations').fetchall(),[('metadata',)])
        saved=self.intake.shortlist(self.campaign,self.command())
        self.assertEqual(saved['draft']['preparation_drafts'][-1]['availability'],'available')
        self.assertEqual(self.source.capability(self.campaign)['remaining_units'],5)

    def test_query_credentials_unknown_options_and_ambiguous_scope_reject_before_dispatch(self):
        for options in [dict(query=KEY,country=None,language=None),dict(query=None,country='somewhere',language=None),
            dict(query=None,country=None,language=None,hidden='value')]:
            command=self.command();command['discovery']=options
            with self.assertRaises(ValueError):self.intake.shortlist(self.campaign,command)
            self.assertEqual(self.fixture.calls,[])

    def test_search_empty_and_oversized_results_preserve_distinct_evidence_states(self):
        original=self.fixture.transport
        import io
        from urllib.parse import urlsplit
        for size in (0,11):
            self.source.close()
            def transport(request,**kwargs):
                if urlsplit(request.full_url).path.endswith('/search'):
                    self.fixture.calls.append(('search',{}))
                    return io.BytesIO(json.dumps({'items':[{'id':{'videoId':DISCOVERED}}]*size}).encode())
                return original(request,**kwargs)
            self.fixture.transport=transport
            self.source=self.fixture.source();self.intake.live_metadata=self.source
            saved=self.intake.shortlist(self.campaign,self.command(refresh=True))['draft']['preparation_drafts'][-1]['result']
            self.assertEqual(saved['candidates'],[])
            self.assertEqual(saved['coverage'],'partial' if size else 'complete_for_bounded_inputs')
            self.assertIn('invalid_response' if size else 'no_search_results',{x['status'] for x in saved['excluded']})

    def test_failed_search_reservation_survives_restart_and_is_not_refunded(self):
        self.fixture.hook=lambda resource: (_ for _ in ()).throw(OSError('authored failure')) if resource=='search' else None
        failed=self.intake.shortlist(self.campaign,self.command())['draft']['preparation_drafts'][-1]
        self.assertEqual(failed['result']['coverage'],'partial')
        self.assertEqual(failed['result']['usage']['quota_units'],1)
        self.source.close();self.source=self.fixture.source();self.intake.live_metadata=self.source
        self.assertEqual(self.source.capability(self.campaign)['remaining_searches'],1)
        self.assertEqual(self.source.capability(self.campaign)['remaining_units'],7)

    def test_separate_search_reservation_is_atomic_across_distinct_operations(self):
        from concurrent.futures import ThreadPoolExecutor
        ledger=self.source.runtime.ledger
        captures=[ledger.admit(self.view['store_id'],uuid4().hex,uuid4().hex,self.source.runtime.access.reference,self.now[0])[0] for _ in range(6)]
        def reserve(capture):
            try:
                ledger.reserve(capture,'authored-api-project',8,4,self.now[0],bucket='search',search_total=1)
                return True
            except MetadataAccessError as error:
                self.assertEqual(error.code,'quota_exhausted');return False
        with ThreadPoolExecutor(max_workers=6) as pool:self.assertEqual(sum(pool.map(reserve,captures)),1)
