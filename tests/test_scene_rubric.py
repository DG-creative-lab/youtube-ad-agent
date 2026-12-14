"""Pin actual scan guidance and preserve queued/authorized legacy work; no providers."""
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import json
import sqlite3
import unittest
from unittest.mock import patch
import test_youtube_url_scenes as url_fixtures
import test_scene_batches as batch_fixtures
from campaign_agent.agent.scene_models import youtube_request_body
from campaign_agent.domain import scene_rubric
from campaign_agent.ports.inference import ProviderError
from scripts.evaluate_live_capability import TrialFailure


class SceneRubricTests(unittest.TestCase):
    def url(self):
        f=url_fixtures.YoutubeURLTests();f.setUp();self.addCleanup(f.doCleanups);return f

    def batch(self):
        f=batch_fixtures.SceneBatchTests();f.setUp();self.addCleanup(f.doCleanups);return f

    def pending(self,f):
        source=f.source();selected=f.selection()
        with patch.object(type(f.app),'advance',side_effect=lambda runtime,run:runtime.planner.read(run)):
            command,view=f.scan(source,selected)
        self.assertEqual(f.provider.calls,[])
        return command

    def job(self,f,key,change=None):
        with closing(sqlite3.connect(f.path)) as db,db:
            value=json.loads(db.execute('SELECT snapshot FROM planner_jobs WHERE run_id=?',(key,)).fetchone()[0])
            if change:
                change(value);db.execute('UPDATE planner_jobs SET snapshot=? WHERE run_id=?',(json.dumps(value),key))
            return value

    def test_standalone_scan_pins_guidance_and_exports_its_reference_after_review(self):
        f=self.url();source=f.source();command,view=f.scan(source,f.selection())
        self.assertEqual(self.job(f,command['operation_id'])['scene_rubric'],scene_rubric.reference())
        body=f.provider.calls[0];self.assertIn(scene_rubric.GUIDANCE,body['messages'][0]['content'])
        self.assertEqual(json.loads(body['messages'][1]['content'][0]['text'])['analysis_rubric'],scene_rubric.reference())
        assessment=next(a for a in view['draft']['preparation_drafts'] if a.get('kind')=='scene_assessment')
        self.assertEqual(assessment['analysis_rubric'],scene_rubric.reference())
        review=dict(action='review',assessment_id=assessment['id'],decision='select',previewed=True,claim_indices=[],**f.common())
        f.view=f.app.scene(f.campaign,review)
        f.view=f.app.scene(f.campaign,dict(action='export',review_id=review['operation_id'],**f.common()))
        self.assertEqual(f.view['draft']['preparation_drafts'][-1]['handoff']['analysis_rubric'],scene_rubric.reference())
        self.assertEqual(len(f.provider.calls),1)

    def test_new_batch_plan_child_and_assessment_share_the_exact_rubric(self):
        f=self.batch();plan=f.plan(1);self.assertEqual(plan['analysis_rubric'],scene_rubric.reference())
        f.authorize('1.00');command=f.advance();f.send(command,True)
        self.assertEqual(self.job(f.f,command['operation_id'])['scene_rubric'],plan['analysis_rubric'])
        assessment=next(a for a in f.view['draft']['preparation_drafts'] if a.get('scan_id')==command['operation_id'])
        self.assertEqual(assessment['analysis_rubric'],plan['analysis_rubric'])

    def test_queued_legacy_scan_recovery_keeps_original_rendering(self):
        f=self.url();command=self.pending(f)
        self.job(f,command['operation_id'],lambda value:value.pop('scene_rubric'))
        result=f.driver.request(f.prefix+'/run',dict(run_id=command['operation_id'],store_id=f.view['store_id']))
        self.assertEqual(len(f.provider.calls),1);body=f.provider.calls[0]
        self.assertNotIn(scene_rubric.GUIDANCE,body['messages'][0]['content'])
        self.assertNotIn('analysis_rubric',json.loads(body['messages'][1]['content'][0]['text']))
        self.assertTrue(all('analysis_rubric' not in a for a in result['draft']['preparation_drafts'] if a.get('scan_id')==command['operation_id']))

    def test_legacy_authorized_batch_does_not_silently_acquire_new_guidance(self):
        f=self.batch();f.plan(1);f.authorize('1.00');batch=f.batch();runtime,_=f.f.app.runtime(f.f.campaign)
        with runtime.drafts._storage.write() as unit:
            draft=runtime.drafts.read_from(unit.drafts);draft['revision']+=1
            runtime.scene_batches.find(draft,batch['id']).pop('analysis_rubric')
            runtime.scenes.append(unit.drafts,draft);unit.commit()
        command=f.advance();f.send(command,True)
        self.assertNotIn('scene_rubric',self.job(f.f,command['operation_id']))
        self.assertNotIn(scene_rubric.GUIDANCE,f.f.provider.calls[0]['messages'][0]['content'])

    def test_changed_or_unknown_saved_rubric_is_denied_before_inference(self):
        f=self.url();command=self.pending(f)
        for value in (scene_rubric.reference()|{'sha256':'0'*64},scene_rubric.reference()|{'version':'unknown/v99'}):
            with self.subTest(value=value):
                self.job(f,command['operation_id'],lambda source:source.update(scene_rubric=value))
                with self.assertRaises(TrialFailure):f.driver.request(f.prefix+'/run',dict(run_id=command['operation_id'],store_id=f.view['store_id']))
        self.assertEqual(f.provider.calls,[])
        with closing(sqlite3.connect(f.path)) as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM inference_ledger').fetchone()[0],0)

    def test_model_output_cannot_replace_the_application_owned_rubric(self):
        f=self.url();source=f.source();selected=f.selection()
        f.provider.forced_tool=('save_scene_assessment',{'proposal':{'status':'no_match','scenes':[]},'rubric':{'version':'attacker','sha256':'0'*64}})
        try:command,result=f.scan(source,selected)
        except TrialFailure:pass
        view=f.app.read(f.campaign)
        self.assertFalse(any(a.get('kind')=='scene_assessment' for a in view['draft']['preparation_drafts']))
        self.assertEqual(len(f.provider.calls),1)

    def test_legacy_wire_bytes_remain_pinned_and_new_policy_hash_is_stable(self):
        context={'scene_goal':{'task':'Generate and play narration for an eight second clip.','constraints':{},'first_use_goal':{'status':'proposed'}}}
        evidence={'video_id':'demoEdit001','duration_ms':600000,'url':'https://www.youtube.com/watch?v=demoEdit001'}
        wire=json.dumps(youtube_request_body(context,evidence),sort_keys=True,separators=(',',':')).encode()
        self.assertEqual(sha256(wire).hexdigest(),'1138eec401be9bdc463a63824331ee9efbbb002aa2a628bfc4372e5f11283495')
        self.assertEqual(scene_rubric.SHA256,'9e34361abc77804817917e2d8710942ad619d2d20ccbb8d4394d5154993ae281')
        copy=scene_rubric.reference();copy['sha256']='changed'
        with self.assertRaises(ValueError):scene_rubric.validate(copy)
        with self.assertRaises(ProviderError):youtube_request_body(context|{'scene_rubric':copy},evidence)
