"""Real native transactions, authority, fake provider effects and complete evidence."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from dataclasses import replace
import itertools
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier, Event
import unittest
from unittest.mock import patch

from campaign_agent.access import LOCAL_CONTEXT, LOCAL_OPERATOR, BrandScope, Operator, WorkspaceContext
from campaign_agent.bootstrap.runtime import create_runtime, provision_workspace
from campaign_agent.bootstrap.task_measurement import create_task_measurement
from campaign_agent.adapters.fake_task_measurement import FakeDemoTaskProvider, WavDemoVerifier
from campaign_agent.domain.task_measurement import DAY_MS, WINDOW_MS, GRACE_MS, LIMITS, MeasurementError
from campaign_agent.creatives import EXAMPLES
from campaign_agent.ports.storage_errors import StorageError, StorageClosed


CATALOG=[{'video_id':'SAMPLE00001','description':'Video editing tutorial','source':'synthetic'},
         {'video_id':'SAMPLE00002','description':'Audiobook production tutorial','source':'synthetic'}]


class Decisions:
    def __init__(self): self.denied=set()
    def decide(self, request): return 'deny' if request.capability in self.denied else 'allow'


def dump(path):
    with closing(sqlite3.connect(path)) as db: return tuple(db.iterdump())


class TrustedTaskTests(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(TemporaryDirectory()))
        self.path,self.media=self.root/'native.sqlite',self.root/'media';self.media.mkdir()
        for e in EXAMPLES:
            for name in {e.preview,*(t[2] for t in e.takes)}:
                (self.media/name).write_bytes(('Authored media '+name).encode())
        self.access=Decisions();self.now=[36000000];self.keys=itertools.count()
        self.runtime=create_runtime(self.path,media_dir=self.media,access=self.access)
        self.catalog=self.runtime.planner.catalogs.register('Authored task candidates',CATALOG)
        self.provider=FakeDemoTaskProvider(lambda:self.now[0],self.root/'fake-provider')
        self.app=self.make_app()

    def key(self): return 'authored-'+str(next(self.keys))
    def make_app(self, **kwargs):
        return create_task_measurement(self.runtime,self.path,clock=lambda:self.now[0],
                                       provider=self.provider,**kwargs)
    def link(self, app=None):
        return (app or self.app).create_link({'request_id':self.key(),'catalog_id':self.catalog,
            'expected_revision':1,'video_id':'SAMPLE00001','creative_version':EXAMPLES[0].creative_ref})
    def arrive(self, link, arrival=None, app=None):
        return (app or self.app).arrive({'request_id':self.key(),'link_id':link['id'],
                                       'arrival_id':arrival or self.key()})
    def request(self, assignment, text='Unique authored task input', app=None):
        return (app or self.app).request_sample({'request_id':self.key(),'assignment_id':assignment['id'],'text':text})
    def mature(self): self.now[0]=self.now[0]//DAY_MS*DAY_MS+DAY_MS+WINDOW_MS+GRACE_MS
    def snapshot(self, link, previous=None):
        return self.app.snapshot({'request_id':self.key(),'link_id':link['id'],
            'day_start_ms':link['created_at_ms']//DAY_MS*DAY_MS,'supersedes':previous})
    def assert_code(self, code, callback):
        with self.assertRaises(MeasurementError) as error: callback()
        self.assertEqual(error.exception.code,code)
    def count(self, table):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute('SELECT COUNT(*) FROM task_measurement_'+table).fetchone()[0]

    def test_verified_output_lineage_complete_snapshot_and_read_only_reopen(self):
        before_native=self.runtime.drafts.read();link=self.link();a=self.arrive(link)
        job=self.request(a)
        self.assertEqual(job['execution_status'],'succeeded')
        self.assertEqual(job['assignment_id'],a['id'])
        self.assertEqual(job['binding'],link['binding'])
        self.assertEqual(job['observations'][0]['output'],WavDemoVerifier().verify(self.provider.wav()))
        self.assertNotIn('Unique authored task input','\n'.join(dump(self.path)))
        self.arrive(link);self.mature();snapshot=self.snapshot(link)
        self.assertEqual(snapshot['counts'],{'S':1,'F':1,'U':0,'N':2})
        self.assertEqual(snapshot['rehearsal_rate'],.5)
        self.assertEqual(snapshot['participant_support'],0)
        self.assertIsNone(snapshot['posterior_update'])
        self.assertEqual(before_native,self.runtime.drafts.read())
        before=dump(self.path);readonly=self.make_app(read_only=True)
        self.assertEqual(readonly.read('snapshot',snapshot['id']),snapshot)
        self.assertEqual(before,dump(self.path))

    def test_arrival_and_job_semantic_dedup_across_request_keys_and_conflicts(self):
        link=self.link();a=self.arrive(link,'same-arrival')
        self.assertEqual(self.arrive(link,'same-arrival'),a)
        first=self.request(a);again=self.request(a)
        self.assertEqual(first,again);self.assertEqual(len(self.provider.calls),1)
        self.assert_code('measurement_job_conflict',lambda:self.request(a,'Different task input'))
        self.assertEqual(self.count('assignments'),1);self.assertEqual(self.count('jobs'),1)
        c={'request_id':'same-request','link_id':link['id'],'arrival_id':'first'}
        self.app.arrive(c)
        self.assert_code('measurement_request_conflict',lambda:self.app.arrive(c|{'arrival_id':'second'}))

    def test_unknown_recovery_and_explicit_immutable_snapshot_correction(self):
        link=self.link();success,lost,no_request=[self.arrive(link) for _ in range(3)]
        self.request(success)
        submit=self.provider.submit
        def timeout(job,text): submit(job,text);raise TimeoutError('Authored lost acknowledgement')
        with patch.object(self.provider,'submit',side_effect=timeout): unknown=self.request(lost)
        self.assertEqual(unknown['execution_status'],'unknown')
        self.mature();initial=self.snapshot(link)
        self.assertEqual(initial['counts'],{'S':1,'F':1,'U':1,'N':3})
        self.assertIsNone(initial['rehearsal_rate']);self.assertEqual(initial['missing_outcome_bounds'],[1/3,2/3])
        calls=len(self.provider.calls);resolved=self.app.reconcile(unknown['id'])
        self.assertEqual(resolved['execution_status'],'succeeded');self.assertEqual(len(self.provider.calls),calls)
        self.assert_code('measurement_snapshot_correction_required',lambda:self.snapshot(link))
        corrected=self.snapshot(link,initial['id'])
        self.assertEqual(corrected['counts'],{'S':2,'F':1,'U':0,'N':3})
        self.assertEqual(self.app.read('snapshot',initial['id']),initial)
        self.assert_code('measurement_correction_has_no_new_evidence',lambda:self.snapshot(link,corrected['id']))

    def test_full_cell_day_manifest_across_links_and_authorized_actors(self):
        link=self.link();other=self.link();a=self.arrive(link);b=self.arrive(other)
        self.request(a)
        op=Operator('other-operator',LOCAL_OPERATOR.grants)
        runtime=create_runtime(self.path,op,media_dir=self.media,access=self.access,initialize=False)
        app=create_task_measurement(runtime,self.path,clock=lambda:self.now[0],provider=self.provider)
        third=self.link(app);self.assertEqual(third['binding'],link['binding'])
        self.arrive(third,app=app);self.mature()
        snapshot=self.snapshot(link)
        self.assertEqual(snapshot['counts'],{'S':1,'F':2,'U':0,'N':3})

    def test_late_ingestion_before_first_snapshot_needs_explicit_correction(self):
        link=self.link();a=self.arrive(link);submit=self.provider.submit
        def timeout(job,text): submit(job,text);raise TimeoutError()
        with patch.object(self.provider,'submit',side_effect=timeout):job=self.request(a)
        self.now[0]+=WINDOW_MS+GRACE_MS+1;self.app.reconcile(job['id'])
        self.mature();initial=self.snapshot(link)
        self.assertEqual(initial['counts'],{'S':0,'F':0,'U':1,'N':1})
        corrected=self.snapshot(link,initial['id'])
        self.assertEqual(corrected['counts'],{'S':1,'F':0,'U':0,'N':1})

    def test_server_request_occurrence_and_full_day_maturity_windows(self):
        link=self.link();a=self.arrive(link)
        self.assert_code('measurement_day_not_mature',lambda:self.snapshot(link))
        self.now[0]+=WINDOW_MS+1
        self.assert_code('measurement_request_window_closed',lambda:self.request(a))
        self.assertEqual(len(self.provider.calls),0);self.assertEqual(self.count('jobs'),0)
        self.mature();snapshot=self.snapshot(link)
        self.assertEqual(snapshot['counts'],{'S':0,'F':1,'U':0,'N':1})

    def test_playable_output_with_late_occurrence_is_known_non_success(self):
        link=self.link();a=self.arrive(link);submit=self.provider.submit
        def late(job,text): self.now[0]+=WINDOW_MS+1;return submit(job,text)
        with patch.object(self.provider,'submit',side_effect=late):self.request(a)
        self.mature();initial=self.snapshot(link)
        self.assertEqual(initial['counts'],{'S':0,'F':1,'U':0,'N':1})

    def test_unverified_output_stays_unknown_and_observation_can_resolve(self):
        link=self.link();a=self.arrive(link);submit=self.provider.submit
        def malformed(job,text): return submit(job,text)|{'content':b'not playable'}
        with patch.object(self.provider,'submit',side_effect=malformed):job=self.request(a)
        self.assertEqual(job['execution_status'],'unknown')
        self.assertEqual(self.app.reconcile(job['id'])['execution_status'],'succeeded')
        self.assertEqual(len(self.provider.calls),1)
        verifier=WavDemoVerifier()
        for content in (b'',b'x'*1000001,self.provider.wav()[:-1],None):
            with self.subTest(size=len(content) if content else 0),self.assertRaises(ValueError):verifier.verify(content)

    def test_provider_failure_is_known_negative_and_empty_manifest_has_no_rate(self):
        link=self.link();a=self.arrive(link)
        def failed(job,text):
            return {'job_id':job['id'],'receipt_id':'authored-failure','status':'failed',
                    'occurred_at_ms':self.now[0],'content':None}
        with patch.object(self.provider,'submit',side_effect=failed):self.request(a)
        self.mature();snapshot=self.snapshot(link)
        self.assertEqual(snapshot['counts'],{'S':0,'F':1,'U':0,'N':1})
        other_day=link['created_at_ms']//DAY_MS*DAY_MS+DAY_MS
        self.now[0]=other_day+DAY_MS+WINDOW_MS+GRACE_MS
        empty=self.app.snapshot({'request_id':self.key(),'link_id':link['id'],'day_start_ms':other_day,'supersedes':None})
        self.assertEqual(empty['counts']['N'],0);self.assertIsNone(empty['rehearsal_rate'])
        self.assertIsNone(empty['missing_outcome_bounds'])

    def test_revocation_expiry_and_source_media_changes_fence_new_work(self):
        link=self.link();a=self.arrive(link)
        rev=self.app.revoke_link({'request_id':self.key(),'link_id':link['id']})
        self.now[0]+=1
        self.assertEqual(self.app.revoke_link({'request_id':self.key(),'link_id':link['id']}),rev)
        self.assert_code('measurement_link_unavailable',lambda:self.arrive(link))
        self.assert_code('measurement_link_unavailable',lambda:self.request(a))
        current=self.link();(self.media/EXAMPLES[0].preview).write_bytes(b'changed authored asset')
        self.assert_code('measurement_sources_changed',lambda:self.arrive(current))
        fresh=self.link();self.now[0]=fresh['expires_at_ms']
        self.assert_code('measurement_link_unavailable',lambda:self.arrive(fresh))
        self.assertEqual(self.provider.calls,[])

    def test_campaign_revision_change_fences_dispatch(self):
        link=self.link();a=self.arrive(link)
        self.runtime.drafts.save({'campaign_id':self.runtime.drafts.campaign_id,'revision':1,
            'placements':[{'id':'SAMPLE00001','title':'Video editing tutorial','creative':'video-editing','source':'synthetic'}]})
        with self.assertRaises(ValueError):self.request(a)
        self.assertEqual(self.provider.calls,[])

    def test_revocation_between_reservation_and_dispatch_never_submits_or_retries(self):
        link=self.link();a=self.arrive(link);before=self.app._before_dispatch
        def revoke(job_id):
            self.app.revoke_link({'request_id':self.key(),'link_id':link['id']})
            return before(job_id)
        with patch.object(self.app,'_before_dispatch',side_effect=revoke),self.assertRaises(MeasurementError):self.request(a)
        self.assertEqual(self.provider.calls,[])
        reserved=self.request(a)
        self.assertEqual(reserved['execution_status'],'reserved')
        self.assert_code('measurement_dispatch_unrecorded',lambda:self.app.reconcile(reserved['id']))

    def test_authority_denial_and_readonly_recovery_precede_provider_contact(self):
        link=self.link();a=self.arrive(link);job=self.request(a)
        self.access.denied.add('youtube:review.write');before=dump(self.path)
        with self.assertRaises(PermissionError):self.app.reconcile(job['id'])
        self.assertEqual(self.provider.reads,[]);self.assertEqual(dump(self.path),before)
        with self.assertRaises(PermissionError):self.request(self.arrive(link))
        self.access.denied.clear();readonly=self.make_app(read_only=True)
        with self.assertRaises(StorageError):readonly.reconcile(job['id'])
        self.assertEqual(self.provider.reads,[])

    def test_authority_loss_after_effect_recovers_receipt_without_resubmission(self):
        link=self.link();a=self.arrive(link);submit=self.provider.submit
        def lost(job,text):
            result=submit(job,text);self.access.denied.add('youtube:review.write');return result
        with patch.object(self.provider,'submit',side_effect=lost),self.assertRaises(PermissionError):self.request(a)
        self.access.denied.clear()
        with self.app.storage.read() as records:job=records.assignment_job(a['id'])
        self.assertEqual(self.app.read('job',job['id'])['execution_status'],'unknown')
        self.assertEqual(self.app.reconcile(job['id'])['execution_status'],'succeeded')
        self.assertEqual(len(self.provider.calls),1)

    def test_authority_loss_during_final_check_rolls_back_all_rows(self):
        ranking=self.app.source.ranking
        def deny(*args):
            result=ranking(*args);self.access.denied.add('youtube:campaign.draft');return result
        before=dump(self.path)
        with patch.object(self.app.source,'ranking',side_effect=deny),self.assertRaises(PermissionError):self.link()
        self.assertEqual(dump(self.path),before)

    def test_concurrent_requests_admit_one_job_and_one_submission(self):
        link=self.link();a=self.arrive(link)
        barrier=Barrier(2)
        def request(key):
            app=self.make_app();barrier.wait()
            return app.request_sample({'request_id':key,'assignment_id':a['id'],'text':'Same concurrent task'})
        with ThreadPoolExecutor(2) as pool: results=list(pool.map(request,['one','two']))
        self.assertEqual(results[0]['id'],results[1]['id'])
        self.assertEqual(len(self.provider.calls),1);self.assertEqual(self.count('jobs'),1)
        self.assertEqual(self.count('dispatches'),1)

    def test_clock_floor_and_snapshot_cutoff_prevent_backdated_work(self):
        link=self.link();self.arrive(link);self.mature();snapshot=self.snapshot(link)
        self.now[0]=link['created_at_ms']+1
        self.assert_code('measurement_clock_regressed',lambda:self.arrive(link))
        self.assertEqual(self.app.read('snapshot',snapshot['id']),snapshot)
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('DROP TRIGGER task_clock_monotonic')
            db.execute('UPDATE task_measurement_clocks SET at_ms=0')
        self.assert_code('measurement_clock_regressed',lambda:self.arrive(link))

    def test_next_day_arrival_does_not_change_previous_manifest(self):
        link=self.link();self.arrive(link);self.mature();first=self.snapshot(link)
        self.arrive(link)
        self.assert_code('measurement_correction_has_no_new_evidence',lambda:self.snapshot(link,first['id']))
        self.assertEqual(self.app.read('snapshot',first['id'])['counts']['N'],1)

    def test_capacity_reserves_initial_and_resolution_slots_before_effects(self):
        limits=LIMITS|{'result':2};app=self.make_app(limits=limits)
        link=self.link(app);a,b=self.arrive(link,app=app),self.arrive(link,app=app)
        def unknown(job,text):raise TimeoutError()
        with patch.object(self.provider,'submit',side_effect=unknown):job=self.request(a,app=app)
        self.assertEqual(job['execution_status'],'unknown')
        self.assert_code('measurement_capacity_exhausted',lambda:self.request(b,app=app))
        self.assertEqual(self.count('jobs'),1)
        self.provider.results[job['id']]={'job_id':job['id'],'receipt_id':'resolved-capacity',
            'status':'succeeded','occurred_at_ms':self.now[0],'content':self.provider.wav()}
        self.assertEqual(app.reconcile(job['id'])['execution_status'],'succeeded')
        self.assertEqual(self.count('observations'),2)
        self.assert_code('measurement_capacity_exhausted',lambda:self.request(b,app=app))
        self.assertEqual(self.request(a,app=app)['id'],job['id'])

    def test_capacity_transaction_failure_rolls_back_reservation_and_receipt_claim(self):
        link=self.link();a=self.arrive(link);app=self.make_app(limits=LIMITS|{'result':1})
        before=dump(self.path)
        self.assert_code('measurement_capacity_exhausted',lambda:self.request(a,app=app))
        self.assertEqual(dump(self.path),before);self.assertEqual(self.provider.calls,[])
        from campaign_agent.adapters import sqlite_task_measurement as store
        append=store._Records.append_job
        def fail(records,value):append(records,value);raise RuntimeError('Authored failed write')
        with patch.object(store._Records,'append_job',new=fail),self.assertRaises(RuntimeError):self.request(a)
        self.assertEqual(dump(self.path),before)
        self.assertEqual(self.request(a)['execution_status'],'succeeded')

    def test_live_descriptor_client_attestations_and_wrong_store_are_rejected(self):
        with patch.object(self.provider,'descriptor',return_value={'mode':'live'}),self.assertRaises(MeasurementError):self.make_app()
        link=self.link()
        self.assert_code('invalid_measurement_fields',lambda:self.app.arrive({
            'request_id':self.key(),'link_id':link['id'],'arrival_id':'visitor','source':'participant'}))
        with self.assertRaises(ValueError):create_task_measurement(self.runtime,self.root/'other.sqlite')

    def test_terminal_observation_cannot_be_rewritten_and_conflicts_leave_history(self):
        link=self.link();a=self.arrive(link);job=self.request(a);before=dump(self.path)
        response={'job_id':job['id'],'receipt_id':'different-terminal','status':'failed',
                  'occurred_at_ms':self.now[0],'content':None}
        with patch.object(self.provider,'observe',return_value=response),self.assertRaises(MeasurementError):self.app.reconcile(job['id'])
        self.assertEqual(self.count('observations'),1)
        self.assertEqual(self.app.read('job',job['id'])['execution_status'],'succeeded')

    def test_receipt_identity_job_time_substitutions_leave_dispatched_job_unknown(self):
        link=self.link();submit=self.provider.submit
        for change in ({'job_id':'wrong-job'},{'occurred_at_ms':self.now[0]+1000},{'receipt_id':'bad receipt'}):
            a=self.arrive(link)
            def bad(job,text):return submit(job,text)|change
            with self.subTest(change=change),patch.object(self.provider,'submit',side_effect=bad),self.assertRaises(MeasurementError):self.request(a)
        self.assertEqual(self.count('observations'),0)
        self.assertEqual(self.count('dispatches'),3)

    def test_scope_isolation_and_provider_account_receipts_are_global(self):
        link=self.link();a=self.arrive(link);submit=self.provider.submit
        def same(job,text):return submit(job,text)|{'receipt_id':'shared-account-receipt'}
        with patch.object(self.provider,'submit',side_effect=same):self.request(a)
        scope=BrandScope('client-b','brand-b');context=WorkspaceContext(scope,'workspace-b','installation-b')
        operator=Operator('operator-b',frozenset({scope}))
        provision_workspace(self.path,context,'campaign-b',operator=operator,access=self.access)
        examples=tuple(replace(e,scope=scope) for e in EXAMPLES)
        runtime=create_runtime(self.path,operator,media_dir=self.media,context=context,campaign_id='campaign-b',
                               access=self.access,examples=examples)
        catalog=runtime.planner.catalogs.register('Other authored catalog',CATALOG)
        other=create_task_measurement(runtime,self.path,clock=lambda:self.now[0],provider=self.provider)
        self.assert_code('measurement_object_unavailable',lambda:other.read('link',link['id']))
        other_link=other.create_link({'request_id':'other-link','catalog_id':catalog,'expected_revision':1,
            'video_id':'SAMPLE00001','creative_version':EXAMPLES[0].creative_ref})
        assignment=self.arrive(other_link,app=other)
        with patch.object(self.provider,'submit',side_effect=same):
            self.assert_code('measurement_provider_receipt_conflict',lambda:self.request(assignment,app=other))
        self.assertEqual(self.count('provider_receipts'),1)

    def test_entity_history_blocks_update_delete_replace_and_units_expire(self):
        link=self.link();a=self.arrive(link);job=self.request(a)
        with closing(sqlite3.connect(self.path)) as db:
            for statement in ('UPDATE task_measurement_links SET payload=payload',
                              'DELETE FROM task_measurement_jobs',
                              'INSERT OR REPLACE INTO task_measurement_assignments SELECT * FROM task_measurement_assignments'):
                with self.subTest(statement=statement),self.assertRaises(sqlite3.IntegrityError):db.execute(statement)
                db.rollback()
        with self.app.storage.read() as records:records.link(link['id'])
        with self.assertRaises(StorageClosed):records.link(link['id'])


    def test_concurrent_inflight_reservations_cannot_overbook_result_capacity(self):
        app=self.make_app(limits=LIMITS|{'result':2});link=self.link(app)
        a,b=self.arrive(link,app=app),self.arrive(link,app=app)
        entered,release=Event(),Event();submit=self.provider.submit
        def held(job,text):
            entered.set()
            if not release.wait(5):raise AssertionError('Authored release timed out')
            return submit(job,text)
        with patch.object(self.provider,'submit',side_effect=held),ThreadPoolExecutor(1) as pool:
            future=pool.submit(self.request,a,app=app)
            try:
                self.assertTrue(entered.wait(5))
                self.assert_code('measurement_capacity_exhausted',lambda:self.request(b,app=app))
                self.assertEqual(self.count('jobs'),1)
            finally:release.set()
            self.assertEqual(future.result()['execution_status'],'succeeded')
        self.assertEqual(len(self.provider.calls),1)

    def test_pending_recovery_slots_survive_restart_and_reject_extra_unknowns(self):
        limits=LIMITS|{'result':4};app=self.make_app(limits=limits);link=self.link(app)
        assignments=[self.arrive(link,app=app) for _ in range(3)]
        with patch.object(self.provider,'submit',side_effect=TimeoutError):
            jobs=[self.request(a,app=app) for a in assignments[:2]]
        reopened=self.make_app(limits=limits)
        self.assert_code('measurement_capacity_exhausted',lambda:self.request(assignments[2],app=reopened))
        extra={'job_id':jobs[0]['id'],'receipt_id':'different-unknown','status':'unknown',
               'occurred_at_ms':self.now[0],'content':None}
        with patch.object(self.provider,'observe',return_value=extra):
            self.assert_code('measurement_capacity_exhausted',lambda:reopened.reconcile(jobs[0]['id']))
        for job in jobs:
            self.provider.results[job['id']]={'job_id':job['id'],'receipt_id':'resolved-'+job['id'],
                'status':'succeeded','occurred_at_ms':self.now[0],'content':self.provider.wav()}
            self.assertEqual(reopened.reconcile(job['id'])['execution_status'],'succeeded')
        self.assertEqual(self.count('observations'),4)

    def test_clock_regression_during_snapshot_commit_rolls_back_rows(self):
        link=self.link();self.arrive(link);self.mature()
        from campaign_agent.adapters import sqlite_task_measurement as store
        append=store._Records.append_snapshot
        def regress(records,value):append(records,value);self.now[0]-=1
        before=dump(self.path)
        with patch.object(store._Records,'append_snapshot',new=regress):
            self.assert_code('measurement_clock_regressed',lambda:self.snapshot(link))
        self.assertEqual(dump(self.path),before)

    def test_request_window_is_rechecked_after_source_validation_at_dispatch(self):
        link=self.link();a=self.arrive(link);ranking=self.app.source.ranking
        before_dispatch=self.app._before_dispatch
        def expire_during_source(*args):
            value=ranking(*args)
            self.now[0]=a['assigned_at_ms']+WINDOW_MS+1
            return value
        def dispatch(job_id):
            with patch.object(self.app.source,'ranking',side_effect=expire_during_source):
                return before_dispatch(job_id)
        with patch.object(self.app,'_before_dispatch',side_effect=dispatch):
            self.assert_code('measurement_request_window_closed',lambda:self.request(a))
        self.assertEqual(self.provider.calls,[])
        self.assertEqual(self.count('dispatches'),0)

    def test_legacy_and_native_migration_registries_remain_identical(self):
        from campaign_agent import migrations as legacy
        from campaign_agent.adapters import sqlite_schema as native
        self.assertEqual(legacy.MIGRATIONS,native.MIGRATIONS)
        self.assertEqual([sha256('\n'.join(sql).encode()).hexdigest()
                          for _,sql in native.MIGRATIONS[:4]], [
            'a524dc4c53a83200079c77ce353128e072fa96d8fa926acf918496cd90d7b06a',
            '94cbea7acf9859e3e3864897184e0977233fdc5a63260b2136b68536be8c45c2',
            'e514ed06c6f1fb2c9fdf2fb45c77f919ec8ae38597786c8ca961c9c34d5ec27d',
            '56df236f3d84551aa1077577706c24bc0e818e8a783b5fcb6b910d8f8e80c340'])
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(legacy.versions(db),native.versions(db))

    def test_native_backup_preserves_measurement_snapshots_without_provider_effects(self):
        from campaign_agent.recovery import backup_store,restore_store
        link=self.link();a=self.arrive(link);self.request(a);self.mature();snapshot=self.snapshot(link)
        backup_store(self.path,self.media,self.root/'backup')
        result=restore_store(self.root/'backup',self.root/'restored')
        runtime=create_runtime(result['database'],media_dir=self.media,initialize=False)
        app=create_task_measurement(runtime,result['database'],clock=lambda:self.now[0],read_only=True)
        self.assertEqual(app.read('snapshot',snapshot['id']),snapshot)
        self.assertEqual(app.provider.calls,[]);self.assertEqual(app.provider.reads,[])

    def test_failed_measurement_migration_rolls_back_without_partial_schema(self):
        from campaign_agent.adapters.sqlite_schema import migrate_path,versions
        path=self.root/'old-native.sqlite'
        migrate_path(path,target=4)
        with closing(sqlite3.connect(path)) as db,db:
            db.execute('CREATE TABLE task_measurement_jobs(unrecognized TEXT)')
        before=dump(path)
        with self.assertRaises(sqlite3.OperationalError):migrate_path(path)
        self.assertEqual(dump(path),before)
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(versions(db),4)
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='task_measurement_links'").fetchone())

    def test_provider_receipt_claim_rolls_back_on_post_effect_authority_loss(self):
        link=self.link();a,b=self.arrive(link),self.arrive(link)
        submit=self.provider.submit
        def same(job,text):return submit(job,text)|{'receipt_id':'claim-rollback-receipt'}
        from campaign_agent.adapters import sqlite_task_measurement as store
        append=store._Records.append_observation
        def deny(records,value):append(records,value);self.access.denied.add('youtube:review.write')
        with patch.object(self.provider,'submit',side_effect=same), \
             patch.object(store._Records,'append_observation',new=deny),self.assertRaises(PermissionError):self.request(a)
        self.assertEqual(self.count('provider_receipts'),0)
        self.assertEqual(self.count('observations'),0)
        self.access.denied.clear()
        with patch.object(self.provider,'submit',side_effect=same):self.request(b)
        self.assertEqual(self.count('provider_receipts'),1)

    def test_competing_jobs_claim_one_provider_receipt_atomically(self):
        link=self.link();assignments=[self.arrive(link) for _ in range(2)]
        barrier=Barrier(2);submit=self.provider.submit
        def compete(job,text):
            value=submit(job,text)|{'receipt_id':'one-global-receipt'}
            barrier.wait(timeout=5)
            return value
        def request(a):
            try:return self.request(a)['execution_status']
            except MeasurementError as error:return error.code
        with patch.object(self.provider,'submit',side_effect=compete),ThreadPoolExecutor(2) as pool:
            outcomes=list(pool.map(request,assignments))
        self.assertCountEqual(outcomes,['succeeded','measurement_provider_receipt_conflict'])
        self.assertEqual(self.count('observations'),1);self.assertEqual(self.count('provider_receipts'),1)

    def test_snapshot_capacity_preserves_history_and_idempotent_replay(self):
        self.app=self.make_app(limits=LIMITS|{'snapshot':1})
        link=self.link();a=self.arrive(link);submit=self.provider.submit
        def timeout(job,text):submit(job,text);raise TimeoutError()
        with patch.object(self.provider,'submit',side_effect=timeout):job=self.request(a)
        self.mature()
        command={'request_id':'bounded-snapshot','link_id':link['id'],'day_start_ms':0,'supersedes':None}
        initial=self.app.snapshot(command);self.app.reconcile(job['id'])
        self.assert_code('measurement_capacity_exhausted',lambda:self.snapshot(link,initial['id']))
        self.assertEqual(self.app.snapshot(command),initial)
        self.assertEqual(self.count('snapshots'),1)

    def test_entity_and_command_capacity_allow_original_replays_only(self):
        app=self.make_app(limits=LIMITS|{'link':1,'assignment':1,'command':3})
        command={'request_id':'bounded-link','catalog_id':self.catalog,'expected_revision':1,
                 'video_id':'SAMPLE00001','creative_version':EXAMPLES[0].creative_ref}
        link=app.create_link(command)
        self.assert_code('measurement_capacity_exhausted',lambda:self.link(app))
        arrival={'request_id':'bounded-arrival','link_id':link['id'],'arrival_id':'one-arrival'}
        assigned=app.arrive(arrival)
        self.assert_code('measurement_capacity_exhausted',lambda:self.arrive(link,app=app))
        app.revoke_link({'request_id':'bounded-revoke','link_id':link['id']})
        self.assertEqual(app.create_link(command),link);self.assertEqual(app.arrive(arrival),assigned)
        self.assert_code('measurement_capacity_exhausted',lambda:app.revoke_link({'request_id':'new','link_id':link['id']}))

    def test_process_loss_after_fake_acceptance_recovers_in_fresh_interpreter(self):
        link=self.link();a=self.arrive(link);submit=self.provider.submit
        def crash(job,text):submit(job,text);raise SystemExit('Authored process loss')
        with patch.object(self.provider,'submit',side_effect=crash),self.assertRaises(SystemExit):self.request(a)
        with self.app.storage.read() as records:job=records.assignment_job(a['id'])
        self.assertEqual(self.app.read('job',job['id'])['execution_status'],'unknown')
        code="""import json,sys
from pathlib import Path
from campaign_agent.bootstrap.runtime import create_runtime
from campaign_agent.bootstrap.task_measurement import create_task_measurement
from scripts.evaluate_demo_release import offline_guard
with offline_guard() as attempts:
 root=Path(sys.argv[1]);clock=lambda:int(sys.argv[3])
 runtime=create_runtime(root/'native.sqlite',media_dir=root/'media',initialize=False)
 app=create_task_measurement(runtime,root/'native.sqlite',clock=clock,receipt_directory=root/'fake-provider')
 job=app.reconcile(sys.argv[2])
 print(json.dumps({'id':job['id'],'status':job['execution_status'],'submits':len(app.provider.calls),'reads':len(app.provider.reads),'attempts':attempts}))
"""
        child=subprocess.run([sys.executable,'-B','-c',code,str(self.root),job['id'],str(self.now[0])],
                             capture_output=True,text=True,timeout=30)
        self.assertEqual(child.returncode,0,child.stderr)
        result=json.loads(child.stdout)
        self.assertEqual((result['id'],result['status'],result['submits'],result['reads']),
                         (job['id'],'succeeded',0,1))
        self.assertFalse(any(result['attempts'].values()))
        self.assertEqual(len(self.provider.calls),1)

    def test_rehearsal_command_reopens_snapshots_in_new_process_without_effects(self):
        from scripts.rehearse_task_measurement import run,inspect
        root=self.root/'walkthrough'
        report=run(root)
        self.assertEqual(report['initial_counts'],{'S':1,'F':1,'U':1,'N':3})
        self.assertEqual(report['corrected_counts'],{'S':2,'F':1,'U':0,'N':3})
        self.assertEqual(report['recovery_submissions'],0)
        before=dump(root/'native.sqlite');saved=inspect(root)
        self.assertEqual((saved['provider_submissions'],saved['provider_observations']),(0,0))
        self.assertEqual(dump(root/'native.sqlite'),before)
        with self.assertRaises(ValueError):run(root)


if __name__=='__main__':unittest.main()
