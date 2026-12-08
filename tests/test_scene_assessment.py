"""Scene source, model receipt, review and export authority through real commands."""
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from copy import deepcopy
import io
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from campaign_agent.bootstrap.runtime import create_runtime, DEMO_MEDIA_DIR
from campaign_agent.bootstrap.intake import LocalCampaignIntake
from campaign_agent.domain.errors import PackageConflict
from campaign_agent.domain.scenes import assessment, evidence


class SceneTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root / 'native.sqlite3'
        self.app = LocalCampaignIntake(create_runtime(self.path, media_dir=DEMO_MEDIA_DIR))
        self.view = self.app.create(dict(request='Generate and play narration for an 8 second clip.',
            operation_id=uuid4().hex, store_id=self.app.source.drafts.command_store()))
        self.campaign = self.view['draft']['campaign_id']
        self.view = self.app.shortlist(self.campaign, dict(request='Shortlist https://youtu.be/demoEdit001', **self.common()))
        self.shortlist = self.view['draft']['preparation_drafts'][-1]['id']

    def common(self):
        return dict(operation_id=uuid4().hex, store_id=self.view['store_id'], revision=self.view['draft']['revision'])

    def command(self, action, **fields):
        if action == 'review': fields.setdefault('claim_indices', [])
        body = dict(action=action, **self.common(), **fields)
        self.view = self.app.scene(self.campaign, body)
        return body, self.view['draft']['preparation_drafts'][-1]

    def example(self):
        return self.command('example', shortlist_id=self.shortlist, video_id='demoEdit001')[1]['id']

    def selected(self):
        source = self.example()
        _, assessed = self.command('assess', evidence_id=source)
        _, reviewed = self.command('review', assessment_id=assessed['id'], decision='select', previewed=True)
        return source, assessed, reviewed

    def test_complete_reopen_replay_and_no_raw_source_in_native_history(self):
        source, assessed, reviewed = self.selected()
        command, handoff = self.command('export', review_id=reviewed['id'])
        self.assertEqual(handoff['handoff']['approval'], 'unapproved_production_brief')
        self.assertEqual(handoff['handoff']['scene']['start_ms'], 4000)
        self.assertEqual(handoff['handoff']['supported_claims'], [])
        self.assertEqual(assessed['mode'], 'authored_example')
        self.assertEqual(self.app.scene(self.campaign, command), self.view)
        reopened = LocalCampaignIntake(create_runtime(self.path, media_dir=DEMO_MEDIA_DIR)).read(self.campaign)
        self.assertEqual(reopened['draft'], self.view['draft'])
        self.assertNotIn(b'Shorten the line', self.path.read_bytes())
        self.assertNotIn(b'private analysis, model processing', self.path.read_bytes())
        recovered = self.app.scene(self.campaign, dict(action='recover', operation_id=source,
            store_id=self.view['store_id'], revision=self.view['draft']['revision']))
        self.assertEqual(recovered['draft'], self.view['draft'])
        runtime, _ = self.app.runtime(self.campaign)
        self.assertEqual(self.app.scene_store.media(runtime.scenes.scope(), source), self.app.scene_example()[1])
        with self.assertRaises(PackageConflict):
            self.app.scene(self.campaign, command | {'review_id': uuid4().hex})

    def test_recovery_after_process_exit_erases_unreferenced_files_with_scope_and_absence_checks(self):
        worker = '''
import json, os, sys
from pathlib import Path
from unittest.mock import patch
from campaign_agent.application.scenes import CampaignScenes
from campaign_agent.bootstrap.runtime import create_runtime, DEMO_MEDIA_DIR
from campaign_agent.bootstrap.intake import LocalCampaignIntake
data = json.load(sys.stdin)
app = LocalCampaignIntake(create_runtime(data['path'], media_dir=DEMO_MEDIA_DIR))
write = Path.write_bytes
def interrupt(path, content):
    result = write(path, content)
    if path.name.endswith(data['suffix']) and data['phase'] != 'published':
        os._exit(71)
    return result
with patch.object(Path, 'write_bytes', interrupt), patch.object(CampaignScenes, 'append', side_effect=lambda *args: os._exit(71)):
    app.scene(data['campaign'], data['command'])
'''
        runtime, _ = self.app.runtime(self.campaign)
        folder = self.app.scene_store.root / runtime.scenes.scope()
        for phase, suffix in [('media_pending', '.pending'), ('metadata_pending', '.json.pending'), ('published', '.json')]:
            with self.subTest(phase=phase):
                command = dict(action='example', shortlist_id=self.shortlist, video_id='demoEdit001', **self.common())
                operation = command['operation_id']
                crashed = subprocess.run([sys.executable, '-B', '-c', worker], input=json.dumps(dict(
                    path=str(self.path), campaign=self.campaign, command=command, phase=phase, suffix=suffix)),
                    text=True, capture_output=True, timeout=15, cwd=Path(__file__).resolve().parents[1])
                self.assertEqual(crashed.returncode, 71, crashed.stderr)
                files = lambda: {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.glob(operation + '.*')}
                before = files()
                self.assertGreater(sum(p.stat().st_size for p in folder.glob(operation + '.*')), 150_000)
                reopened = LocalCampaignIntake(create_runtime(self.path, media_dir=DEMO_MEDIA_DIR))
                recovery = {k: command[k] for k in ('operation_id', 'store_id', 'revision')} | {'action': 'recover'}
                with self.assertRaises(PackageConflict):
                    reopened.scene(self.campaign, recovery | {'store_id': uuid4().hex})
                self.assertEqual(files(), before)
                if phase == 'published':
                    from campaign_agent.ports.storage_errors import StorageError
                    current, _ = reopened.runtime(self.campaign)
                    with patch.object(current.drafts._storage, 'write', side_effect=StorageError('unavailable', 'Authored read outage.')):
                        with self.assertRaises(StorageError): current.scenes.command(recovery)
                    self.assertEqual(files(), before)
                    foreign = reopened.create(dict(request='Generate narration.', operation_id=uuid4().hex,
                        store_id=reopened.source.drafts.command_store()))
                    with self.assertRaises(LookupError):
                        reopened.scene(foreign['draft']['campaign_id'], recovery | {
                            'revision': foreign['draft']['revision'], 'store_id': foreign['store_id']})
                    self.assertEqual(files(), before)
                with self.assertRaisesRegex(LookupError, 'has not been saved'):
                    reopened.scene(self.campaign, recovery)
                erased = {operation + '.json': hashlib.sha256(b'{"withdrawn":true}').hexdigest()}
                self.assertEqual(files(), erased)
                with self.assertRaises(LookupError): reopened.scene(self.campaign, recovery)
                self.assertEqual(files(), erased)
                saved = reopened.read(self.campaign)['draft']
                self.assertEqual(saved, self.view['draft'])

    def test_rejection_supersedes_selection_and_blocks_export(self):
        _, assessed, reviewed = self.selected()
        self.command('export', review_id=reviewed['id'])
        self.command('review', assessment_id=assessed['id'], decision='reject', previewed=False)
        self.assertFalse(any(x.get('handoff') for x in self.view['draft']['preparation_drafts'] if x.get('kind') == 'creative_handoff'))
        with self.assertRaises(PackageConflict):
            self.command('export', review_id=reviewed['id'])

    def test_preview_current_source_and_handoff_permission_are_required(self):
        source = self.example()
        _, assessed = self.command('assess', evidence_id=source)
        with self.assertRaises(ValueError):
            self.command('review', assessment_id=assessed['id'], decision='select', previewed=False)
        runtime, _ = self.app.runtime(self.campaign)
        value = self.app.scene_store.read(runtime.scenes.scope(), source)
        value['rights']['handoff'] = False
        # Independent replacement carries a new source identity.
        _, item = self.attach(value)
        self.assertEqual(next(x for x in self.view['draft']['preparation_drafts'] if x['id'] == assessed['id'])['status'], 'stale')
        _, assessed = self.command('propose', evidence_id=item['id'], proposal=self.proposal())
        _, reviewed = self.command('review', assessment_id=assessed['id'], decision='select', previewed=True)
        with self.assertRaises(PermissionError): self.command('export', review_id=reviewed['id'])

    @staticmethod
    def proposal():
        return dict(task_fit='match', interruption='proposed_break', currency='unknown', reason='task_demonstrated', cue_ids=['task','break'])

    def attach(self, value=None):
        original, media = self.app.scene_example()
        value = value or original
        value = {k: value[k] for k in ('title','duration_ms','cues','rights')}
        return self.command('attach', shortlist_id=self.shortlist, video_id='demoEdit001',
                            evidence=value, media_base64=base64.b64encode(media).decode())

    def test_arbitrary_source_uses_honest_baseline_and_supports_operator_proposal(self):
        _, item = self.attach()
        _, result = self.command('assess', evidence_id=item['id'])
        self.assertEqual(result['mode'], 'transcript_rules_baseline')
        self.assertFalse(result['result']['selectable'])
        with self.assertRaises(ValueError):
            self.command('review', assessment_id=result['id'], decision='select', previewed=True)
        _, proposed = self.command('propose', evidence_id=item['id'], proposal=self.proposal())
        self.assertTrue(proposed['result']['selectable'])
        self.assertEqual(proposed['mode'], 'operator_proposal')

    def test_withdrawal_erases_files_and_prevents_export_and_model_input(self):
        source, _, reviewed = self.selected()
        export, _ = self.command('export', review_id=reviewed['id'])
        self.command('forget', evidence_id=source)
        self.assertFalse(any(x.get('handoff') for x in self.view['draft']['preparation_drafts']))
        runtime, _ = self.app.runtime(self.campaign)
        with self.assertRaises((LookupError, PackageConflict)): runtime.scenes.pin(source, model=True)
        with self.assertRaises(PackageConflict): self.command('export', review_id=reviewed['id'])
        self.assertFalse(any(x.get('handoff') for x in self.app.scene(self.campaign, export)['draft']['preparation_drafts']))
        self.assertFalse(list((self.app.scene_store.root/runtime.scenes.scope()).glob('*.mp4')))

    def test_expired_rights_are_unavailable_and_do_not_prevent_erasure(self):
        value, _ = self.app.scene_example(); value['rights']['expires_at'] = 2_000_000_000
        _, item = self.attach(value)
        with patch('campaign_agent.bootstrap.intake.time', return_value=2_000_000_001):
            self.view = self.app.read(self.campaign)
            source = next(x for x in self.view['draft']['preparation_drafts'] if x['id'] == item['id'])
            self.assertEqual(source['availability'], 'unavailable')
            with self.assertRaises(PackageConflict): self.command('assess', evidence_id=item['id'])
            self.command('forget', evidence_id=item['id'])

    def test_brief_correction_stales_results_and_source_can_still_be_erased(self):
        source, _, reviewed = self.selected()
        self.command('export', review_id=reviewed['id'])
        self.view = self.app.message(self.campaign, dict(request='Use a 6 second clip.', after_message=self.view['conversation']['latest_message'], **self.common()))
        self.assertFalse(any(x.get('handoff') for x in self.view['draft']['preparation_drafts']))
        with self.assertRaises(PackageConflict): self.command('export', review_id=reviewed['id'])
        self.command('forget', evidence_id=source)

    def test_scope_revision_membership_duration_and_credentials_fail_before_save(self):
        for changes in [dict(store_id='foreign'),dict(revision=999),dict(video_id='otherVid001'),dict(shortlist_id=uuid4().hex)]:
            body=dict(action='example',shortlist_id=self.shortlist,video_id='demoEdit001',**self.common())|changes
            with self.assertRaises((ValueError,LookupError,PackageConflict)): self.app.scene(self.campaign,body)
        value, _ = self.app.scene_example()
        for change in [dict(duration_ms=1000),dict(title='sk-or-v1-'+'a'*32),dict(rights=value['rights']|{'analysis':False})]:
            with self.assertRaises((ValueError,PermissionError)): self.attach(value|change)
        self.assertFalse(any(x.get('kind')=='scene_evidence' for x in self.app.read(self.campaign)['draft']['preparation_drafts']))

    def test_unknown_no_match_and_invalid_time_evidence_are_distinct(self):
        source, _ = self.app.scene_example()
        for proposal in [self.proposal()|{'cue_ids':['missing']},self.proposal()|{'cue_ids':['break','task']},self.proposal()|{'cue_ids':[]},self.proposal()|{'task_fit':'guaranteed'}]:
            with self.assertRaises(ValueError): assessment(proposal, source)
        result=assessment(dict(task_fit='no_match',interruption='unknown',currency='unknown',reason='no_task_match',cue_ids=[]),source)
        self.assertFalse(result['selectable']);self.assertIsNone(result['start_ms'])
        changed=deepcopy(source);changed['cues'][1]['start_ms']=0
        with self.assertRaises(ValueError):evidence(changed)

    def test_native_model_transport_path_sanitizes_receipts_before_retention(self):
        source=self.example()
        runtime,_=self.app.runtime(self.campaign)
        binding=runtime.scenes.pin(source,model=True)
        from campaign_agent.agent.scene_models import scene_request_body
        body=scene_request_body({'scene_goal':{'task':'Generate narration'}},runtime.scenes.model_evidence(binding))
        self.assertIn('Shorten the line',json.dumps(body))
        self.assertEqual(body['tools'][0]['function']['name'],'save_scene_assessment')
        from campaign_agent.adapters.openrouter_reviews import OpenRouterBriefPlanner
        for valid in (True,False):
            with self.subTest(valid=valid):
                raw={'model':'example/scene:free','usage':{'cost':0,'prompt_tokens':100,'completion_tokens':100},
                     'choices':[{'finish_reason':'tool_calls','message':{'content':'PRIVATE_SCENE_CANARY','tool_calls':[{'id':'call-one','type':'function',
                     'function':{'name':'save_scene_assessment','arguments':json.dumps({'proposal':self.proposal() if valid else self.proposal()|{'reason':'PRIVATE_SCENE_CANARY'}})}}]}}]}
                adapter=OpenRouterBriefPlanner(('example/scene:free',),request_body=lambda *x:body,transport=lambda *a,**k:io.BytesIO(json.dumps(raw).encode()))
                adapter.scene_service=runtime.scenes
                settings=dict(mode='openrouter',model='example/scene:free',prompt_version='campaign-brief-v1')
                with patch.dict('os.environ',{'OPENROUTER_API_KEY':'authored-test-key'}):
                    receipt=adapter._chat_wire({'scene_binding':binding},settings,b'{}',None)
                self.assertNotIn('PRIVATE_SCENE_CANARY',json.dumps(receipt))
                self.assertEqual(receipt['message'] is not None,valid)

    def test_attachment_rollback_leaves_no_unreferenced_private_media(self):
        runtime,_=self.app.runtime(self.campaign)
        with patch.object(runtime.scenes,'append',side_effect=OSError('Authored save failure')):
            with self.assertRaises(OSError):
                runtime.scenes.command(dict(action='example',shortlist_id=self.shortlist,video_id='demoEdit001',**self.common()))
        self.assertFalse(list(self.app.scene_store.root.rglob('*.mp4')))

    def test_partial_file_failure_erases_unreferenced_media_and_transcript(self):
        original=Path.write_bytes
        def fail(path,raw):
            if path.name.endswith('.json.pending'):
                original(path,b'PRIVATE_PARTIAL_SOURCE')
                raise OSError('Authored partial-file fault')
            return original(path,raw)
        with patch.object(Path,'write_bytes',new=fail):
            with self.assertRaises(OSError):self.example()
        self.assertFalse(list(self.app.scene_store.root.rglob('*.mp4')))
        self.assertFalse(list(self.app.scene_store.root.rglob('*.pending')))

    def test_model_permission_and_cross_campaign_reference_are_denied(self):
        value,_=self.app.scene_example();value['rights']['model_processing']=False
        _,item=self.attach(value)
        runtime,_=self.app.runtime(self.campaign)
        with self.assertRaises(PermissionError):runtime.scenes.pin(item['id'],model=True)
        other=self.app.create(dict(request='Generate and play narration for an 8 second clip.',operation_id=uuid4().hex,store_id=self.app.source.drafts.command_store()))
        other_runtime,_=self.app.runtime(other['draft']['campaign_id'])
        with self.assertRaises(LookupError):other_runtime.scenes.pin(item['id'])

    def test_corrupt_or_changed_media_is_unavailable_and_cannot_be_exported(self):
        source,_,reviewed=self.selected()
        runtime,_=self.app.runtime(self.campaign)
        path=self.app.scene_store.root/runtime.scenes.scope()/(source+'.mp4')
        path.write_bytes(b'changed bytes')
        self.view=self.app.read(self.campaign)
        self.assertEqual(next(x for x in self.view['draft']['preparation_drafts'] if x['id']==source)['availability'],'unavailable')
        with self.assertRaises(LookupError):self.command('export',review_id=reviewed['id'])

    def test_expiry_after_model_receipt_withholds_the_assessment_without_redispatch(self):
        value,_=self.app.scene_example();value['rights']['expires_at']=2_000_000_000
        _,item=self.attach(value)
        runtime,_=self.app.runtime(self.campaign)
        clock=[1_999_999_999]
        runtime.scenes.clock=lambda:clock[0]
        binding=runtime.scenes.pin(item['id'],model=True)
        from campaign_agent.adapters.openrouter_reviews import OpenRouterBriefPlanner
        from campaign_agent.agent.brief_models import brief_request_body
        calls=[]
        def transport(request,**kwargs):
            calls.append(request);clock[0]=2_000_000_001
            return io.BytesIO(json.dumps({'model':'example/scene:free','usage':{'cost':0},
                'choices':[{'finish_reason':'tool_calls','message':{'tool_calls':[{'id':'one','type':'function',
                    'function':{'name':'save_scene_assessment','arguments':json.dumps({'proposal':self.proposal()})}}]}}]}).encode())
        remote=OpenRouterBriefPlanner(('example/scene:free',),request_body=lambda c,h,s:brief_request_body(c,h,s,scene_loader=runtime.scenes.model_evidence),transport=transport)
        remote.scene_service=runtime.scenes;runtime.planner.remote=remote
        with patch.dict('os.environ',{'OPENROUTER_API_KEY':'authored-test-key'}):
            run=runtime.planner.start('Assess the supplied scene.','example/scene:free',uuid4().hex,uuid4().hex,uuid4().hex,
                draft_permission='brief',scene_binding=binding,expected_revision=self.view['draft']['revision'])
            result=runtime.planner.resume(run,max_steps=1)
            self.assertEqual(result['status'],'needs_input')
            self.assertEqual(len(calls),1)
            self.assertEqual(runtime.planner.resume(run,max_steps=1)['status'],'needs_input')
            self.assertEqual(len(calls),1)
        self.assertFalse(any(x.get('kind')=='scene_assessment' for x in runtime.drafts.read()['preparation_drafts']))

    def test_reviewed_knowledge_change_blocks_export_but_not_source_erasure(self):
        source,_,reviewed=self.selected()
        self.command('export',review_id=reviewed['id'])
        runtime,_=self.app.runtime(self.campaign)
        record=runtime.knowledge.command(dict(action='save',id=uuid4().hex,expected_version=0,operation_id=uuid4().hex,
            store_id=self.view['store_id'],kind='claim',title='Reviewed claim',text='An approved claim.',source_url=''))
        runtime.knowledge.command(dict(action='review',id=record['id'],expected_version=1,operation_id=uuid4().hex,store_id=self.view['store_id']))
        self.view=self.app.read(self.campaign)
        self.assertTrue(self.view['context_changed'])
        self.assertFalse(any(x.get('handoff') for x in self.view['draft']['preparation_drafts']))
        with self.assertRaises(PackageConflict):self.command('export',review_id=reviewed['id'])
        self.command('forget',evidence_id=source)

    def test_only_selected_exact_approved_claims_enter_the_handoff(self):
        runtime,_=self.app.runtime(self.campaign)
        record=runtime.knowledge.command(dict(action='save',id=uuid4().hex,expected_version=0,operation_id=uuid4().hex,
            store_id=self.view['store_id'],kind='claim',title='Approved claim',text='Voice generation supports this narration task.',source_url=''))
        runtime.knowledge.command(dict(action='review',id=record['id'],expected_version=1,operation_id=uuid4().hex,store_id=self.view['store_id']))
        self.view=self.app.message(self.campaign,dict(request='Keep the 8 second narration task.',after_message=self.view['conversation']['latest_message'],**self.common()))
        self.view=self.app.shortlist(self.campaign,dict(request='Shortlist https://youtu.be/demoEdit001',**self.common()))
        self.shortlist=self.view['draft']['preparation_drafts'][-1]['id']
        _,assessed=self.command('assess',evidence_id=self.example())
        with self.assertRaises(ValueError):self.command('review',assessment_id=assessed['id'],decision='select',previewed=True,claim_indices=[99])
        _,reviewed=self.command('review',assessment_id=assessed['id'],decision='select',previewed=True,claim_indices=[0])
        _,exported=self.command('export',review_id=reviewed['id'])
        self.assertEqual(exported['handoff']['supported_claims'],['Voice generation supports this narration task.'])

    def test_withdrawal_during_inference_is_not_blocked_and_withholds_late_proposal(self):
        source=self.example();runtime,_=self.app.runtime(self.campaign)
        binding=runtime.scenes.pin(source,model=True)
        other=LocalCampaignIntake(create_runtime(self.path,media_dir=DEMO_MEDIA_DIR))
        pool=self.enterContext(ThreadPoolExecutor(max_workers=1));calls=[]
        def transport(request,**kwargs):
            calls.append(request)
            # A timeout makes an over-broad network lock fail, rather than
            # deadlocking the suite. Executor shutdown occurs after unwinding.
            future=pool.submit(other.scene,self.campaign,dict(action='forget',evidence_id=source,**self.common()))
            future.result(timeout=2)
            return io.BytesIO(json.dumps({'model':'example/scene:free','usage':{'cost':0},
                'choices':[{'finish_reason':'tool_calls','message':{'tool_calls':[{'id':'one','type':'function',
                    'function':{'name':'save_scene_assessment','arguments':json.dumps({'proposal':self.proposal()})}}]}}]}).encode())
        from campaign_agent.adapters.openrouter_reviews import OpenRouterBriefPlanner
        from campaign_agent.agent.brief_models import brief_request_body
        remote=OpenRouterBriefPlanner(('example/scene:free',),request_body=lambda c,h,s:brief_request_body(c,h,s,scene_loader=runtime.scenes.model_evidence),transport=transport)
        remote.scene_service=runtime.scenes;runtime.planner.remote=remote
        with patch.dict('os.environ',{'OPENROUTER_API_KEY':'authored-test-key'}):
            run=runtime.planner.start('Assess the supplied scene.','example/scene:free',uuid4().hex,uuid4().hex,uuid4().hex,
                draft_permission='brief',scene_binding=binding,expected_revision=self.view['draft']['revision'])
            self.assertEqual(runtime.planner.resume(run,max_steps=1)['status'],'needs_input')
            self.assertEqual(runtime.planner.resume(run,max_steps=1)['status'],'needs_input')
        self.assertEqual(len(calls),1)
        self.assertFalse(any(x.get('kind')=='scene_assessment' for x in runtime.drafts.read()['preparation_drafts']))

    def test_withdrawal_overlapping_scene_preflight_erases_source_without_lock_timeout(self):
        source=self.example();runtime,_=self.app.runtime(self.campaign)
        binding=runtime.scenes.pin(source,model=True)
        other=LocalCampaignIntake(create_runtime(self.path,media_dir=DEMO_MEDIA_DIR))
        from campaign_agent.adapters.openrouter_reviews import OpenRouterBriefPlanner
        from campaign_agent.agent.brief_models import brief_request_body
        transport=Mock(side_effect=AssertionError('Withdrawn evidence must not reach inference.'))
        remote=OpenRouterBriefPlanner(('example/scene:free',),request_body=lambda c,h,s:brief_request_body(c,h,s,scene_loader=runtime.scenes.model_evidence),transport=transport)
        remote.scene_service=runtime.scenes;runtime.planner.remote=remote
        attempted=Event();guard=runtime.scenes.store.guard;connect=sqlite3.connect
        @contextmanager
        def waiting_guard():
            attempted.set()
            with guard():yield
        def bounded_connect(*args,**kwargs):
            return connect(*args,**{**kwargs,'timeout':0.25})
        pool=self.enterContext(ThreadPoolExecutor(max_workers=1))
        with patch.dict('os.environ',{'OPENROUTER_API_KEY':'authored-test-key'}):
            run=runtime.planner.start('Assess the supplied scene.','example/scene:free',uuid4().hex,uuid4().hex,uuid4().hex,
                draft_permission='brief',scene_binding=binding,expected_revision=self.view['draft']['revision'])
            with other.scene_store.guard(),patch.object(runtime.scenes.store,'guard',waiting_guard):
                future=pool.submit(runtime.planner.resume,run,max_steps=1)
                self.assertTrue(attempted.wait(timeout=2),'Scene preflight never reached its source guard.')
                # The source writer owns the file lock before requesting SQLite.
                # A shorter real SQLite wait bounds the broken lock inversion.
                with patch('sqlite3.connect',bounded_connect):
                    withdrawn=other.scene(self.campaign,dict(action='forget',evidence_id=source,**self.common()))
            with self.assertRaises(PackageConflict):future.result(timeout=2)
        transport.assert_not_called()
        self.assertFalse(any(x.get('kind')=='scene_assessment' for x in withdrawn['draft']['preparation_drafts']))
        with self.assertRaises(LookupError):other.scene_store.media(runtime.scenes.scope(),source)

    def visual_source(self):
        value, _ = self.app.scene_example()
        value['cues'] = [dict(id='visual-1', start_ms=4000, end_ms=16000, text='', kind='visual_window',
            operator_description='PRIVATE_VISUAL_NOTE Silent editing application recording; speech is unknown.')]
        return self.attach(value)[1]['id']

    def test_visual_inspection_reopen_review_export_and_withdrawal(self):
        source = self.visual_source()
        _, inspected = self.command('inspect', evidence_id=source, cue_ids=['visual-1'])
        frames = self.app.scene_frames(self.campaign, inspected['id'])
        self.assertEqual([f['at_ms'] for f in frames], [4000, 15750])
        self.assertTrue(all(f['image_url'].startswith('data:image/jpeg;base64,') for f in frames))
        self.assertNotIn(b'data:image/jpeg', self.path.read_bytes())
        self.assertNotIn(b'PRIVATE_VISUAL_NOTE', self.path.read_bytes())
        runtime, _ = self.app.runtime(self.campaign)
        with self.assertRaises(ValueError): runtime.scenes.pin(source, model=True)
        proposal = dict(self.proposal(), cue_ids=['visual-1'], frame_ids=['frame-1','frame-2'])
        with self.assertRaises(ValueError):
            self.command('propose_visual', evidence_id=source, inspection_id=inspected['id'], proposal=proposal|{'frame_ids':['invented']})
        _, assessed = self.command('propose_visual', evidence_id=source, inspection_id=inspected['id'], proposal=proposal)
        self.assertEqual(assessed['result']['grounding'], 'sampled_frames_and_timed_windows')
        _, reviewed = self.command('review', assessment_id=assessed['id'], decision='select', previewed=True)
        _, handoff = self.command('export', review_id=reviewed['id'])
        self.assertEqual(handoff['handoff']['scene']['frame_ids'], ['frame-1','frame-2'])
        reopened = LocalCampaignIntake(create_runtime(self.path, media_dir=DEMO_MEDIA_DIR))
        self.assertEqual(reopened.scene_frames(self.campaign, inspected['id']), frames)
        self.command('forget', evidence_id=source)
        with self.assertRaises(PackageConflict): reopened.scene_frames(self.campaign, inspected['id'])

    def test_visual_model_decodes_outside_sql_transaction_and_sanitizes_received_proposal(self):
        source = self.visual_source()
        _, inspected = self.command('inspect', evidence_id=source, cue_ids=['visual-1'])
        runtime, _ = self.app.runtime(self.campaign)
        binding = runtime.scenes.pin(source, model=True, inspection_id=inspected['id'])
        from campaign_agent.adapters.openrouter_reviews import OpenRouterBriefPlanner
        from campaign_agent.agent.brief_models import brief_request_body
        calls = []
        def transport(request, **kwargs):
            body = json.loads(request.data);calls.append(body)
            self.assertEqual(len([p for p in body['messages'][1]['content'] if p['type']=='image_url']), 2)
            proposal = dict(self.proposal(), cue_ids=['visual-1'], frame_ids=['frame-1','frame-2'])
            return io.BytesIO(json.dumps({'model':'example/scene:free','usage':{'cost':0},
                'choices':[{'finish_reason':'tool_calls','message':{'content':'PRIVATE_VISUAL_NOTE',
                'tool_calls':[{'id':'opaque','type':'function','function':{'name':'save_scene_assessment',
                'arguments':json.dumps({'proposal':proposal})}}]}}]}).encode())
        remote = OpenRouterBriefPlanner(('example/scene:free',), request_body=lambda c,h,s:brief_request_body(c,h,s,scene_loader=runtime.scenes.model_evidence), transport=transport)
        remote.scene_service=runtime.scenes;runtime.planner.remote=remote
        decode = runtime.scenes.store.frames
        def unlocked_decode(*args):
            with sqlite3.connect(self.path, timeout=0.25) as db:
                db.execute('BEGIN IMMEDIATE');db.rollback()
            return decode(*args)
        with patch.dict('os.environ', {'OPENROUTER_API_KEY':'authored-test-key'}),patch.object(runtime.scenes.store,'frames',unlocked_decode):
            run = runtime.planner.start('Assess this visual scene.','example/scene:free',uuid4().hex,uuid4().hex,uuid4().hex,
                draft_permission='brief',scene_binding=binding,expected_revision=self.view['draft']['revision'])
            self.assertEqual(runtime.planner.resume(run,max_steps=1)['status'],'ready_for_review')
            self.assertEqual(runtime.planner.resume(run,max_steps=1)['status'],'ready_for_review')
        self.assertEqual(len(calls),1)
        self.assertNotIn(b'PRIVATE_VISUAL_NOTE',self.path.read_bytes())
        self.assertNotIn(b'data:image/jpeg',self.path.read_bytes())

    def test_production_references_supersede_handoffs_and_expiry_blocks_export(self):
        _, assessed, reviewed = self.selected()
        expiry = int(__import__('time').time()) + 60
        spec = dict(cta='Generate and play a line for your clip.',destination_url='https://example.test/play',
            restrictions='Only this approved asset version; no source-media redistribution.', asset_refs=[dict(
                id='approved-product-cut',sha256=hashlib.sha256(self.app.scene_example()[1]).hexdigest(),
                approval_reference='Brand reviewer approved this exact authored demonstration.',
                rights_reference='Owned authored demonstration; reference only.',expires_at=expiry)])
        _, prepared = self.command('configure_handoff',review_id=reviewed['id'],specification=spec)
        original, handoff = self.command('export',review_id=reviewed['id'])
        self.assertEqual(handoff['handoff']['schema'],'creative-scene-handoff/v2')
        self.assertEqual(handoff['handoff']['destination']['task'],self.view['draft']['brief']['task'])
        self.assertEqual(handoff['handoff']['approved_production_assets'],spec['asset_refs'])
        self.assertIn('reference',handoff['handoff']['asset_authority'])
        self.assertIn('source_permissions',handoff['handoff'])
        changed=deepcopy(spec);changed['asset_refs'][0]['sha256']='1'*64
        self.command('configure_handoff',review_id=reviewed['id'],specification=changed)
        replayed=self.app.scene(self.campaign,original)
        self.assertFalse(next(a for a in replayed['draft']['preparation_drafts'] if a['id']==original['operation_id']).get('handoff'))
        self.command('export',review_id=reviewed['id'])
        with patch('campaign_agent.bootstrap.intake.time',return_value=expiry+1):
            with self.assertRaises(ValueError):self.command('export',review_id=reviewed['id'])
            expired=self.app.read(self.campaign)
            self.assertFalse(any(a.get('handoff') for a in expired['draft']['preparation_drafts']))

    def test_image_route_capability_and_full_wire_token_allowance(self):
        from campaign_agent.application.catalogue_policy import scene_image_settings, scene_input_allowance
        from campaign_agent.ports.inference import ProviderError
        raw={'id':'openai/gpt-4.1-mini','architecture':{'input_modalities':['text','image']}}
        base={'profile':'planner','prices':{'image':'0'}}
        selected=scene_image_settings(raw,base)
        images={'messages':[{'content':[{'type':'image_url','image_url':{'url':'data:image/jpeg;base64,AAAA','detail':'low'}}]*2}]}
        self.assertEqual(scene_input_allowance(selected,images,100),1124)
        self.assertEqual(scene_image_settings(raw,base,previous=base),base)
        for unqualified in (base,scene_image_settings(raw,{**base,'prices':{'image':'0.1'}})):
            with self.assertRaises(ProviderError):scene_input_allowance(unqualified,images,100)
        with self.assertRaises(ProviderError):scene_image_settings({'id':raw['id'],'architecture':{'input_modalities':['text']}},base,previous=selected)
