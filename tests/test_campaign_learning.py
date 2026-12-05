from contextlib import closing
import json
import sqlite3
import unittest
from unittest.mock import patch
from uuid import uuid4

import test_instruction_tests as fixtures
from campaign_agent.bootstrap.runtime import create_runtime
from campaign_agent.domain.errors import PackageConflict
from campaign_agent.adapters.sqlite_evidence import _EvidenceUnit


class CampaignLearningTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.InstructionTestTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.runtime = self.fixture.runtime
        self.learning = self.runtime.learning
        self.finding = self.fixture.save_reuse_finding()
        self.fixture.fresh_brief()

    def projection(self):
        return self.learning.read(self.finding['id'])['findings'][0]

    def body(self, action='prepare'):
        data = self.learning.read(self.finding['id'])
        return {**data['target'], 'finding_id': self.finding['id'], 'review_token': data['findings'][0]['review_token'],
            'operation_id': uuid4().hex, 'store_id': self.runtime.drafts.command_store(), 'action': action,
            'reason': 'Authored buyer decision.', 'draft_permission': 'instruction_test' if action == 'prepare' else 'none'}

    def counts(self):
        with closing(sqlite3.connect(self.fixture.path)) as db:
            return {t: db.execute('SELECT * FROM '+t).fetchall() for t in (
                'viewer_events','viewer_completions','instruction_test_assignments','instruction_test_evidence_snapshots',
                'package_approval_grants','instruction_findings','campaign_revisions','campaign_learning_decisions')}

    def test_read_is_scoped_read_only_and_inspects_pinned_provenance(self):
        before = self.counts()
        value = self.projection()
        self.assertEqual(value['status'], 'pending')
        self.assertTrue(value['can_prepare'])
        self.assertEqual(value['evidence']['snapshot']['id'], self.finding['snapshot_id'])
        self.assertEqual([(r['cohorts']['participant']['completions'],r['cohorts']['participant']['mature_arrivals'])
                         for r in value['evidence']['snapshot']['rows']], [(2,20),(18,20)])
        self.assertEqual(self.counts(), before)
        with self.assertRaises(LookupError):
            self.learning.read('f'*64)
        with patch.object(self.runtime.drafts, 'require', side_effect=PermissionError('revoked')):
            with self.assertRaises(PermissionError): self.learning.read()
        self.assertEqual(self.counts(), before)
        foreign_command=self.body('keep')
        with closing(sqlite3.connect(self.fixture.path)) as db,db:
            db.execute("UPDATE instruction_findings SET brand_id='foreign-brand' WHERE id=?",(self.finding['id'],))
        self.assertEqual(self.learning.read()['findings'],[])
        with self.assertRaises(LookupError):self.learning.read(self.finding['id'])
        with self.assertRaises(LookupError):self.learning.command(foreign_command)
        self.assertEqual(self.counts()['campaign_learning_decisions'],[])

    def test_prepare_atomic_replay_restart_and_source_approval_unchanged(self):
        body = self.body()
        before = self.counts()
        result = self.learning.command(body)
        self.assertEqual(result['draft_revision'], 5)
        self.assertFalse(result['recovered'])
        runtime = create_runtime(self.fixture.path, media_dir=self.fixture.media)
        recovered = runtime.learning.command(body)
        self.assertTrue(recovered['recovered'])
        self.assertEqual(recovered['decision'], result['decision'])
        after = self.counts()
        self.assertEqual(len(after['campaign_revisions']), len(before['campaign_revisions'])+1)
        self.assertEqual(len(after['campaign_learning_decisions']),1)
        for table in before.keys()-{'campaign_revisions','campaign_learning_decisions'}:
            self.assertEqual(after[table],before[table])
        package=runtime.drafts.review_package(self.fixture.campaign,5)
        self.assertIsNone(package['approval'])
        self.assertEqual(package['package']['groups'][0]['content']['instruction'], self.finding['after'])
        self.assertEqual(self.projection()['status'],'applied')
        with self.assertRaises(PackageConflict): self.learning.command({**body,'reason':'different'})
        with patch.object(self.runtime.drafts,'require',side_effect=PermissionError('revoked')):
            with self.assertRaises(PermissionError):self.learning.command(body)
        self.assertEqual(self.counts(),after)

    def test_keep_and_retire_preserve_evidence_and_fence_delayed_decisions(self):
        body=self.body('keep'); delayed=self.body('prepare');before=self.counts()
        self.learning.command(body)
        self.assertEqual(self.projection()['status'],'kept_current')
        with self.assertRaises(PackageConflict): self.learning.command(delayed)
        retire=self.body('retire');self.learning.command(retire)
        projected=self.projection()
        self.assertEqual(projected['status'],'retired')
        self.assertFalse(projected['can_prepare'])
        self.assertEqual([v['action'] for v in projected['history']],['retire','keep'])
        self.assertTrue(self.learning.command(body)['recovered'])
        with self.assertRaises(PackageConflict):self.learning.command({**delayed,'operation_id':uuid4().hex,'review_token':projected['review_token']})
        after=self.counts()
        for table in before.keys()-{'instruction_findings','campaign_learning_decisions'}:
            self.assertEqual(before[table],after[table])
        with closing(sqlite3.connect(self.fixture.path)) as db:
            self.assertEqual(db.execute('SELECT snapshot FROM instruction_findings').fetchone()[0], json.dumps(self.finding))
            for sql in ('UPDATE campaign_learning_decisions SET decision=decision','DELETE FROM campaign_learning_decisions',
                        'INSERT OR REPLACE INTO campaign_learning_decisions SELECT * FROM campaign_learning_decisions',
                        "INSERT INTO campaign_learning_decisions SELECT client_id,brand_id,'foreign-campaign',actor_id,'new-operation',finding_id,'new-id',input_hash,decision,result FROM campaign_learning_decisions LIMIT 1"):
                with self.assertRaises(sqlite3.IntegrityError):db.execute(sql)

    def test_failure_after_draft_rolls_back_receipt_and_revision(self):
        body=self.body();before=self.counts()
        with patch.object(_EvidenceUnit,'append_learning_decision',side_effect=RuntimeError('authored failure')):
            with self.assertRaises(RuntimeError):self.learning.command(body)
        self.assertEqual(self.counts(),before)
        self.assertEqual(self.learning.command(body)['draft_revision'],5)

    def test_changed_target_store_source_and_correction_deny_old_review(self):
        body=self.body();before=self.counts()
        with self.assertRaises(PackageConflict):self.learning.command({**body,'store_id':'f'*64})
        with self.assertRaises(LookupError):self.learning.command({**body,'finding_id':'f'*64})
        self.fixture.open('original')
        with self.assertRaises(PackageConflict):self.learning.command(body)
        self.assertFalse(self.projection()['can_prepare'])
        self.assertEqual(len(self.counts()['campaign_revisions']),len(before['campaign_revisions']))
        self.assertEqual(self.counts()['campaign_learning_decisions'],[])

    def test_competing_draft_edit_and_legacy_retirement_deny_delayed_command(self):
        old=self.body();self.fixture.fresh_brief()
        with self.assertRaises(PackageConflict):self.learning.command(old)
        body=self.body();target=self.learning.read()['target']
        self.runtime.instruction_findings.retire(target['campaign_id'],target['revision'],target['fingerprint'],finding_id=self.finding['id'])
        with self.assertRaises(PackageConflict):self.learning.command(body)
        self.assertEqual(self.projection()['status'],'retired')

    def test_empty_and_sparse_do_not_invent_saved_findings(self):
        runtime=create_runtime(self.fixture.path.with_name('empty.sqlite'),media_dir=self.fixture.media)
        value=runtime.learning.read()
        self.assertEqual(value['findings'],[])
        self.assertEqual(value['experiments'],[])
        self.assertEqual(value['target']['revision'],1)
        with closing(sqlite3.connect(self.fixture.path)) as db,db:
            db.execute('DELETE FROM instruction_findings')
        value=self.learning.read()
        self.assertEqual(value['findings'],[])
        self.assertEqual(len(value['experiments']),1)
        self.assertEqual(value['experiments'][0]['decision']['action'],'reuse')

    def test_source_correction_change_and_foreign_owner_deny_without_writes(self):
        body=self.body()
        target=self.learning.read()['target']
        source=(target['campaign_id'],target['revision'],target['fingerprint'])
        self.runtime.drafts.approve_package(*source)
        review=self.runtime.performance.review(*source, 'balanced')
        self.runtime.performance.save_correction(*source,review['id'],'keep_takes','Changed source correction.',uuid4().hex)
        before=self.counts()
        with self.assertRaises(PackageConflict):self.learning.command(body)
        self.assertFalse(self.projection()['source_current'])
        from dataclasses import replace
        with patch.object(self.runtime.drafts,'context',replace(self.runtime.drafts.context,workspace_id='foreign-workspace')):
            with self.assertRaises(PermissionError):self.learning.read(self.finding['id'])
            with self.assertRaises(PermissionError):self.learning.command(body)
        self.assertEqual(self.counts(),before)

    def test_concurrent_prepare_and_keep_accept_exactly_one_decision(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        prepare,keep=self.body('prepare'),self.body('keep')
        barrier=Barrier(2)
        def command(body):
            runtime=create_runtime(self.fixture.path,media_dir=self.fixture.media)
            barrier.wait(timeout=10)
            try:return runtime.learning.command(body)
            except PackageConflict:return 'conflict'
        with ThreadPoolExecutor(max_workers=2) as pool:
            result=list(pool.map(command,[prepare,keep]))
        self.assertEqual(result.count('conflict'),1)
        self.assertEqual(len(self.counts()['campaign_learning_decisions']),1)
        winner=next(r for r in result if r!='conflict')
        self.assertEqual(self.runtime.drafts.read()['revision'],5 if winner['decision']['action']=='prepare' else 4)

    def test_read_only_and_final_authority_failure_leave_no_decision(self):
        body=self.body('keep');before=self.counts();require=self.runtime.drafts.require
        def read_only(capability):
            if capability!='youtube:campaign.read':raise PermissionError('Read-only current access')
            return require(capability)
        with patch.object(self.runtime.drafts,'require',side_effect=read_only):
            value=self.projection()
            self.assertFalse(value['can_prepare']);self.assertFalse(value['can_keep']);self.assertFalse(value['can_retire'])
            with self.assertRaises(PermissionError):self.learning.command(body)
        append=_EvidenceUnit.append_learning_decision
        revoked=[False]
        def append_then_revoke(unit,*args):
            append(unit,*args);revoked[0]=True
        def changed(capability):
            if revoked[0]:raise PermissionError('Revoked after receipt, before commit')
            return require(capability)
        with patch.object(_EvidenceUnit,'append_learning_decision',append_then_revoke),patch.object(self.runtime.drafts,'require',side_effect=changed):
            with self.assertRaises(PermissionError):self.learning.command(body)
        self.assertEqual(self.counts(),before)

    def test_http_keep_fences_delayed_legacy_writers_and_fresh_learning_prepare_recovers_once(self):
        from email.message import Message
        from io import BytesIO
        from types import SimpleNamespace
        from scripts.placement_review import build_handler
        handler=build_handler(False,self.fixture.path,operator_token='authored-learning',
                              media_dir=self.fixture.media,initialize=False,register_catalogs=False)
        def post(path,body):
            request=object.__new__(handler)
            payload=json.dumps(body).encode()
            request.path,request.rfile=path,BytesIO(payload)
            request.server=SimpleNamespace(request_origin='http://127.0.0.1:18765',
                viewer_origin='http://127.0.0.1:18766',viewer_request=False)
            request.headers=Message()
            for key,value in {'Host':'127.0.0.1:18765','Origin':request.server.request_origin,
                'X-Local-Operator':'authored-learning','X-Placement-Review':'campaign',
                'X-Campaign-Store':self.runtime.drafts.command_store(),
                'Content-Type':'application/json','Content-Length':str(len(payload))}.items():
                request.headers[key]=value
            results=[]
            request.send=lambda status,body,*args,**kwargs:results.append((status,body))
            request.do_POST()
            self.assertEqual(len(results),1)
            return results[0]
        target=self.learning.read()['target']
        eligible=self.runtime.instruction_findings.read(target['campaign_id'],target['revision'],target['fingerprint'])
        legacy={'finding_id':self.finding['id'],'correction_id':eligible['correction']['id'],
                'draft_permission':'instruction_test'}
        keep=self.body('keep')
        status,kept=post('/api/campaign/learning',keep)
        self.assertEqual(status,200,kept)
        before=self.counts()
        for action,fields in (('apply',legacy),('retire',{'finding_id':self.finding['id']})):
            with self.subTest(action=action):
                status,result=post('/api/campaign/instruction-finding/'+action,{**target,**fields})
                self.assertEqual(status,409,result)
                self.assertEqual(self.counts(),before)
        status,_=post('/api/campaign/instruction-finding/apply',
            {**target,**legacy,'expected_decision_id':kept['decision']['id']})
        self.assertEqual(status,400)  # Internal acknowledgements are not a legacy HTTP authority.
        self.assertEqual(self.counts(),before)
        reopened=create_runtime(self.fixture.path,media_dir=self.fixture.media)
        with reopened.instruction_findings.storage.write() as records:
            with self.assertRaises(PackageConflict):
                reopened.instruction_findings.apply_from(records,target['campaign_id'],target['revision'],
                                                       target['fingerprint'],**legacy)
        self.assertEqual(self.counts(),before)
        # A deliberate change after inspecting the keep decision uses its new token.
        prepare=self.body('prepare')
        status,prepared=post('/api/campaign/learning',prepare)
        self.assertEqual(status,200,prepared)
        self.assertEqual(prepared['draft_revision'],5)
        status,recovered=post('/api/campaign/learning',prepare)
        self.assertEqual(status,200,recovered)
        self.assertTrue(recovered['recovered'])
        self.assertEqual(recovered['decision'],prepared['decision'])
        after=self.counts()
        self.assertEqual(len(after['campaign_revisions']),len(before['campaign_revisions'])+1)
        self.assertEqual(len(after['campaign_learning_decisions']),2)
        self.assertEqual([d['action'] for d in self.projection()['history']],['prepare','keep'])
        for table in before.keys()-{'campaign_revisions','campaign_learning_decisions'}:
            self.assertEqual(before[table],after[table])

    def test_earlier_brief_decision_does_not_block_legacy_prepare_for_a_new_target(self):
        self.learning.command(self.body('keep'))
        target=self.fixture.fresh_brief()
        service=self.runtime.instruction_findings
        eligible=service.read(*target)
        saved=service.apply(*target,finding_id=self.finding['id'],
            correction_id=eligible['correction']['id'],draft_permission='instruction_test')
        self.assertEqual(saved['revision'],6)
        self.assertEqual(len(self.counts()['campaign_learning_decisions']),1)

    def test_missing_decision_storage_fails_closed_without_a_draft_write(self):
        from campaign_agent.ports.storage_errors import StorageError
        target=self.learning.read()['target']
        service=self.runtime.instruction_findings
        eligible=service.read(target['campaign_id'],target['revision'],target['fingerprint'])
        before=self.counts()
        with closing(sqlite3.connect(self.fixture.path)) as db,db:
            db.execute('DROP TABLE campaign_learning_decisions')
        with self.assertRaises(StorageError):
            service.apply(target['campaign_id'],target['revision'],target['fingerprint'],
                finding_id=self.finding['id'],correction_id=eligible['correction']['id'],
                draft_permission='instruction_test')
        with closing(sqlite3.connect(self.fixture.path)) as db:
            for table,rows in before.items():
                if table!='campaign_learning_decisions':
                    self.assertEqual(db.execute('SELECT * FROM '+table).fetchall(),rows)


class LearningHostedRouteTests(unittest.TestCase):
    def test_hosted_read_scope_csrf_store_and_storage_failure(self):
        from test_hosted_access import HostedAccessTests
        from campaign_agent.application.learning_review import CampaignLearning
        from campaign_agent.ports.storage_errors import StorageError
        fixture=HostedAccessTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        path='/api/campaign/learning'
        response=fixture.buyer.get(path)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['campaign_id'],'campaign-a')
        self.assertEqual(response.json()['findings'],[])
        self.assertEqual(fixture.other.get(path).json()['campaign_id'],'campaign-b')
        self.assertEqual(fixture.buyer.get(path+'?finding_id='+'a'*64).status_code,404)
        self.assertEqual(fixture.buyer.post(path,json={},headers={'X-CSRF-Token':''}).status_code,403)
        self.assertEqual(fixture.buyer.post(path,json={},headers={'X-Campaign-Store':'f'*64}).status_code,409)
        self.assertEqual(fixture.buyer.post(path,json={}).status_code,400)
        with patch.object(CampaignLearning,'read',side_effect=StorageError('unavailable','Authored storage fault')):
            self.assertEqual(fixture.buyer.get(path).status_code,503)
