"""Independent roster/label oracles challenge the offline comparison, never model quality."""
from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from campaign_agent.domain import scene_rubric
from campaign_agent.domain.fingerprints import package_fingerprint as digest
from scripts import evaluate_scene_rubric as quality
from scripts.evaluate_demo_release import offline_guard


def window(start=1000,end=3000):
    return dict(task_fit='match',interruption='proposed_break',currency='unknown',reason='task_demonstrated',start_ms=start,end_ms=end)


class SceneQualityPackTests(unittest.TestCase):
    def setUp(self):
        (quality.ROOT/'.local').mkdir(exist_ok=True)
        self.temp=self.enterContext(TemporaryDirectory(dir=quality.ROOT/'.local'));self.folder=Path(self.temp)
        self.cases=[dict(id='NEW-'+str(i),family='new-independent-family-'+str(i),task='Generate and play narration for an eight second clip.',
            duration_ms=10000,constraints={},first_use_goal={'status':'proposed'},source_use_reference='Authored parser fixture; no real video access is asserted.',
            source=dict(kind='youtube_url',url='https://www.youtube.com/watch?v=evalTest00'+str(i),source_version='canonical_identity_only')) for i in (1,2,3)]
        self.plan=quality.plan(self.cases,'heldout')
        truth=[{'status':'proposed','scenes':[window()]},{'status':'proposed','scenes':[window()]},{'status':'no_match','scenes':[]}]
        self.human=dict(schema='scene-quality-human/v1',pack_sha256=self.plan['pack_sha256'],reviewer_id='authored-grader-oracle',independent_of_model_outputs=True,
            cases=[dict(id=c['id'],case_sha256=digest(c),result=deepcopy(r),playback_reviewed=True,evidence_note='Authored fixed grading oracle, not a real participant review.') for c,r in zip(self.cases,truth)])
        self.model=dict(schema='scene-quality-model/v1',pack_sha256=self.plan['pack_sha256'],execution_provenance='authored_fixture',
            cases=[{k:deepcopy(row[k]) for k in ('id','case_sha256','result')} for row in self.human['cases']])

    def test_prepare_exports_exact_rubric_and_blank_calibration_forms_without_effects(self):
        with offline_guard() as attempts:
            plan=quality.prepare(self.folder/'pack')
        self.assertFalse(any(attempts.values()))
        self.assertEqual(plan['role'],'calibration');self.assertEqual(len(plan['cases']),6)
        self.assertTrue(all('labels' not in c and 'description' not in c for c in plan['cases']))
        labels=quality.load(self.folder/'pack/human-labels.json');self.assertTrue(all(r['result'] is None for r in labels['cases']))
        self.assertEqual(sha256((self.folder/'pack/rubric.md').read_bytes()).hexdigest(),scene_rubric.SHA256)
        self.assertEqual(quality.read_pack(self.folder/'pack'),plan)
        for artifact in (self.folder/'pack').rglob('*'):
            if artifact.is_file():self.assertEqual(artifact.stat().st_mode&0o777,0o600)
        for case in plan['cases']:
            media=self.folder/'pack/review-media'/(case['id']+'.mp4')
            self.assertEqual(sha256(media.read_bytes()).hexdigest(),case['source']['sha256'])
            self.assertEqual(media.stat().st_mode&0o777,0o600)

    def test_missing_positive_stays_in_status_localization_and_recall_denominators(self):
        full=quality.compare(self.plan,self.human,self.model)
        self.assertEqual(full['metrics']['selectable_recall'],dict(captured=2,expected_positive_windows=2))
        self.model['cases']=self.model['cases'][1:]
        report=quality.compare(self.plan,self.human,self.model)
        self.assertEqual(report['expected_cases'],3);self.assertEqual(report['missing_model_cases'],['NEW-1'])
        self.assertEqual(report['metrics']['case_status'],dict(agree=2,expected=3))
        self.assertEqual(report['metrics']['localization']['expected_windows'],2)
        self.assertEqual(report['metrics']['selectable_recall'],dict(captured=1,expected_positive_windows=2))
        self.assertEqual(report['comparison_status'],'partial');self.assertEqual(report['quality_acceptance'],'human_decision_required')

    def test_coordinated_label_and_model_omission_cannot_become_a_complete_comparison(self):
        self.human['cases']=self.human['cases'][1:];self.model['cases']=self.model['cases'][1:]
        report=quality.compare(self.plan,self.human,self.model)
        self.assertEqual(report['expected_cases'],3);self.assertEqual(report['unlabelled_cases'],['NEW-1'])
        self.assertEqual(report['comparison_status'],'labels_pending');self.assertIsNone(report['metrics'])

    def test_false_selectable_on_a_negative_case_is_reported(self):
        self.model['cases'][2]['result']={'status':'proposed','scenes':[window()]}
        report=quality.compare(self.plan,self.human,self.model)
        self.assertEqual(report['metrics']['false_selectable_proposals'],1)
        self.assertEqual(report['metrics']['case_status'],dict(agree=2,expected=3))

    def test_one_predicted_window_cannot_match_two_required_positive_windows(self):
        self.human['cases'][0]['result']['scenes']=[window(1000,2000),window(3000,4000)]
        self.model['cases'][0]['result']['scenes']=[window(2000,3000)]
        report=quality.compare(self.plan,self.human,self.model)
        self.assertEqual(report['metrics']['localization']['matched'],2)
        self.assertEqual(report['metrics']['localization']['expected_windows'],3)
        self.assertEqual(report['metrics']['selectable_recall'],dict(captured=2,expected_positive_windows=3))

    def test_invalid_model_output_is_not_dropped_from_expected_coverage(self):
        self.model['cases'][0]['result']['scenes'][0]['end_ms']=10001
        report=quality.compare(self.plan,self.human,self.model)
        self.assertEqual(report['invalid_model_cases'],['NEW-1']);self.assertEqual(report['valid_model_cases'],2)
        self.assertEqual(report['metrics']['selectable_recall']['expected_positive_windows'],2)
        self.assertEqual(report['metrics']['case_status']['expected'],3)

    def test_duplicate_extra_and_changed_case_bindings_are_rejected_for_both_inputs(self):
        for target in ('human','model'):
            original=getattr(self,target)
            for action in ('duplicate','extra','changed'):
                with self.subTest(target=target,action=action):
                    altered=deepcopy(original)
                    if action=='duplicate':altered['cases'].append(deepcopy(altered['cases'][0]))
                    elif action=='extra':altered['cases'].append(altered['cases'][0]|{'id':'UNKNOWN'})
                    else:altered['cases'][0]['case_sha256']='0'*64
                    with self.assertRaises(ValueError):quality.compare(self.plan,altered if target=='human' else self.human,altered if target=='model' else self.model)

    def test_independence_and_playback_attestations_do_not_get_assumed(self):
        for field,value in (('reviewer_id',None),('independent_of_model_outputs',False)):
            with self.subTest(field=field):
                report=quality.compare(self.plan,self.human|{field:value},self.model)
                self.assertIsNone(report['metrics']);self.assertFalse(report['independence_attested'])
        self.human['cases'][0]['playback_reviewed']=False
        self.assertEqual(quality.compare(self.plan,self.human,self.model)['unlabelled_cases'],['NEW-1'])
        with self.assertRaises(ValueError):quality.compare(self.plan,self.human|{'independent_of_model_outputs':1},self.model)

    def test_imported_provenance_never_certifies_live_execution_or_quality(self):
        report=quality.compare(self.plan,self.human,self.model|{'execution_provenance':'imported_unverified'})
        self.assertEqual(report['comparison_status'],'complete');self.assertFalse(report['provider_execution_verified'])
        self.assertEqual(report['quality_acceptance'],'human_decision_required')
        for provenance in ('live_model','not_run'):
            with self.assertRaises(ValueError):quality.compare(self.plan,self.human,self.model|{'execution_provenance':provenance})

    def test_heldout_intake_rejects_known_calibration_families_and_media(self):
        known=quality.calibration()[0]
        with self.assertRaisesRegex(ValueError,'known_family'):quality.plan([known],'heldout')
        with self.assertRaisesRegex(ValueError,'known_media'):quality.plan([known|{'id':'RENAMED','family':'new-name'}],'heldout')
        with self.assertRaises(ValueError):quality.plan([self.cases[0]|{'constraints':{'key':'sk-or-v1-'+ 'a'*30}}],'heldout')

    def test_pack_overwrite_mixed_results_and_changed_rubric_fail_closed(self):
        quality.prepare(self.folder/'pack',self.cases,'heldout')
        with self.assertRaises(ValueError):quality.prepare(self.folder/'pack',self.cases,'heldout')
        with self.assertRaises(ValueError):quality.compare(self.plan,self.human|{'pack_sha256':'0'*64},self.model)
        (self.folder/'pack/rubric.md').write_text('Changed guidance')
        with self.assertRaisesRegex(ValueError,'changed_pack_rubric'):quality.read_pack(self.folder/'pack')

    def test_changed_source_code_and_manifest_or_calibration_population_are_rejected(self):
        changed=deepcopy(self.plan);changed['cases']=changed['cases'][1:]
        with self.assertRaisesRegex(ValueError,'changed_pack_manifest'):quality.compare(changed,self.human,self.model)
        changed=deepcopy(self.plan);changed['script_sha256']='0'*64;changed['pack_sha256']=digest({k:v for k,v in changed.items() if k!='pack_sha256'})
        with self.assertRaisesRegex(ValueError,'changed_evaluator_code'):quality.compare(changed,self.human,self.model)
        changed=quality.plan();changed['cases']=changed['cases'][1:];changed['pack_sha256']=digest({k:v for k,v in changed.items() if k!='pack_sha256'})
        with self.assertRaisesRegex(ValueError,'changed_calibration_roster'):quality.validate_plan(changed)

    def test_cli_prepare_and_pending_comparison_create_private_exclusive_artifacts(self):
        with offline_guard() as attempts,redirect_stdout(StringIO()):
            self.assertEqual(quality.main(['prepare','--output-dir',str(self.folder/'pack')]),0)
            self.assertEqual(quality.main(['compare','--pack',str(self.folder/'pack'),'--output-dir',str(self.folder/'report')]),0)
            self.assertEqual(quality.main(['compare','--pack',str(self.folder/'pack'),'--output-dir',str(self.folder/'report')]),2)
        self.assertFalse(any(attempts.values()))
        report=quality.load(self.folder/'report/report.json')
        self.assertEqual(report['expected_cases'],6);self.assertEqual(len(report['missing_model_cases']),6)
        self.assertEqual(report['comparison_status'],'labels_pending');self.assertIsNone(report['metrics'])
        self.assertEqual((self.folder/'report/report.json').stat().st_mode&0o777,0o600)

    def test_cli_checks_every_copied_review_clip_before_accepting_comparison(self):
        pack=self.folder/'pack';plan=quality.prepare(pack)
        human=quality.load(pack/'human-labels.json');model=quality.load(pack/'model-results.json')
        human.update(reviewer_id='authored-media-binding-oracle',independent_of_model_outputs=True)
        model['execution_provenance']='authored_fixture'
        for row in human['cases']:
            row.update(result={'status':'no_match','scenes':[]},playback_reviewed=True,
                evidence_note='Authored transport fixture; not an actual quality label.')
        for row in model['cases']:row['result']={'status':'no_match','scenes':[]}
        (pack/'human-labels.json').write_text(json.dumps(human))
        (pack/'model-results.json').write_text(json.dumps(model))
        copies=[pack/'review-media'/(case['id']+'.mp4') for case in plan['cases']]
        originals=[copy.read_bytes() for copy in copies]
        with offline_guard() as attempts:
            with redirect_stdout(StringIO()):
                self.assertEqual(quality.main(['compare','--pack',str(pack),'--output-dir',str(self.folder/'intact')]),0)
            report=quality.load(self.folder/'intact/report.json')
            self.assertEqual(report['comparison_status'],'complete')
            self.assertEqual(report['metrics']['case_status'],{'agree':6,'expected':6})
            for index,copy in enumerate(copies):
                for change in ('replaced','missing','empty','symlink'):
                    with self.subTest(case=plan['cases'][index]['id'],change=change):
                        output=self.folder/(str(index)+'-'+change);stdout=StringIO()
                        try:
                            if change=='replaced':copy.write_bytes(originals[(index+1)%len(copies)])
                            elif change=='empty':copy.write_bytes(b'')
                            else:
                                copy.unlink()
                                if change=='symlink':copy.symlink_to(plan['cases'][index]['source']['path'])
                            # The authored originals still match: only the reviewer-facing copy changed.
                            source=plan['cases'][index]['source']
                            self.assertEqual(sha256(Path(source['path']).read_bytes()).hexdigest(),source['sha256'])
                            with redirect_stdout(stdout):
                                code=quality.main(['compare','--pack',str(pack),'--output-dir',str(output)])
                            self.assertEqual(code,2)
                            self.assertEqual(json.loads(stdout.getvalue()),{'error':'changed_pack_review_media','quality_acceptance':'withheld'})
                            self.assertFalse(output.exists())
                        finally:
                            if copy.exists() or copy.is_symlink():copy.unlink()
                            copy.write_bytes(originals[index])
        self.assertFalse(any(attempts.values()))

    def test_duplicate_json_keys_do_not_silently_replace_original_rosters(self):
        path=self.folder/'duplicate.json';path.write_text('{"cases":[],"cases":[1]}')
        with self.assertRaisesRegex(ValueError,'duplicate_json_key'):quality.load(path)
