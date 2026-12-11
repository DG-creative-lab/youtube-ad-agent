"""Read-only smoke diagnostics over real authored campaign/ledger histories."""
from contextlib import redirect_stdout
from io import StringIO, BytesIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from urllib.error import URLError

import tests.test_youtube_url_scenes as workflow
from scripts import verify_youtube_url as verification
from scripts.evaluate_demo_release import offline_guard
from unittest.mock import patch
import os


class YoutubeVerificationTests(unittest.TestCase):
    def setUp(self):
        self.flow=workflow.YoutubeURLTests()
        self.flow.setUp();self.addCleanup(self.flow.doCleanups)
        self.source=self.flow.source()
        self.planned=verification.plan('https://youtu.be/demoEdit001',self.flow.view['draft']['brief']['task'])

    def scan(self,transport=None):
        if transport:self.flow.driver.transport=transport
        command,result=self.flow.scan(self.source,self.flow.selection())
        self.run=command['operation_id']
        return result

    def inspect(self,**changes):
        return verification.inspect_store(**(dict(path=self.flow.path,campaign=self.flow.campaign,
            run_id=self.run,store_id=self.flow.view['store_id'],planned=self.planned)|changes))

    def append_draft(self,change):
        with sqlite3.connect(self.flow.path) as db:
            revision,raw=db.execute('SELECT revision,snapshot FROM campaign_revisions WHERE campaign_id=? ORDER BY revision DESC LIMIT 1',
                                   (self.flow.campaign,)).fetchone()
            value=json.loads(raw);change(value);value['revision']=revision+1
            db.execute('INSERT INTO campaign_revisions VALUES(?,?,?)',(self.flow.campaign,revision+1,json.dumps(value)))

    def test_plan_is_frozen_private_and_has_no_execution_authority(self):
        self.assertEqual(self.planned,verification.plan('demoEdit001',self.planned['task']))
        self.assertFalse(self.planned['execution_authorized'])
        for change in ({'max_calls':2},{'max_run_cost_usd':'2.00'},{'execution_authorized':True}):
            with self.subTest(change=change), TemporaryDirectory() as folder:
                path=Path(folder)/'plan.json';path.write_text(json.dumps(self.planned|change))
                with self.assertRaises(ValueError):verification.load_plan(path)
        with self.assertRaises(ValueError):verification.plan('https://example.com/watch?v=demoEdit001','Task')
        with self.assertRaises(ValueError):verification.plan('demoEdit001','sk-or-v1-'+'x'*32)
        (verification.ROOT/'.local').mkdir(exist_ok=True)
        with TemporaryDirectory(dir=verification.ROOT/'.local') as folder,redirect_stdout(StringIO()):
            output=Path(folder)/'plan'
            self.assertEqual(verification.main(['plan','--url','demoEdit001','--task',self.planned['task'],
                '--output-dir',str(output)]),0)
            self.assertEqual(verification.load_plan(output/'plan.json'),self.planned)
            self.assertEqual((output/'plan.json').stat().st_mode&0o777,0o600)
            self.assertIsNone(json.loads((output/'human-review.json').read_text())['expected_intervals'])
            before=(output/'plan.json').read_bytes()
            self.assertEqual(verification.main(['plan','--url','demoEdit001','--task','Changed',
                '--output-dir',str(output)]),1)
            self.assertEqual((output/'plan.json').read_bytes(),before)

    def test_readonly_report_links_receipt_cost_and_all_saved_proposals_without_quality_claim(self):
        self.scan()
        before=self.flow.path.read_bytes();calls=len(self.flow.provider.calls)
        files={str(p):p.read_bytes() for p in self.flow.app.scene_store.root.rglob('*') if p.is_file()}
        executable_path=os.environ.get('PATH',os.defpath)
        with offline_guard() as attempts,patch.dict(os.environ,{'PATH':executable_path}):
            result=self.inspect()
        self.assertFalse(any(attempts.values()))
        self.assertEqual(result['status'],'recorded_proposed_quality_pending')
        self.assertEqual(len(result['proposals']),2)
        self.assertEqual(result['proposals'][0]['start_ms'],4000)
        self.assertEqual(result['inference']['reserved_cost_usd'],'0.831637334')
        self.assertEqual(result['inference']['actual_cost_usd'],'0')
        self.assertEqual(result['quality_acceptance'],'not_evaluated')
        self.assertEqual(result['execution_authenticity'],'not_verified_by_report')
        self.assertEqual(result['current_eligibility'],'requires_current_application_check')
        for text in ('permission_reference','Authored public source-use','fixture-openrouter',self.planned['url']):
            self.assertNotIn(text,json.dumps(result))
        self.assertEqual(self.flow.path.read_bytes(),before)
        self.assertEqual(files,{str(p):p.read_bytes() for p in self.flow.app.scene_store.root.rglob('*') if p.is_file()})
        self.assertEqual(len(self.flow.provider.calls),calls)

    def test_wrong_store_campaign_task_or_source_never_produces_a_success_report(self):
        self.scan()
        for changes in ({'store_id':'0'*64},{'campaign':'other-campaign'},{'run_id':'0'*32},
                        {'planned':verification.plan('demoEdit001','A different task')}):
            with self.subTest(changes=changes),self.assertRaises(ValueError):self.inspect(**changes)
        result=self.inspect(planned=verification.plan('OTHER000001',self.planned['task']))
        self.assertEqual(result['status'],'source_or_proposals_unavailable')
        self.assertEqual(result['proposals'],[])
        absent=self.flow.root/'missing.sqlite3'
        with self.assertRaises(ValueError):self.inspect(path=absent)
        self.assertFalse(absent.exists())

    def test_lost_reply_is_unknown_and_inspection_never_retries(self):
        calls=[]
        def lost(*args,**kwargs):calls.append(1);raise URLError('Authored lost reply')
        self.flow.driver.transport=lost;selection=self.flow.selection()
        command=dict(request='Assess this public source.',scene_id=self.source,after_message=0,
            model=selection['model'],provider_selection_id=selection['selection_id'],**self.flow.common())
        self.run=command['operation_id']
        with self.assertRaises(workflow.TrialFailure):self.flow.driver.request(self.flow.prefix+'/run',command)
        for _ in range(2):
            report=self.inspect()
            self.assertEqual(report['status'],'inference_unresolved')
            self.assertTrue(report['inference']['billing_unknown'])
            self.assertIsNone(report['inference']['actual_cost_usd'])
            self.assertEqual(report['proposals'],[])
        self.assertEqual(calls,[1])

    def test_received_unknown_cost_cannot_become_a_completed_smoke(self):
        def unknown(request,**kwargs):
            value=json.loads(self.flow.provider.transport(request,**kwargs).read())
            value['usage'].pop('cost');return BytesIO(json.dumps(value).encode())
        self.scan(unknown);result=self.inspect()
        self.assertEqual(result['status'],'billing_or_native_outcome_unresolved')
        self.assertTrue(result['inference']['billing_unknown'])
        self.assertIsNone(result['inference']['actual_cost_usd'])

    def test_missing_or_changed_saved_proposal_cannot_shrink_the_receipt_population(self):
        self.scan()
        self.append_draft(lambda d:d['preparation_drafts'].pop())
        report=self.inspect()
        self.assertEqual(report['status'],'proposal_persistence_incomplete')
        self.assertEqual(report['proposals'],[])

    def test_withdrawn_or_changed_native_source_withholds_proposals(self):
        self.scan()
        self.flow.view=self.flow.app.read(self.flow.campaign)
        self.flow.app.scene(self.flow.campaign,dict(action='forget',evidence_id=self.source,**self.flow.common()))
        result=self.inspect()
        self.assertEqual(result['status'],'source_or_proposals_unavailable')
        self.assertEqual(result['proposals'],[])
        self.assertEqual(result['inference']['actual_cost_usd'],'0')

    def test_foreign_cost_scope_and_provider_mismatch_are_not_reported_as_success(self):
        self.scan()
        with sqlite3.connect(self.flow.path) as db:
            db.execute("UPDATE inference_ledger SET campaign_id='foreign-campaign' WHERE run_id=?",(self.run,))
        with self.assertRaisesRegex(ValueError,'foreign_or_multiple'):self.inspect()
        with sqlite3.connect(self.flow.path) as db:
            db.execute('UPDATE inference_ledger SET campaign_id=? WHERE run_id=?',(self.flow.campaign,self.run))
            receipt=json.loads(db.execute('SELECT receipt FROM inference_ledger WHERE run_id=?',(self.run,)).fetchone()[0])
            receipt['inference']['response_provider']='PRIVATE_SENTINEL'
            db.execute('UPDATE inference_ledger SET receipt=? WHERE run_id=?',(json.dumps(receipt),self.run))
        result=self.inspect()
        self.assertEqual(result['status'],'provider_or_model_unverified')
        self.assertNotIn('PRIVATE_SENTINEL',json.dumps(result))

    def test_changed_connection_or_expanded_reservation_is_rejected(self):
        self.scan()
        with sqlite3.connect(self.flow.path) as db:
            original=db.execute('SELECT connection_id,reserved_nanos FROM inference_ledger WHERE run_id=?',(self.run,)).fetchone()
        for column,value in (('connection_id','foreign-connection'),('reserved_nanos',1000000001)):
            with self.subTest(column=column):
                with sqlite3.connect(self.flow.path) as db:
                    db.execute('UPDATE inference_ledger SET '+column+'=? WHERE run_id=?',(value,self.run))
                with self.assertRaises(ValueError):self.inspect()
                with sqlite3.connect(self.flow.path) as db:
                    db.execute('UPDATE inference_ledger SET connection_id=?,reserved_nanos=? WHERE run_id=?',(*original,self.run))

    def test_unexpected_receipt_structure_is_unavailable_without_echoing_content(self):
        self.scan()
        with sqlite3.connect(self.flow.path) as db:
            db.execute('UPDATE inference_ledger SET receipt=? WHERE run_id=?',(json.dumps('PRIVATE_SENTINEL'),self.run))
        result=self.inspect()
        self.assertEqual(result['status'],'no_valid_video_proposal')
        self.assertNotIn('PRIVATE_SENTINEL',json.dumps(result))

    def test_inspect_cli_writes_private_observation_and_returns_unavailable_after_withdrawal(self):
        self.scan();(verification.ROOT/'.local').mkdir(exist_ok=True)
        with TemporaryDirectory(dir=verification.ROOT/'.local') as folder,redirect_stdout(StringIO()):
            folder=Path(folder);planned=folder/'plan.json';planned.write_text(json.dumps(self.planned))
            args=['inspect','--plan',str(planned),'--store',str(self.flow.path),
                  '--campaign',self.flow.campaign,'--run-id',self.run,'--store-id',self.flow.view['store_id']]
            self.assertEqual(verification.main(args+['--output-dir',str(folder/'observation')]),0)
            report=folder/'observation'/'report.json'
            self.assertEqual(report.stat().st_mode&0o777,0o600)
            self.assertEqual(json.loads(report.read_text())['status'],'recorded_proposed_quality_pending')
            self.flow.view=self.flow.app.read(self.flow.campaign)
            self.flow.app.scene(self.flow.campaign,dict(action='forget',evidence_id=self.source,**self.flow.common()))
            self.assertEqual(verification.main(args+['--output-dir',str(folder/'withdrawn')]),2)
            self.assertEqual(json.loads((folder/'withdrawn'/'report.json').read_text())['proposals'],[])

    def test_no_match_is_an_observation_and_never_quality_acceptance(self):
        def no_match(request,**kwargs):
            value=json.loads(self.flow.provider.transport(request,**kwargs).read())
            value['choices'][0]['message']['tool_calls'][0]['function']['arguments']=json.dumps(
                {'proposal':{'status':'no_match','scenes':[]}})
            return BytesIO(json.dumps(value).encode())
        self.scan(no_match);result=self.inspect()
        self.assertEqual(result['status'],'recorded_no_match_quality_pending')
        self.assertEqual(result['quality_acceptance'],'not_evaluated')
        self.assertEqual(result['proposals'][0]['task_fit'],'no_match')
        self.assertIsNone(result['proposals'][0]['start_ms'])
