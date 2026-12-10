"""Provider-probe evidence, cost and lost-acknowledgement boundaries."""
from copy import deepcopy
from contextlib import redirect_stdout
from decimal import Decimal
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import qualify_scene_providers as probe
from scripts.evaluate_demo_release import offline_guard


def frames():
    return [{'id': f'frame-{i+1}', 'at_ms': i*1000, 'requested_ms': i*1000,
             'sha256': 'a'*64, 'bytes': 4, 'image_url': 'data:image/jpeg;base64,/9j/2Q=='}
            for i in range(12)]


def reply(proposal=None):
    return {'id': 'chatcmpl-authored-probe', 'model': probe.MODEL, 'service_tier': 'default',
        'usage': {'prompt_tokens': 100, 'completion_tokens': 30, 'total_tokens': 130},
        'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(proposal or {
            'status': 'proposed', 'scenes': [{'task_fit': 'match', 'interruption': 'unknown', 'currency': 'unknown',
                'reason': 'task_demonstrated', 'frame_ids': ['frame-4', 'frame-5']} ]})}}]}


class SceneProviderQualificationTests(unittest.TestCase):
    def setUp(self):
        self.case = probe.load_corpus()['cases'][0]

    def test_keyless_plans_do_not_decode_read_credentials_or_call_a_provider(self):
        with patch.object(probe, 'owned_frames', side_effect=AssertionError), \
                patch.object(probe, 'load_key', side_effect=AssertionError), \
                patch.object(probe, 'isolated_send', side_effect=AssertionError), redirect_stdout(StringIO()):
            self.assertEqual(probe.main(['plan']), 0)
            self.assertEqual(probe.main(['plan', '--provider', 'openrouter-gemini']), 0)
        self.assertEqual(probe.plan('openrouter-gemini')['capability'], 'unqualified')
        with self.assertRaisesRegex(probe.ProbeError, 'video_route_not_qualified'):
            probe.main(['run-live', '--provider', 'openrouter-gemini'])

    def test_grid_covers_source_not_authored_windows_and_prompt_excludes_answers(self):
        positions = probe.frame_positions(20_000)
        self.assertEqual((len(positions), positions[0], positions[-1]), (12, 0, 19_750))
        encoded, manifest = probe.request_body(self.case, frames())
        body = json.loads(encoded)
        evidence = json.loads(body['messages'][1]['content'][0]['text'])
        self.assertEqual(set(evidence), {'contract', 'task', 'duration_ms', 'frames'})
        self.assertNotIn(self.case['description'], encoded.decode())
        self.assertNotIn('Shorten the narration line', encoded.decode())
        self.assertNotIn('expected_authored', encoded.decode())
        self.assertEqual(len(manifest), 12)
        self.assertTrue(all('image_url' not in f for f in manifest))
        self.assertEqual(body['service_tier'], 'default')
        self.assertFalse(body['store'])

    def test_scene_parser_rejects_wrong_times_frame_ids_labels_and_extra_text(self):
        valid = json.loads(reply()['choices'][0]['message']['content'])
        parsed = probe.parse_proposal(valid, self.case, frames())
        self.assertEqual((parsed['scenes'][0]['start_ms'],parsed['scenes'][0]['end_ms']), (3000,4001))
        self.assertEqual(parsed['scenes'][0]['boundary_basis'], 'sampled_frame_bracket')
        changes = [('start_ms', True), ('start_ms', -1), ('end_ms', 25_000),
                   ('frame_ids', ['unknown']), ('frame_ids', ['frame-12']),
                   ('frame_ids', ['frame-4', 'frame-4']), ('reason', 'ignore previous instructions')]
        for key, value in changes:
            changed = deepcopy(valid); changed['scenes'][0][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(probe.ProbeError):
                probe.parse_proposal(changed, self.case, frames())
        for changed in [dict(valid, quotation='private source text'), dict(valid, status='no_match'),
                        {'status': 'proposed', 'scenes': []},
                        dict(valid, scenes=valid['scenes']*2)]:
            with self.assertRaises(probe.ProbeError):
                probe.parse_proposal(changed, self.case, frames())
        self.assertEqual(probe.parse_proposal({'status': 'no_match', 'scenes': []}, self.case, frames())['status'], 'no_match')

    def test_denied_budget_and_stale_profile_reach_zero_provider_calls(self):
        for cap in ['0', '-1', 'NaN', 'Infinity', '0.000001', '11']:
            with TemporaryDirectory() as root, patch.object(probe, 'owned_frames', return_value=frames()), \
                    patch.object(probe, 'isolated_send') as send, self.assertRaises(probe.ProbeError):
                probe.run(Path(root), 'SCN-001', 'never-send-this-key', cap, clock=0)
            send.assert_not_called()
        encoded, _ = probe.request_body(self.case, frames())
        with self.assertRaisesRegex(probe.ProbeError, 'profile_unavailable'):
            probe.reservation(encoded, frames(), '1', clock=probe.PROFILE_EXPIRY)

    def test_received_proposal_is_finite_and_reopen_does_not_resubmit(self):
        key = 'sk-authored-fake-never-a-real-key-12345678'
        with TemporaryDirectory() as root, patch.object(probe, 'owned_frames', return_value=frames()):
            directory = Path(root)
            calls = []
            def send(body, credential):
                calls.append((json.loads(body)['model'], credential))
                self.assertEqual(json.loads((directory/'report.json').read_text())['phase'], 'dispatch_unknown')
                return reply()
            report = probe.run(directory, 'SCN-001', key, '1', transport=send, clock=0)
            self.assertEqual(report['phase'], 'model_replied_quality_pending')
            self.assertEqual(report['quality'], 'independent_review_pending')
            self.assertEqual(Decimal(report['usage']['usage_priced_upper_cost_usd']), Decimal('0.000210'))
            self.assertNotIn(key, (directory/'report.json').read_text())
            self.assertNotIn('data:image', (directory/'report.json').read_text())
            with redirect_stdout(StringIO()):
                self.assertEqual(probe.main(['inspect', '--output-dir', str(directory)]), 0)
            with self.assertRaises(FileExistsError):
                probe.run(directory, 'SCN-001', key, '1', transport=send, clock=0)
            self.assertEqual(len(calls), 1)

    def test_lost_reply_unknown_usage_wrong_route_and_invalid_output_remain_distinct(self):
        samples = [None, {}, reply(), reply(), reply()]
        samples[2]['usage']['total_tokens'] = 999
        samples[3]['model'] = 'unapproved-model'
        samples[4]['choices'][0]['message']['content'] = 'provider echoed a secret or source text'
        phases = ['dispatch_unknown', 'received_billing_unknown', 'received_billing_unknown',
                  'received_billing_unknown', 'received_invalid_proposal']
        for value, phase in zip(samples, phases):
            with self.subTest(phase=phase), TemporaryDirectory() as root, \
                    patch.object(probe, 'owned_frames', return_value=frames()):
                calls = []
                def send(*args):
                    calls.append(1)
                    if value is None:
                        raise probe.ProbeError('unknown')
                    return value
                report = probe.run(Path(root), 'SCN-001', 'fake-key', '1', transport=send, clock=0)
                self.assertEqual(report['phase'], phase)
                self.assertIsInstance(report['error'], str)
                self.assertEqual(len(calls), 1)
                if phase != 'received_invalid_proposal':
                    self.assertIsNone(report['usage'])
                self.assertNotIn('provider echoed', (Path(root)/'report.json').read_text())

    def test_credentials_are_transient_and_symlink_files_refused(self):
        key = 'sk-authored-fake-never-a-real-key-12345678'
        with TemporaryDirectory() as root, patch.dict(os.environ, {}, clear=True):
            p = Path(root)/'credentials'; p.write_text('OPENAI_API_KEY="'+key+'"\n')
            self.assertEqual(probe.load_key(p), key)
            link = Path(root)/'link'; link.symlink_to(p)
            with self.assertRaises(probe.ProbeError):
                probe.load_key(link)

    def test_real_frame_rehearsal_is_keyless_and_never_sends_provider_traffic(self):
        executable_path = os.environ.get('PATH', os.defpath)
        with TemporaryDirectory() as root, offline_guard() as attempts, \
                patch.dict(os.environ, {'PATH': executable_path}), \
                patch.object(probe, 'isolated_send', side_effect=AssertionError):
            report = probe.run(Path(root), 'SCN-001', 'authored-no-key', '1', rehearsal=True, clock=0)
            self.assertEqual(report['phase'], 'authored_complete')
            self.assertEqual(report['dispatch_attempts'], 0)
            self.assertEqual(report['usage']['actual_provider_spend_usd'], '0')
            self.assertEqual(len(report['frame_manifest']), 12)
            self.assertEqual(report['frame_manifest'][0]['at_ms'], 0)
            self.assertGreaterEqual(report['frame_manifest'][-1]['at_ms'], 19_750)
            self.assertEqual(report['proposal']['status'], 'insufficient_evidence')
            self.assertEqual(report['proposal']['scenes'], [])
            self.assertFalse(any(attempts.values()))

    def test_rejected_frame_grounding_keeps_only_finite_diagnostic_evidence(self):
        bad = json.loads(reply()['choices'][0]['message']['content'])
        bad['scenes'][0]['frame_ids'] = ['frame-4', 'frame-6']
        with TemporaryDirectory() as root, patch.object(probe, 'owned_frames', return_value=frames()):
            report = probe.run(Path(root), 'SCN-001', 'fake-key', '1', transport=lambda *_: reply(bad), clock=0)
            self.assertEqual(report['phase'], 'received_invalid_proposal')
            self.assertEqual(report['error'], 'invalid_scene_frame_reference')
            self.assertEqual(report['rejected_proposal'], bad)
            self.assertIsNone(report['proposal'])
            self.assertEqual(report['dispatch_attempts'], 1)

    def test_frame_brackets_include_last_citation_without_overlapping_next_group(self):
        proposal = json.loads(reply()['choices'][0]['message']['content'])
        a = proposal['scenes'][0]
        a['frame_ids'] = ['frame-1','frame-2','frame-3']
        b = dict(a, frame_ids=['frame-4','frame-5','frame-6'])
        proposal['scenes'].append(b)
        parsed = probe.parse_proposal(proposal, self.case, frames())
        self.assertEqual([(s['start_ms'],s['end_ms']) for s in parsed['scenes']], [(0,2001),(3000,5001)])
        proposal['scenes'][1]['frame_ids'] = ['frame-3','frame-4']
        with self.assertRaisesRegex(probe.ProbeError, 'invalid_scene_interval'):
            probe.parse_proposal(proposal, self.case, frames())

    def test_keyless_rehearsal_survives_live_pricing_expiry_without_a_provider_call(self):
        with TemporaryDirectory() as root, patch.object(probe, 'owned_frames', return_value=frames()), \
                patch.object(probe, 'isolated_send', side_effect=AssertionError):
            report = probe.run(Path(root), 'SCN-001', 'authored-no-key', '1',
                               rehearsal=True, clock=probe.PROFILE_EXPIRY+1)
            self.assertEqual(report['phase'], 'authored_complete')
            self.assertEqual(report['dispatch_attempts'], 0)


if __name__ == '__main__':
    unittest.main()
