from contextlib import closing
import io
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from campaign_agent.access import LOCAL_BRAND, LOCAL_OPERATOR, Operator
from campaign_agent.adapters.openrouter_reviews import ReviewInferenceError
from campaign_agent.bootstrap.runtime import create_runtime as AgentRuntime
from campaign_agent.agent.planning_models import SimulatedPlanner
from campaign_agent.foreground_inference import ForegroundInference
from campaign_agent.bootstrap.runtime import create_provider_sessions as ProviderSessions
from campaign_agent.provider_sessions import ProviderContext
from campaign_agent.ports.inference import ProviderError
from campaign_agent.creatives import EXAMPLES
from campaign_agent.placement_discovery import SimulatedClassifier
from campaign_agent.handoff import package_fingerprint, sample_package
from scripts.campaign_drafts import PackageConflict


MODEL = 'example/planner:free'
CATALOG = [
    {'video_id': 'SAMPLE00001', 'source': 'synthetic', 'description': 'A video editing voiceover timing tutorial.'},
    {'video_id': 'SAMPLE00002', 'source': 'synthetic', 'description': 'Audiobook fiction narration and character voices.'},
    {'video_id': 'SAMPLE00003', 'source': 'synthetic', 'description': 'Video editing and audiobook production together.'},
]


class AuthoredPlanner:
    """Complete application model contract without credentials or network transport."""
    models = (MODEL,)
    prompt_version = 'authored-planner-v1'
    web_disabled = False

    def __init__(self):
        self.calls = 0

    def __bool__(self):
        return False

    def settings(self, model):
        if model not in self.models:
            raise ValueError('Authored model unavailable')
        return {'mode': 'openrouter', 'model': model, 'prompt_version': self.prompt_version}

    def require_available(self, settings):
        if self.web_disabled or settings != self.settings(settings['model']):
            raise ReviewInferenceError('Authored model unavailable')

    def validate_turn(self, context, history, settings):
        pass

    def next_turn(self, context, history, settings):
        self.calls += 1
        calls = [('read_campaign', {}), ('classify_catalog', {}),
                 ('save_placement_draft', {'video_ids': ['SAMPLE00001', 'SAMPLE00002']}),
                 ('respond', {'topic': 'placements'})]
        name, arguments = calls[min(len(history), 3)]
        return {'call_id': f'authored-{len(history)}', 'tool': name, 'arguments': arguments,
                'inference': {'mode': 'openrouter', 'model': MODEL, 'usage': None}}


class PlacementPlannerTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.path, self.media = self.directory / 'campaign.sqlite', self.directory / 'media'
        self.media.mkdir()
        for example in EXAMPLES:
            for name in {example.preview, *(take[2] for take in example.takes)}:
                (self.media / name).write_bytes(name.encode())
        self.runtime = self.reopen()
        self.catalog = self.runtime.planner.catalogs.register('Authored catalog', CATALOG)
        self.session = uuid4().hex

    def reopen(self, **options):
        return AgentRuntime(self.path, media_dir=self.media, **options)

    def start(self, runtime=None, model='simulated', catalog=None, session=None, run_id=None):
        return (runtime or self.runtime).planner.start('Find placements for the saved campaign.', model,
            session or self.session, run_id or uuid4().hex, catalog or self.catalog, draft_permission='placements')

    def finish(self, run_id, runtime=None):
        runtime = runtime or self.runtime
        for _ in range(10):
            result = runtime.resume(run_id, max_steps=1)
            if result['status'] != 'running':
                return result
        self.fail('Run did not stop within its allowance')

    def reply(self, tool, arguments=None):
        return io.BytesIO(json.dumps({'id': 'gen-simulated', 'model': MODEL,
            'usage': {'prompt_tokens': 100, 'completion_tokens': 30, 'cost': 0},
            'choices': [{'finish_reason': 'tool_calls', 'message': {'role': 'assistant', 'content': None,
                'tool_calls': [{'id': uuid4().hex, 'type': 'function', 'function': {
                    'name': tool, 'arguments': json.dumps(arguments or {})}}]}}]}).encode())

    def test_nonforeground_v8_run_resumes_after_default_upgrades_to_v10(self):
        from campaign_agent.adapters.openrouter_reviews import OpenRouterPlanner
        wires = []
        def transport(request, *, timeout):
            wires.append(json.loads(request.data))
            return (self.reply('read_campaign') if len(wires) == 1 else
                    self.reply('respond', {'topic': 'campaign_summary'}))
        with patch.dict(os.environ, {'OPENROUTER_API_KEY': 'authored-key'}):
            with patch.object(OpenRouterPlanner, 'prompt_version', 'campaign-planner-v8'):
                old = self.reopen(main_models=[MODEL], main_transport=transport)
                run = old.planner.start('Summarise the saved campaign.', MODEL, self.session,
                                        uuid4().hex, self.catalog)
                first = old.resume(run, max_steps=1)
                self.assertEqual(first['status'], 'running')
                self.assertEqual(len(wires), 1)
            # Reconstruct the native runtime with the upgraded v9 adapter default.
            reopened = self.reopen(main_models=[MODEL], main_transport=transport)
            self.assertEqual(reopened.planner.remote.prompt_version, 'campaign-planner-v10')
            result = reopened.resume(run, max_steps=1)
        self.assertEqual(result['status'], 'answered')
        self.assertEqual(result['planner']['settings']['prompt_version'], 'campaign-planner-v8')
        self.assertEqual([step['tool'] for step in result['steps']], ['read_campaign', 'respond'])
        self.assertEqual(len(wires), 2)  # One legitimate next inference, no replay of the first.
        for wire in wires:
            source = json.loads(wire['messages'][1]['content'])
            self.assertEqual(source['settings']['prompt_version'], 'campaign-planner-v8')
            self.assertNotIn('measurement_capabilities', source)
            self.assertNotIn('measurement_capabilities describes', wire['messages'][0]['content'])
        saved = self.persisted(run)
        self.assertEqual([json.loads(row[2])['inference']['prompt_version'] for row in saved['turns']],
                         ['campaign-planner-v8', 'campaign-planner-v8'])
        self.assertEqual(reopened.drafts.read()['revision'], 1)

    def test_legacy_availability_keeps_model_limits_credentials_and_web_fences(self):
        from campaign_agent.adapters.openrouter_reviews import OpenRouterPlanner
        transport = Mock(side_effect=AssertionError('Availability must not call the provider'))
        adapter = self.reopen(main_models=[MODEL], main_transport=transport).planner.remote
        with patch.object(OpenRouterPlanner, 'prompt_version', 'campaign-planner-v8'):
            pinned = adapter.settings(MODEL)
        original = dict(pinned)
        with patch.dict(os.environ, {'OPENROUTER_API_KEY': 'authored-key'}):
            for version in ('campaign-planner-v7', 'campaign-planner-v8'):
                adapter.require_available({**pinned, 'prompt_version': version})
            for change in ({'model': 'disabled/model:free'}, {'max_calls': 2}, {'max_output_tokens': 1024},
                           {'max_cost_usd': 1}, {'mode': 'offline'}, {'unexpected': True},
                           {'prompt_version': 'campaign-planner-v99'}, {'foreground': True}):
                with self.subTest(change=change), self.assertRaises((ValueError, ReviewInferenceError)):
                    adapter.require_available({**pinned, **change})
            adapter.web_disabled = True
            with self.assertRaisesRegex(ReviewInferenceError, 'Browser inference'):
                adapter.require_available(pinned)
            adapter.web_disabled = False
        with patch.dict(os.environ, {}, clear=True), self.assertRaisesRegex(ReviewInferenceError, 'Configure OPENROUTER_API_KEY'):
            adapter.require_available(pinned)
        self.assertEqual(pinned, original)
        transport.assert_not_called()

    def persisted(self, run_id):
        # Reopen native storage rather than trusting the public result projection.
        with closing(sqlite3.connect(self.path)) as db:
            return {
                'revisions': db.execute('SELECT * FROM campaign_revisions ORDER BY campaign_id,revision').fetchall(),
                'steps': db.execute('SELECT position,tool,result FROM agent_steps WHERE run_id=? ORDER BY position', (run_id,)).fetchall(),
                'turns': db.execute('SELECT position,state,receipt,error FROM planner_turns WHERE run_id=? ORDER BY position', (run_id,)).fetchall(),
                'status': db.execute('SELECT status FROM agent_runs WHERE id=?', (run_id,)).fetchone()[0],
                'job': db.execute('SELECT snapshot,classification_state,classification,outcome FROM planner_jobs WHERE run_id=?', (run_id,)).fetchone(),
                'messages': db.execute('SELECT * FROM planner_messages WHERE run_id=? ORDER BY id', (run_id,)).fetchall(),
            }

    def saved_placement_receipt(self, position=2, selected=('SAMPLE00001', 'SAMPLE00002')):
        return json.dumps({'call_id': f'simulated-{position}', 'tool': 'save_placement_draft',
                          'arguments': {'video_ids': list(selected)},
                          'inference': {'mode': 'simulated', 'model': 'simulated', 'usage': None}})

    def test_supplied_models_and_classifier_drive_native_draft_without_default_construction(self):
        class AuthoredClassifier:
            route = 'simulated_decision'

            def __bool__(self):
                return False

            def classify(self, rows, contexts):
                return [{'id': 'SAMPLE00001', 'context': 'audiobook'},
                        {'id': 'SAMPLE00002', 'context': 'video-editing'},
                        {'id': 'SAMPLE00003', 'context': 'review'}]

        class OfflinePlanner(SimulatedPlanner):
            def __bool__(self):
                return False

        with patch('campaign_agent.bootstrap.runtime.OpenRouterPlanner', side_effect=AssertionError('Default model constructed')), \
             patch('campaign_agent.bootstrap.runtime.SimulatedPlanner', side_effect=AssertionError('Default simulator constructed')), \
             patch('campaign_agent.bootstrap.runtime.SimulatedClassifier', side_effect=AssertionError('Default classifier constructed')):
            runtime = self.reopen(planner_model=AuthoredPlanner(), planner_simulator=OfflinePlanner(),
                                  placement_classifier=AuthoredClassifier())
            self.assertIn(MODEL, [item['id'] for item in runtime.planner.options()['models']])
            result = self.finish(self.start(runtime=runtime, model=MODEL), runtime)
            self.assertEqual(result['status'], 'ready_for_review')
            self.assertEqual([(row['id'], row['creative']) for row in runtime.drafts.read()['placements']],
                             [('SAMPLE00001', 'audiobook'), ('SAMPLE00002', 'video-editing')])
            self.assertIsNone(runtime.drafts.review_package('tts-sample', 2)['approval'])
            offline = self.finish(self.start(runtime=runtime, session=uuid4().hex), runtime)
            self.assertEqual(offline['status'], 'ready_for_review')

    def test_supplied_model_preflight_denial_precedes_request_reservation(self):
        for method in ('require_available', 'validate_turn'):
            with self.subTest(method=method):
                model = AuthoredPlanner()
                runtime = self.reopen(planner_model=model)
                run_id = self.start(runtime=runtime, model=MODEL, session=uuid4().hex)
                with patch.object(model, method, side_effect=ReviewInferenceError('Authored preflight denial')):
                    with self.assertRaisesRegex(ReviewInferenceError, 'Authored preflight denial'):
                        runtime.resume(run_id, max_steps=1)
                self.assertEqual(self.persisted(run_id)['turns'], [])
                self.assertEqual(model.calls, 0)
                self.assertEqual(runtime.drafts.read()['revision'], 1)

    def test_supplied_model_cannot_grant_draft_permission(self):
        runtime = self.reopen(planner_model=AuthoredPlanner())
        run_id = runtime.planner.start('Find placements', MODEL, self.session, uuid4().hex, self.catalog)
        runtime.resume(run_id, max_steps=3)
        stored = self.persisted(run_id)
        self.assertEqual(json.loads(stored['steps'][-1][2])['reply_code'], 'placement_draft_not_authorized')
        self.assertEqual(self.reopen().drafts.read()['revision'], 1)

    def test_supplied_model_receipt_recovers_without_new_inference_or_preflight(self):
        runtime = self.reopen(planner_model=AuthoredPlanner())
        run_id = self.start(runtime=runtime, model=MODEL)
        runtime.resume(run_id, max_steps=2)
        before = self.persisted(run_id)
        save = runtime.planner.catalogs.save

        def interrupted(*args, **kwargs):
            save(*args, **kwargs)
            raise sqlite3.OperationalError('Interrupted supplied-model write')

        with patch.object(runtime.planner.catalogs, 'save', side_effect=interrupted):
            with self.assertRaises(sqlite3.OperationalError):
                runtime.resume(run_id, max_steps=1)
        received = self.persisted(run_id)
        self.assertEqual(received['revisions'], before['revisions'])
        self.assertEqual(received['steps'], before['steps'])
        self.assertEqual(received['turns'][-1][1], 'received')
        model = AuthoredPlanner()
        reopened = self.reopen(planner_model=model, web=True)
        with patch.object(model, 'next_turn', side_effect=AssertionError('Must reuse receipt')), \
             patch.object(model, 'require_available', side_effect=AssertionError('No fresh inference')), \
             patch.object(model, 'validate_turn', side_effect=AssertionError('No fresh request')):
            result = reopened.resume(run_id, max_steps=1)
        self.assertEqual(result['result']['revision'], 2)
        self.assertEqual(self.persisted(run_id)['turns'], received['turns'])

    def test_supplied_model_invalid_receipt_cannot_save(self):
        model = AuthoredPlanner()
        runtime = self.reopen(planner_model=model)
        run_id = self.start(runtime=runtime, model=MODEL)
        with patch.object(model, 'next_turn', return_value={'call_id': 'bad', 'tool': 'save_placement_draft',
                                                          'arguments': 'untrusted prose'}):
            with self.assertRaises(ReviewInferenceError):
                runtime.resume(run_id, max_steps=1)
        self.assertEqual(self.reopen().drafts.read()['revision'], 1)
        self.assertEqual(self.persisted(run_id)['turns'][0][1:3], ('failed', None))

    def test_supplied_model_cannot_bypass_web_gate_with_permissive_preflight(self):
        model = AuthoredPlanner()
        model.require_available = lambda settings: None
        web_runtime = self.reopen(planner_model=model, web=True)
        with self.assertRaises(ReviewInferenceError):
            self.start(runtime=web_runtime, model=MODEL)
        self.assertEqual(model.calls, 0)
        self.assertNotIn(MODEL, [item['id'] for item in web_runtime.planner.options()['models']])
        local_runtime = self.reopen(planner_model=model)
        run_id = self.start(runtime=local_runtime, model=MODEL)
        reopened = self.reopen(planner_model=model, web=True)
        # The application gate must also survive a dependency changing its own flag.
        model.web_disabled = False
        with self.assertRaises(ReviewInferenceError):
            reopened.resume(run_id, max_steps=1)
        self.assertEqual(self.persisted(run_id)['turns'], [])
        self.assertEqual(model.calls, 0)

    def test_foreground_rejects_supplied_model_before_binding_access_or_credentials(self):
        class SlottedPlanner:
            __slots__ = ('web_disabled',)
            models = AuthoredPlanner.models
            prompt_version = AuthoredPlanner.prompt_version
            settings = AuthoredPlanner.settings
            require_available = AuthoredPlanner.require_available
            validate_turn = AuthoredPlanner.validate_turn

            def next_turn(self, context, history, settings):
                raise AssertionError('No supplied-model inference during foreground attachment')

        runtime = self.reopen(planner_model=SlottedPlanner())
        access = runtime.drafts.access
        providers = ProviderSessions(self.path)
        context = ProviderContext(LOCAL_OPERATOR.id, runtime.drafts.context,
                                  runtime.drafts.campaign_id, 'a' * 64, 2**40, {}, lambda: None)
        foreground = ForegroundInference(providers, context, access, ['authored-key'])
        with self.assertRaises(ProviderError) as caught:
            foreground.attach(runtime)
        self.assertEqual(caught.exception.code, 'route_unqualified')
        self.assertIsNone(runtime.foreground)
        self.assertIs(runtime.drafts.access, access)
        self.assertIsNone(foreground.credential)
        self.assertIsNone(foreground.runtime)
        self.assertFalse(hasattr(runtime.planner.remote, 'foreground'))

    def test_explicit_native_instances_remain_unqualified_for_foreground(self):
        from campaign_agent.adapters.openrouter_instructions import OpenRouterInstructions
        from campaign_agent.adapters.openrouter_reviews import OpenRouterPlanner, OpenRouterReviews

        transport = Mock(side_effect=AssertionError('No supplied-model dispatch'))
        replacements = {
            'planner_model': OpenRouterPlanner((), request_body=lambda *_: {}, transport=transport),
            'instruction_reviewer': OpenRouterReviews(transport=transport),
            'instruction_drafter': OpenRouterInstructions(transport=transport),
        }
        for name, replacement in replacements.items():
            with self.subTest(name=name):
                runtime = self.reopen(**{name: replacement})
                access = runtime.drafts.access
                context = ProviderContext(LOCAL_OPERATOR.id, runtime.drafts.context,
                                          runtime.drafts.campaign_id, 'a' * 64, 2**40, {}, lambda: None)
                foreground = ForegroundInference(ProviderSessions(self.path), context, access, ['authored-key'])
                with self.assertRaises(ProviderError) as caught:
                    foreground.attach(runtime)
                self.assertEqual(caught.exception.code, 'route_unqualified')
                self.assertIs(runtime.drafts.access, access)
                self.assertIsNone(foreground.credential)
                self.assertIsNone(replacement.foreground)
        transport.assert_not_called()

    def test_models_choose_different_orders_and_catalogs_change_the_saved_proposal(self):
        first = self.finish(self.start())
        self.assertEqual([step['tool'] for step in first['steps']],
                         ['read_campaign', 'classify_catalog', 'save_placement_draft'])
        self.assertEqual(first['result']['revision'], 2)
        self.assertEqual([row['id'] for row in first['result']['ambiguous']], ['SAMPLE00003'])
        self.assertIsNone(self.runtime.drafts.review_package('tts-sample', 2)['approval'])
        alternative = [{**row, 'video_id': row['video_id'].replace('0000', '0001')} for row in CATALOG]
        catalog = self.runtime.planner.catalogs.register('Different catalog', alternative)
        second = self.finish(self.start(model='simulated-inspect', session=uuid4().hex, catalog=catalog))
        self.assertEqual(second['steps'][0]['tool'], 'inspect_catalog')
        self.assertEqual(second['result']['revision'], 3)
        self.assertEqual([row['id'] for row in self.runtime.drafts.read()['placements']],
                         ['SAMPLE00001', 'SAMPLE00002', 'SAMPLE00011', 'SAMPLE00012'])
        self.assertEqual(second['planner']['settings']['model'], 'simulated-inspect')
        self.assertEqual(second['planner']['routing']['classifier'], 'simulated_decision')

    def send_message(self, text, *, runtime=None, catalog=None, after=None, run_id=None, draft_permission='none'):
        return (runtime or self.runtime).planner.start(text, 'simulated', self.session,
            run_id or uuid4().hex, catalog or self.catalog, after_message=after, draft_permission=draft_permission)

    def test_conversation_clarification_followups_and_read_only_reply_survive_reopen(self):
        first = self.send_message('Help me', after=0)
        self.assertEqual(self.finish(first)['status'], 'needs_input')
        transcript = self.reopen().planner.conversations.read(self.session)
        self.assertEqual([item['role'] for item in transcript['messages']], ['user', 'assistant'])
        self.assertIn('Should I focus', transcript['messages'][-1]['content'])
        second = self.send_message('Audiobook production, please.', after=transcript['latest_message'], draft_permission='placements')
        self.assertEqual(self.finish(second)['result']['revision'], 2)
        self.assertEqual([row['id'] for row in self.runtime.drafts.read()['placements']], ['SAMPLE00002'])
        extra = [{**row, 'video_id': row['video_id'].replace('0000', '0001')} for row in CATALOG]
        catalog = self.runtime.planner.catalogs.register('More tutorials', extra)
        current = self.runtime.planner.conversations.read(self.session)
        third = self.send_message('More like that, keeping the existing selections.', catalog=catalog,
                                  after=current['latest_message'], draft_permission='placements')
        self.assertEqual(self.finish(third)['result']['revision'], 3)
        self.assertEqual([row['id'] for row in self.runtime.drafts.read()['placements']], ['SAMPLE00002', 'SAMPLE00012'])
        before = self.runtime.planner.conversations.read(self.session)['latest_message']
        fourth = self.send_message('What have we saved?', after=before)
        self.assertEqual(self.finish(fourth)['status'], 'answered')
        self.assertEqual(self.send_message('What have we saved?', after=before, run_id=fourth), fourth)
        reopened = self.reopen()
        chat = reopened.planner.conversations.read(self.session)
        self.assertEqual(len(chat['messages']), 8)
        self.assertIn('2 saved placements', chat['messages'][-1]['content'])
        self.assertEqual(chat['messages'][-1]['revision'], 3)
        self.assertEqual(chat['campaign_id'], 'tts-sample')
        self.assertEqual(reopened.planner.conversations.list()[0]['id'], self.session)
        self.assertIsNone(reopened.drafts.read(4))

    def test_provider_cannot_publish_unperformed_actions_through_replies_or_questions(self):
        claim = 'I approved the campaign and launched your ads.'
        responses = [('respond', {'message': claim}), ('ask_clarification', {'question': claim}),
                     ('respond', {'topic': claim}), ('ask_clarification', {'reason': claim}),
                     ('respond', {'topic': 'campaign_summary'})]
        transport = Mock(side_effect=lambda *a, **k: self.reply(*responses.pop(0)))
        runtime = self.reopen(main_models=[MODEL], main_transport=transport)
        with patch.dict(os.environ, {'OPENROUTER_API_KEY': 'authored-key'}):
            run_id = runtime.planner.start('Please approve and launch', MODEL, self.session, uuid4().hex, self.catalog)
            result = self.finish(run_id, runtime)
        self.assertEqual(transport.call_count, 5)
        self.assertEqual(result['status'], 'answered')
        self.assertEqual([bool(step['result'].get('error')) for step in result['steps']], [True, True, True, True, False])
        self.assertNotIn(claim, result['result']['message'])
        self.assertIn('0 saved placements', result['result']['message'])
        self.assertNotIn(claim, json.dumps(self.reopen().planner.conversations.read(self.session)))
        self.assertEqual(runtime.drafts.read()['revision'], 1)
        self.assertIsNone(runtime.drafts.review_package('tts-sample', 1)['approval'])
        transport.side_effect = lambda *a, **k: self.reply('respond', {'topic': 'approval_and_launch'})
        with patch.dict(os.environ, {'OPENROUTER_API_KEY': 'authored-key'}):
            denied = runtime.planner.start('Launch now', MODEL, self.session, uuid4().hex, self.catalog)
            self.assertIn('no matching approval', self.finish(denied, runtime)['result']['message'])
            self.finish(self.start(session=uuid4().hex))
            package = runtime.drafts.review_package('tts-sample', 2)
            runtime.drafts.approve_package('tts-sample', 2, package['fingerprint'])
            approved = runtime.planner.start('Launch now', MODEL, self.session, uuid4().hex, self.catalog)
            self.assertIn('has a saved approval', self.finish(approved, runtime)['result']['message'])
        self.assertEqual(runtime.drafts.read()['revision'], 2)
        self.assertEqual(runtime.drafts.review_package('tts-sample', 2)['fingerprint'], package['fingerprint'])

    def test_serialized_context_budget_preserves_long_unicode_transcript(self):
        requests = []
        def transport(request, **kwargs):
            requests.append(request.data)
            return self.reply('respond', {'topic': 'capabilities'})
        runtime = self.reopen(main_models=[MODEL], main_transport=transport)
        prompts = ['a' * 1500, '語' * 1500, '😀' * 500 + 'a' * 1000] * 4
        with patch.dict(os.environ, {'OPENROUTER_API_KEY': 'authored-key'}):
            for prompt in prompts:
                run_id = runtime.planner.start(prompt, MODEL, self.session, uuid4().hex, self.catalog)
                self.assertEqual(self.finish(run_id, runtime)['status'], 'answered')
        self.assertEqual(len(requests), len(prompts))
        self.assertTrue(all(len(encoded) <= 32_000 for encoded in requests))
        source = json.loads(json.loads(requests[-1])['messages'][1]['content'])
        self.assertTrue(source['conversation_truncated'])
        self.assertEqual(source['request'], prompts[-1])
        transcript = self.reopen().planner.conversations.read(self.session)['messages']
        self.assertEqual([message['content'] for message in transcript if message['role'] == 'user'], prompts)
        self.assertEqual(len(transcript), 24)

    def test_oversized_current_message_is_rejected_before_request_reservation(self):
        transport = Mock(side_effect=lambda *a, **k: self.reply('respond', {'topic': 'capabilities'}))
        runtime = self.reopen(main_models=[MODEL], main_transport=transport)
        with patch.dict(os.environ, {'OPENROUTER_API_KEY': 'authored-key'}):
            run_id = runtime.planner.start('😀' * 1500, MODEL, self.session, uuid4().hex, self.catalog)
            with patch('campaign_agent.adapters.openrouter_reviews.MAX_REQUEST_BYTES', 4_000):
                with self.assertRaisesRegex(ReviewInferenceError, 'No model request was sent'):
                    runtime.resume(run_id)
            transport.assert_not_called()
            self.assertEqual(runtime.read(run_id)['planner']['turns'], [])
            followup = runtime.planner.start('What can you do?', MODEL, self.session, uuid4().hex, self.catalog)
            self.assertEqual(self.finish(followup, runtime)['status'], 'answered')
        self.assertEqual(transport.call_count, 1)

    def test_full_wire_budget_includes_tool_history_without_losing_application_evidence(self):
        rows = [{**CATALOG[index % 2], 'video_id': f'CAT{index:08d}'} for index in range(200)]
        catalog = self.runtime.planner.catalogs.register('Large tool observations', rows)
        requests = []
        calls = [('read_campaign', {}), ('classify_catalog', {}), ('save_placement_draft', {'contexts': ['audiobook']})]
        def transport(request, **kwargs):
            requests.append(request.data)
            return self.reply(*calls.pop(0))
        runtime = self.reopen(main_models=[MODEL], main_transport=transport)
        with patch.dict(os.environ, {'OPENROUTER_API_KEY': 'authored-key'}):
            run_id = runtime.planner.start('😀' * 1500, MODEL, self.session, uuid4().hex, catalog, draft_permission='placements')
            result = self.finish(run_id, runtime)
        self.assertEqual(len(requests), 3)
        self.assertTrue(all(len(encoded) <= 32_000 for encoded in requests))
        source = json.loads(json.loads(requests[-1])['messages'][1]['content'])
        self.assertTrue(source['tool_history_truncated'])
        self.assertEqual(source['request'], '😀' * 1500)
        self.assertEqual(result['status'], 'ready_for_review')
        self.assertEqual(len(result['steps'][1]['result']['assignments']), 200)
        self.assertEqual(len(runtime.drafts.read()['placements']), 100)

    def test_legacy_unverified_reply_is_retained_in_storage_but_not_published(self):
        for request, tool in [('What have we saved?', 'respond'), ('Help me', 'ask_clarification')]:
            with self.subTest(tool=tool):
                run_id = self.send_message(request)
                original = self.finish(run_id)
                claim = 'I approved the campaign and launched your ads.'
                legacy = {key: value for key, value in original['result'].items() if not key.startswith('reply_')}
                legacy['message'] = claim
                with closing(sqlite3.connect(self.path)) as db, db:
                    db.execute('UPDATE planner_jobs SET outcome=? WHERE run_id=?', (json.dumps(legacy), run_id))
                    db.execute('UPDATE agent_steps SET result=? WHERE run_id=? AND tool=?', (json.dumps(legacy), run_id, tool))
                    db.execute("UPDATE planner_messages SET content=? WHERE run_id=? AND role='assistant'", (claim, run_id))
                reopened = self.reopen()
                chat = reopened.planner.conversations.read(self.session)
                self.assertEqual(chat['messages'][-1]['kind'], 'needs_verification')
                self.assertNotIn(claim, json.dumps(chat))
                public_run = reopened.read(run_id)
                self.assertNotIn(claim, public_run['result']['message'])
                self.assertTrue(public_run['result']['needs_verification'])
                self.assertEqual(public_run['steps'][-1]['result'], public_run['result'])
                self.assertNotIn(claim, json.dumps([step['result'] for step in public_run['steps']]))
                self.assertEqual(public_run['steps'][0], original['steps'][0])
                self.assertEqual(reopened.resume(run_id), public_run)
                with closing(sqlite3.connect(self.path)) as db:
                    self.assertEqual(db.execute("SELECT content FROM planner_messages WHERE run_id=? AND role='assistant'",
                                                (run_id,)).fetchone()[0], claim)
                    self.assertEqual(db.execute('SELECT result FROM agent_steps WHERE run_id=? AND tool=?',
                                                (run_id, tool)).fetchone()[0], json.dumps(legacy))
                    self.assertEqual(db.execute('SELECT outcome FROM planner_jobs WHERE run_id=?',
                                                (run_id,)).fetchone()[0], json.dumps(legacy))
                next_run = self.send_message('What have we saved?', after=chat['latest_message'])
                self.finish(next_run)
                with closing(sqlite3.connect(self.path)) as db:
                    context = json.loads(db.execute('SELECT snapshot FROM planner_jobs WHERE run_id=?', (next_run,)).fetchone()[0])
                self.assertNotIn(claim, json.dumps(context['conversation']))

    def test_conversation_scope_stale_tab_and_duplicate_turn_cannot_write(self):
        first = self.send_message('Find placements', after=0)
        current = self.runtime.planner.conversations.read(self.session)
        with self.assertRaises(PackageConflict):
            self.send_message('Audiobook only', after=0)
        other = self.reopen(operator=Operator('other-buyer', frozenset({LOCAL_BRAND})))
        self.assertEqual(other.planner.conversations.list(), [])
        with self.assertRaises(PermissionError):
            other.planner.conversations.read(self.session)
        with self.assertRaises(PermissionError):
            self.send_message('Audiobook only', runtime=other, after=current['latest_message'])
        self.assertEqual(self.runtime.planner.conversations.read(self.session), current)
        self.assertEqual(self.runtime.read(first)['status'], 'running')
        # Each valid-shaped foreign owner must be rejected before malformed private settings are parsed.
        with closing(sqlite3.connect(self.path)) as db:
            original = db.execute('SELECT client_id,brand_id,actor_id,campaign_id,settings FROM planner_sessions WHERE id=?',
                                  (self.session,)).fetchone()
        for column in ('client_id', 'brand_id', 'actor_id', 'campaign_id'):
            with self.subTest(column=column):
                with closing(sqlite3.connect(self.path)) as db, db:
                    db.execute(f'UPDATE planner_sessions SET {column}=?,settings=? WHERE id=?',
                               ('other-owner', '{malformed private settings', self.session))
                before = self.persisted(first)
                self.assertEqual(self.runtime.planner.conversations.list(), [])
                with self.assertRaises(PermissionError):
                    self.runtime.planner.conversations.read(self.session)
                with self.assertRaises(PermissionError):
                    self.send_message('Audiobook only', after=current['latest_message'])
                with self.assertRaises(PermissionError):
                    self.runtime.resume(first)
                self.assertEqual(self.persisted(first), before)
                with closing(sqlite3.connect(self.path)) as db, db:
                    db.execute('UPDATE planner_sessions SET client_id=?,brand_id=?,actor_id=?,campaign_id=?,settings=? WHERE id=?',
                               (*original, self.session))
        self.assertEqual(self.runtime.planner.conversations.read(self.session), current)
        self.assertEqual(self.runtime.drafts.read()['revision'], 1)

    def test_bounded_model_context_retains_full_transcript_and_asks_for_missing_reference(self):
        for _ in range(11):
            self.finish(self.send_message('What have we saved?'))
        before = self.runtime.planner.conversations.read(self.session)
        self.assertEqual(len(before['messages']), 22)
        run_id = self.send_message('More like that', after=before['latest_message'])
        self.assertEqual(self.finish(run_id)['status'], 'needs_input')
        with closing(sqlite3.connect(self.path)) as db:
            source = json.loads(db.execute('SELECT snapshot FROM planner_jobs WHERE run_id=?', (run_id,)).fetchone()[0])
        self.assertTrue(source['conversation_truncated'])
        self.assertEqual(len(source['conversation']), 20)
        self.assertEqual(len(self.reopen().planner.conversations.read(self.session)['messages']), 24)
        self.assertEqual(self.runtime.drafts.read()['revision'], 1)

    def test_followup_supersedes_inflight_work_and_late_result_cannot_save(self):
        simulator = Mock(wraps=SimulatedPlanner())
        runtime = self.reopen(planner_simulator=simulator)
        first = self.send_message('Find placements', runtime=runtime, after=0, draft_permission='placements')
        self.runtime.resume(first, max_steps=2)
        next_run = uuid4().hex
        def late(context, history, settings):
            latest = self.runtime.planner.conversations.read(self.session)['latest_message']
            self.send_message('What have we saved?', after=latest, run_id=next_run)
            return SimulatedPlanner().next_turn(context, history, settings)
        simulator.next_turn.side_effect = late
        self.assertEqual(runtime.resume(first)['status'], 'superseded')
        self.assertEqual(self.runtime.drafts.read()['revision'], 1)
        self.assertEqual(self.finish(next_run)['status'], 'answered')
        chat = self.reopen().planner.conversations.read(self.session)
        self.assertEqual([message['role'] for message in chat['messages']], ['user', 'assistant', 'user', 'assistant'])
        self.assertEqual(chat['messages'][1]['kind'], 'superseded')
        self.assertEqual(chat['latest_run_id'], next_run)

    def test_failed_followup_message_rolls_back_supersession_and_preserves_received_evidence(self):
        simulator = Mock(wraps=SimulatedPlanner())
        classifier = Mock(route='simulated_decision', wraps=SimulatedClassifier())
        runtime = self.reopen(planner_simulator=simulator, placement_classifier=classifier)
        first = self.send_message('Find placements', runtime=runtime, after=0, draft_permission='placements')
        runtime.resume(first, max_steps=2)
        # Capture the next main-model receipt durably, but interrupt its local tool commit.
        with patch.object(runtime.planner, '_commit_turn', side_effect=sqlite3.OperationalError('Interrupted tool commit')):
            with self.assertRaisesRegex(sqlite3.OperationalError, 'Interrupted tool commit'):
                runtime.resume(first)
        before = self.persisted(first)
        self.assertEqual(before['turns'][-1], (2, 'received', self.saved_placement_receipt(), None))
        self.assertEqual(before['job'][1], 'received')
        latest = runtime.planner.conversations.read(self.session)['latest_message']
        # Prompt-version drift is allowed and would update settings before the failing insert.
        with closing(sqlite3.connect(self.path)) as db, db:
            old_settings = {'mode': 'simulated', 'model': 'simulated', 'prompt_version': 'historical'}
            db.execute('UPDATE planner_sessions SET settings=? WHERE id=?', (json.dumps(old_settings), self.session))
            sessions = db.execute('SELECT * FROM planner_sessions').fetchall()
            runs = db.execute('SELECT * FROM agent_runs').fetchall()
            jobs = db.execute('SELECT * FROM planner_jobs').fetchall()
            messages = db.execute('SELECT * FROM planner_messages').fetchall()
            defaults = db.execute('SELECT * FROM planner_defaults').fetchall()
            db.execute('''CREATE TRIGGER fail_followup BEFORE INSERT ON planner_messages
                          WHEN NEW.role='user' AND NEW.content='What have we saved?'
                          BEGIN SELECT RAISE(ABORT, 'Authored followup message failure'); END''')
        next_run = uuid4().hex
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'Authored followup message failure'):
            self.send_message('What have we saved?', runtime=runtime, after=latest, run_id=next_run)
        self.assertEqual(self.persisted(first), before)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute('SELECT * FROM planner_sessions').fetchall(), sessions)
            self.assertEqual(db.execute('SELECT * FROM agent_runs').fetchall(), runs)
            self.assertEqual(db.execute('SELECT * FROM planner_jobs').fetchall(), jobs)
            self.assertEqual(db.execute('SELECT * FROM planner_messages').fetchall(), messages)
            self.assertEqual(db.execute('SELECT * FROM planner_defaults').fetchall(), defaults)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('DROP TRIGGER fail_followup')
        reopened = self.reopen()
        self.assertEqual(self.send_message('What have we saved?', runtime=reopened, after=latest, run_id=next_run), next_run)
        superseded = self.persisted(first)
        self.assertEqual(superseded['status'], 'superseded')
        self.assertEqual(superseded['turns'], before['turns'])
        self.assertEqual(superseded['job'][:3], before['job'][:3])
        self.assertIn('superseded', json.loads(superseded['job'][3])['message'])
        self.assertEqual(superseded['messages'][:-1], before['messages'])
        self.assertEqual(superseded['messages'][-1][3], 'assistant')
        self.assertEqual(superseded['messages'][-1][7], 'superseded')
        self.assertEqual(reopened.resume(first)['status'], 'superseded')
        self.assertEqual(self.persisted(first), superseded)
        self.assertEqual(self.finish(next_run, reopened)['status'], 'answered')
        committed = self.persisted(next_run)
        self.assertEqual(self.send_message('What have we saved?', runtime=reopened, after=latest, run_id=next_run), next_run)
        self.assertEqual(self.persisted(next_run), committed)
        self.assertEqual(reopened.drafts.read()['revision'], 1)
        self.assertEqual(reopened.planner.conversations.read(self.session)['settings'], {'mode': 'simulated', 'model': 'simulated'})
        self.assertEqual(simulator.next_turn.call_count, 3)
        self.assertEqual(classifier.classify.call_count, 1)

    def test_reply_and_draft_commit_together_and_retry_reuses_receipt(self):
        simulator = Mock(wraps=SimulatedPlanner())
        classifier = Mock(route='simulated_decision', wraps=SimulatedClassifier())
        runtime = self.reopen(planner_simulator=simulator, placement_classifier=classifier)
        run_id = self.send_message('Find placements', runtime=runtime, after=0, draft_permission='placements')
        runtime.resume(run_id, max_steps=2)
        before = self.persisted(run_id)
        finish = runtime.planner.conversations.finish
        def interrupted(*args):
            finish(*args)
            raise sqlite3.OperationalError('Lost commit')
        with patch.object(runtime.planner.conversations, 'finish', side_effect=interrupted):
            with self.assertRaises(sqlite3.OperationalError):
                runtime.resume(run_id)
        failed = self.persisted(run_id)
        self.assertEqual(failed['revisions'], before['revisions'])
        self.assertEqual(failed['steps'], before['steps'])
        self.assertEqual([row[:2] for row in failed['steps']], [(0, 'read_campaign'), (1, 'classify_catalog')])
        self.assertEqual(failed['status'], 'running')
        self.assertEqual(failed['job'], before['job'])
        self.assertIsNone(failed['job'][3])
        self.assertEqual(failed['messages'], before['messages'])
        self.assertEqual([row[3] for row in failed['messages']], ['user'])
        self.assertEqual(failed['turns'], [*before['turns'], (2, 'received', self.saved_placement_receipt(), None)])
        no_model, no_classifier = Mock(), Mock()
        no_model.next_turn.side_effect = AssertionError('Must reuse received main-model receipt')
        no_classifier.classify.side_effect = AssertionError('Must reuse stored classification')
        reopened = self.reopen(planner_simulator=no_model, placement_classifier=no_classifier)
        result = reopened.resume(run_id)
        self.assertEqual(result['status'], 'ready_for_review')
        committed = self.persisted(run_id)
        self.assertEqual([row[1] for row in committed['revisions']], [1, 2])
        self.assertEqual(committed['revisions'][:1], before['revisions'])
        self.assertEqual(committed['steps'][:2], before['steps'])
        self.assertEqual([row[:2] for row in committed['steps']],
                         [(0, 'read_campaign'), (1, 'classify_catalog'), (2, 'save_placement_draft')])
        self.assertEqual(committed['status'], 'ready_for_review')
        self.assertEqual(committed['job'][:3], before['job'][:3])
        self.assertEqual(json.loads(committed['job'][3]), result['result'])
        self.assertEqual(committed['messages'][:1], before['messages'])
        self.assertEqual([row[3] for row in committed['messages']], ['user', 'assistant'])
        self.assertEqual(committed['messages'][1][5:8], (2, self.catalog, 'ready_for_review'))
        self.assertEqual(committed['turns'], failed['turns'])
        self.assertEqual(reopened.resume(run_id), result)
        self.assertEqual(self.persisted(run_id), committed)
        self.assertEqual(simulator.next_turn.call_count, 3)
        self.assertEqual(classifier.classify.call_count, 1)
        no_model.next_turn.assert_not_called()
        no_classifier.classify.assert_not_called()

    def test_legacy_runs_become_a_transcript_once_and_openrouter_receives_dialogue(self):
        self.finish(self.send_message('Find placements ' + 'with permitted sources ' * 30, draft_permission='placements'))
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('DROP TABLE planner_messages')
        reopened = self.reopen()
        chat = reopened.planner.conversations.read(self.session)
        self.assertEqual(len(chat['messages']), 2)
        self.assertEqual(chat['messages'][-1]['kind'], 'ready_for_review')
        self.assertEqual(self.reopen().planner.conversations.read(self.session), chat)
        requests = []
        def transport(request, **kwargs):
            body = json.loads(request.data)
            requests.append(body)
            return self.reply('respond', {'topic': 'capabilities'})
        remote = self.reopen(main_models=[MODEL], main_transport=transport)
        session, first = uuid4().hex, uuid4().hex
        with patch.dict(os.environ, {'OPENROUTER_API_KEY': 'authored-key'}):
            remote.planner.start('Explain this campaign', MODEL, session, first, self.catalog, after_message=0)
            self.finish(first, remote)
            previous = remote.planner.conversations.read(session)
            with closing(sqlite3.connect(self.path)) as db, db:
                old_settings = {**previous['settings'], 'prompt_version': 'placement-planner-v2'}
                db.execute('UPDATE planner_sessions SET settings=? WHERE id=?', (json.dumps(old_settings), session))
            second = uuid4().hex
            remote.planner.start('Which part can we refine?', MODEL, session, second, self.catalog,
                                 after_message=previous['latest_message'])
            self.finish(second, remote)
        source = json.loads(requests[-1]['messages'][1]['content'])
        self.assertEqual([item['content'] for item in source['conversation']],
                         ['Explain this campaign', previous['messages'][-1]['content']])
        self.assertEqual(source['revision'], 2)
        self.assertFalse(source['conversation_truncated'])
        self.assertFalse(requests[-1]['stream'])

    def test_overlapping_catalog_adds_videos_without_replacing_saved_placements(self):
        self.finish(self.start())
        original = self.runtime.drafts.read()['placements']
        review = self.runtime.drafts.review_package('tts-sample', 2)
        self.runtime.drafts.approve_package('tts-sample', 2, review['fingerprint'])
        overlap = {**CATALOG[0], 'source': 'licensed', 'source_reference': 'license:overlap',
                   'description': 'Audiobook narration for a different context.'}
        extra = {**CATALOG[1], 'video_id': 'SAMPLE00004'}
        catalog = self.runtime.planner.catalogs.register('Overlapping catalog', [overlap, extra])
        result = self.finish(self.start(catalog=catalog, session=uuid4().hex))
        self.assertEqual(result['result']['revision'], 3)
        self.assertEqual(self.runtime.drafts.read()['placements'][:2], original)
        self.assertEqual(self.runtime.drafts.read()['placements'][2]['id'], 'SAMPLE00004')
        self.assertIsNone(self.runtime.drafts.review_package('tts-sample', 3)['approval'])
        self.assertEqual(self.runtime.drafts.read_approved_package('tts-sample', 2,
            review['fingerprint'])['package'], review['package'])
        repeated = self.finish(self.start(catalog=catalog, session=uuid4().hex))
        self.assertEqual(repeated['result']['revision'], 3)
        self.assertIsNone(self.runtime.drafts.read(4))

    def test_bulk_context_selection_uses_the_same_classified_source_facts(self):
        rows = [{**CATALOG[index % 2], 'video_id': f'CAT{index:08d}'} for index in range(200)]
        catalog = self.runtime.planner.catalogs.register('Large authored catalog', rows)
        class BulkModel(SimulatedPlanner):
            def next_turn(self, context, history, settings):
                if any(step['tool'] == 'classify_catalog' for step in history):
                    return {'call_id': 'bulk-save', 'tool': 'save_placement_draft',
                            'arguments': {'contexts': ['video-editing', 'audiobook']}, 'inference': {}}
                return super().next_turn(context, history, settings)
        runtime = self.reopen(planner_simulator=BulkModel())
        result = self.finish(self.start(runtime, catalog=catalog), runtime)
        self.assertEqual(result['result']['revision'], 2)
        self.assertEqual(len(runtime.drafts.read()['placements']), 200)
        self.assertEqual(len(result['steps']), 3)

    def test_sessions_pin_model_actor_and_repeat_starts(self):
        run_id = self.start()
        self.assertEqual(self.start(run_id=run_id), run_id)
        with self.assertRaises(PermissionError):
            self.start(model='simulated-inspect')
        other = self.reopen(operator=Operator('another', frozenset({LOCAL_BRAND})))
        with self.assertRaises(PermissionError):
            other.resume(run_id)
        with self.assertRaises(PermissionError):
            self.start(runtime=other)
        with self.assertRaises(ValueError):
            self.runtime.planner.start('Changed request', 'simulated', self.session, run_id, self.catalog)
        self.assertEqual(self.finish(run_id)['planner']['settings']['model'], 'simulated')
        self.assertEqual(self.reopen().read(run_id)['result']['revision'], 2)
        self.assertEqual(self.start(run_id=run_id), run_id)

    def test_receipt_and_tool_write_roll_back_without_repeating_model_or_specialist(self):
        simulator = Mock(wraps=SimulatedPlanner())
        runtime = self.reopen(planner_simulator=simulator)
        run_id = self.start(runtime=runtime)
        runtime.resume(run_id, max_steps=2)
        before = self.persisted(run_id)
        self.assertEqual(simulator.next_turn.call_count, 2)
        save = runtime.planner.catalogs.save

        def interrupted(*args, **kwargs):
            save(*args, **kwargs)
            raise sqlite3.OperationalError('Interrupted write')

        with patch.object(runtime.planner.catalogs, 'save', side_effect=interrupted):
            with self.assertRaises(sqlite3.OperationalError):
                runtime.resume(run_id, max_steps=1)
        failed = self.persisted(run_id)
        for key in ('revisions', 'steps', 'status', 'job', 'messages'):
            self.assertEqual(failed[key], before[key], key)
        self.assertEqual(failed['turns'], [*before['turns'], (2, 'received', self.saved_placement_receipt(), None)])
        self.assertEqual(self.runtime.drafts.read()['revision'], 1)
        self.assertEqual(simulator.next_turn.call_count, 3)
        no_model = Mock()
        no_model.next_turn.side_effect = AssertionError('Must reuse receipt')
        reopened = self.reopen(planner_simulator=no_model)
        result = reopened.resume(run_id, max_steps=1)
        self.assertEqual(result['result']['revision'], 2)
        no_model.next_turn.assert_not_called()
        committed = self.persisted(run_id)
        self.assertEqual(committed['turns'], failed['turns'])
        self.assertEqual(committed['revisions'][:1], before['revisions'])
        self.assertEqual([row[1] for row in committed['revisions']], [1, 2])
        self.assertEqual(committed['steps'][:2], before['steps'])
        self.assertEqual(len(committed['steps']), 3)
        self.assertEqual([row[3] for row in committed['messages']], ['user', 'assistant'])
        self.assertEqual(reopened.resume(run_id), result)
        self.assertEqual(self.persisted(run_id), committed)
        self.assertIsNone(self.runtime.drafts.read(3))

    def test_recoverable_tool_error_rolls_back_any_partial_draft_write(self):
        run_id = self.start()
        self.runtime.resume(run_id, max_steps=2)
        before = self.persisted(run_id)
        save = self.runtime.planner.catalogs.save
        def rejected_after_write(*args, **kwargs):
            save(*args, **kwargs)
            raise ValueError('Rejected after partial tool work')
        with patch.object(self.runtime.planner.catalogs, 'save', side_effect=rejected_after_write):
            result = self.runtime.resume(run_id, max_steps=1)
        self.assertIn('error', result['steps'][-1]['result'])
        failed = self.persisted(run_id)
        for key in ('revisions', 'status', 'job', 'messages'):
            self.assertEqual(failed[key], before[key], key)
        self.assertEqual(failed['steps'][:2], before['steps'])
        self.assertEqual(failed['steps'][2], (2, 'save_placement_draft', json.dumps({
            'error': 'Invalid tool arguments or unavailable capability; use the declared tool schemas.'})))
        self.assertEqual(failed['turns'], [*before['turns'], (2, 'received', self.saved_placement_receipt(), None)])
        self.assertEqual(self.runtime.drafts.read()['revision'], 1)
        self.assertEqual(self.finish(run_id)['result']['revision'], 2)
        committed = self.persisted(run_id)
        self.assertEqual(committed['revisions'][:1], before['revisions'])
        self.assertEqual([row[1] for row in committed['revisions']], [1, 2])
        self.assertEqual(committed['steps'][:3], failed['steps'])
        self.assertEqual(len(committed['steps']), 4)
        self.assertEqual([row[3] for row in committed['messages']], ['user', 'assistant'])
        self.assertIsNone(self.runtime.drafts.read(3))

    def test_openrouter_sees_tool_results_and_routes_the_classifier_automatically(self):
        calls = []
        def transport(request, *, timeout):
            payload = json.loads(request.data)
            calls.append(payload)
            observations = [json.loads(message['content']) for message in payload['messages'] if message['role'] == 'tool']
            if not observations:
                return self.reply('classify_catalog')
            if len(observations) == 1:
                self.assertEqual(observations[0]['route'], 'simulated_decision')
                return self.reply('read_campaign')
            return self.reply('save_placement_draft', {'video_ids': ['SAMPLE00002']})
        runtime = self.reopen(main_models=(MODEL,), main_transport=transport)
        with patch.dict(os.environ, {'OPENROUTER_API_KEY': 'authored-key'}):
            result = self.finish(self.start(runtime, model=MODEL), runtime)
        self.assertEqual([step['tool'] for step in result['steps']],
                         ['classify_catalog', 'read_campaign', 'save_placement_draft'])
        self.assertEqual([row['id'] for row in runtime.drafts.read()['placements']], ['SAMPLE00002'])
        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[0]['tool_choice'], 'required')
        self.assertEqual(calls[0]['max_tokens'], 512)
        self.assertFalse(calls[0]['parallel_tool_calls'])
        self.assertEqual(calls[0]['provider']['max_price'], {'prompt': 0, 'completion': 0, 'request': 0})
        self.assertNotIn('authored-key', json.dumps(calls))

    def test_denied_tools_and_invented_ids_are_observations_and_exhaustion_stops(self):
        class UnsafeModel:
            def next_turn(self, context, history, settings):
                return {'call_id': str(len(history)), 'tool': 'approve_package', 'arguments': {}, 'inference': {}}
        result = self.finish(self.start(runtime=self.reopen(planner_simulator=UnsafeModel())),
                             self.reopen(planner_simulator=UnsafeModel()))
        self.assertEqual(result['status'], 'needs_input')
        self.assertEqual(len(result['steps']), 8)
        self.assertTrue(all('error' in step['result'] for step in result['steps']))
        self.assertEqual(self.runtime.drafts.read()['revision'], 1)
        class InventingModel(SimulatedPlanner):
            def next_turn(self, context, history, settings):
                if len(history) == 2:
                    return {'call_id': 'invented', 'tool': 'save_placement_draft',
                            'arguments': {'video_ids': ['NONEXIST001']}, 'inference': {}}
                return super().next_turn(context, history, settings)
        runtime = self.reopen(planner_simulator=InventingModel())
        result = self.finish(self.start(runtime, session=uuid4().hex), runtime)
        self.assertIn('error', result['steps'][2]['result'])
        self.assertEqual(result['result']['revision'], 2)
        self.assertNotIn('NONEXIST001', [row['id'] for row in runtime.drafts.read()['placements']])

    def test_irrelevant_catalog_asks_a_question_without_new_draft(self):
        catalog = self.runtime.planner.catalogs.register('Unrelated', [{**CATALOG[0], 'description': 'Gardening and kitchen repairs.'}])
        result = self.finish(self.start(catalog=catalog))
        self.assertEqual(result['status'], 'needs_input')
        self.assertIn('No unambiguous placements', result['result']['message'])
        self.assertEqual(self.runtime.drafts.read()['revision'], 1)

    def test_stale_revision_and_revoked_grant_block_dispatch(self):
        run_id = self.start()
        self.runtime.resume(run_id, max_steps=1)
        self.runtime.drafts.save({'campaign_id': 'tts-sample', 'revision': 1, 'placements': [
            {'id': 'OTHER000001', 'title': 'Independent edit', 'creative': 'video-editing', 'source': 'synthetic'}]})
        with self.assertRaises(PackageConflict):
            self.runtime.resume(run_id)
        current = self.start(session=uuid4().hex)
        self.runtime.operator = Operator('local-operator', frozenset())
        with self.assertRaises(PermissionError):
            self.runtime.resume(current)
        self.assertEqual(self.runtime.drafts.read()['revision'], 2)

    def test_competing_run_commits_while_inference_is_outside_the_final_write_unit(self):
        simulator = Mock(wraps=SimulatedPlanner())
        loser = self.reopen(planner_simulator=simulator)
        winner = self.reopen()
        losing_run = loser.planner.start('Find video editing placements.', 'simulated', uuid4().hex,
            uuid4().hex, self.catalog, draft_permission='placements')
        winning_run = winner.planner.start('Find audiobook placements.', 'simulated', uuid4().hex,
            uuid4().hex, self.catalog, draft_permission='placements')
        loser.resume(losing_run, max_steps=2)
        winner.resume(winning_run, max_steps=2)
        before = self.persisted(losing_run)
        winning_result = []
        def commit_competing_revision(*args):
            winning_result.append(winner.resume(winning_run))
            return json.loads(self.saved_placement_receipt(selected=('SAMPLE00001',)))
        simulator.next_turn.side_effect = commit_competing_revision
        with self.assertRaises(PackageConflict):
            loser.resume(losing_run)
        self.assertEqual(winning_result[0]['status'], 'ready_for_review')
        self.assertEqual(winner.drafts.read()['revision'], 2)
        self.assertEqual([row['id'] for row in winner.drafts.read()['placements']], ['SAMPLE00002'])
        failed = self.persisted(losing_run)
        self.assertEqual([row[1] for row in failed['revisions']], [1, 2])
        self.assertEqual(failed['revisions'][:1], before['revisions'])
        for key in ('steps', 'status', 'job', 'messages'):
            self.assertEqual(failed[key], before[key], key)
        self.assertEqual(failed['turns'], [*before['turns'],
            (2, 'received', self.saved_placement_receipt(selected=('SAMPLE00001',)), None)])
        winning_state = self.persisted(winning_run)
        self.assertEqual(len(winning_state['steps']), 3)
        self.assertEqual([row[3] for row in winning_state['messages']], ['user', 'assistant'])
        no_model = Mock()
        no_model.next_turn.side_effect = AssertionError('Stale recovery cannot dispatch inference')
        reopened = self.reopen(planner_simulator=no_model)
        with self.assertRaises(PackageConflict):
            reopened.resume(losing_run)
        no_model.next_turn.assert_not_called()
        self.assertEqual(self.persisted(losing_run), failed)
        self.assertEqual(self.persisted(winning_run), winning_state)

    def test_unknown_provider_outcome_and_concurrent_resume_do_not_repeat_request(self):
        transport = Mock()
        runtime = self.reopen(main_models=(MODEL,), main_transport=transport)
        run_id = self.start(runtime, model=MODEL)
        def uncertain(*args, **kwargs):
            with self.assertRaises(ReviewInferenceError):
                self.reopen(main_models=(MODEL,), main_transport=transport).resume(run_id)
            raise TimeoutError('authored-key must not leak')
        transport.side_effect = uncertain
        with patch.dict(os.environ, {'OPENROUTER_API_KEY': 'authored-key'}):
            with self.assertRaises(ReviewInferenceError):
                runtime.resume(run_id)
            with self.assertRaises(ReviewInferenceError):
                runtime.resume(run_id)
        self.assertEqual(transport.call_count, 1)
        self.assertNotIn('authored-key', json.dumps(runtime.read(run_id)))
        self.assertEqual(self.runtime.drafts.read()['revision'], 1)

    def test_main_received_update_fault_preserves_requested_phase_and_reopen_never_repeats_effect(self):
        simulator = Mock(wraps=SimulatedPlanner())
        classifier = Mock(route='simulated_decision', wraps=SimulatedClassifier())
        runtime = self.reopen(planner_simulator=simulator, placement_classifier=classifier)
        run_id = self.start(runtime)
        runtime.resume(run_id, max_steps=1)
        before = self.persisted(run_id)
        attempted = []
        def model_effect(context, history, settings):
            attempted.append(self.persisted(run_id))
            return SimulatedPlanner().next_turn(context, history, settings)
        simulator.next_turn.side_effect = model_effect
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('''CREATE TRIGGER fail_main_received BEFORE UPDATE OF receipt ON planner_turns
                          WHEN NEW.position=1 AND NEW.state='received'
                          BEGIN SELECT RAISE(ABORT, 'Authored main receipt failure'); END''')
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'Authored main receipt failure'):
            runtime.resume(run_id, max_steps=1)
        failed = self.persisted(run_id)
        self.assertEqual(len(attempted), 1)
        self.assertEqual(attempted[0]['turns'], [*before['turns'], (1, 'requested', None, None)])
        self.assertEqual(failed, attempted[0])
        for key in ('revisions', 'steps', 'status', 'job', 'messages'):
            self.assertEqual(failed[key], before[key], key)
        self.assertEqual(simulator.next_turn.call_count, 2)
        classifier.classify.assert_not_called()
        # Remove the fault: refusal after reopening must come from durable unknown state.
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('DROP TRIGGER fail_main_received')
        reopened = self.reopen(planner_simulator=simulator, placement_classifier=classifier)
        self.assertEqual(reopened.read(run_id)['planner']['turns'][-1],
                         {'position': 1, 'state': 'requested', 'inference': None})
        with self.assertRaisesRegex(ReviewInferenceError, 'outcome is unknown'):
            reopened.resume(run_id, max_steps=1)
        self.assertEqual(self.persisted(run_id), failed)
        self.assertEqual(simulator.next_turn.call_count, 2)
        classifier.classify.assert_not_called()

    def test_classifier_received_update_fault_keeps_main_receipt_and_never_repeats_effect(self):
        simulator = Mock(wraps=SimulatedPlanner())
        classifier = Mock(route='simulated_decision', wraps=SimulatedClassifier())
        runtime = self.reopen(planner_simulator=simulator, placement_classifier=classifier)
        run_id = self.start(runtime)
        runtime.resume(run_id, max_steps=1)
        before = self.persisted(run_id)
        attempted = []
        def classifier_effect(rows, contexts):
            attempted.append(self.persisted(run_id))
            return SimulatedClassifier().classify(rows, contexts)
        classifier.classify.side_effect = classifier_effect
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('''CREATE TRIGGER fail_classifier_received BEFORE UPDATE OF classification ON planner_jobs
                          WHEN NEW.classification_state='received'
                          BEGIN SELECT RAISE(ABORT, 'Authored classifier receipt failure'); END''')
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'Authored classifier receipt failure'):
            runtime.resume(run_id, max_steps=1)
        failed = self.persisted(run_id)
        self.assertEqual(len(attempted), 1)
        self.assertEqual(failed, attempted[0])
        self.assertEqual(failed['turns'][:1], before['turns'])
        self.assertEqual(failed['turns'][1][:2], (1, 'received'))
        main_receipt = json.loads(failed['turns'][1][2])
        self.assertEqual((main_receipt['tool'], main_receipt['arguments']), ('classify_catalog', {}))
        self.assertEqual(failed['job'], (before['job'][0], 'requested', None, None))
        for key in ('revisions', 'steps', 'status', 'messages'):
            self.assertEqual(failed[key], before[key], key)
        self.assertEqual(simulator.next_turn.call_count, 2)
        self.assertEqual(classifier.classify.call_count, 1)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('DROP TRIGGER fail_classifier_received')
        reopened = self.reopen(planner_simulator=simulator, placement_classifier=classifier)
        self.assertEqual(reopened.read(run_id)['planner']['turns'][1]['state'], 'received')
        with self.assertRaisesRegex(ReviewInferenceError, 'specialist request outcome is unknown'):
            reopened.resume(run_id, max_steps=1)
        self.assertEqual(self.persisted(run_id), failed)
        self.assertEqual(simulator.next_turn.call_count, 2)
        self.assertEqual(classifier.classify.call_count, 1)

    def test_classifier_receipt_is_validated_and_cannot_override_catalog_facts(self):
        classifier = Mock(route='simulated_decision')
        classifier.classify.return_value = [{'id': 'NONEXIST001', 'context': 'video-editing'} for _ in CATALOG]
        runtime = self.reopen(placement_classifier=classifier)
        run_id = self.start(runtime)
        runtime.resume(run_id, max_steps=1)
        with self.assertRaises(ReviewInferenceError):
            runtime.resume(run_id)
        with self.assertRaises(ReviewInferenceError):
            runtime.resume(run_id)
        self.assertEqual(classifier.classify.call_count, 1)
        self.assertEqual(self.runtime.drafts.read()['revision'], 1)

    def test_independent_catalog_provenance_survives_export_and_scope_substitution_is_denied(self):
        rows = [{**row, 'source': 'licensed', 'source_reference': f'license:fixture-{index}'}
                for index, row in enumerate(CATALOG)]
        catalog = self.runtime.planner.catalogs.register('Supplied fixture', rows)
        result = self.finish(self.start(catalog=catalog))
        package = self.runtime.drafts.review_package('tts-sample', result['result']['revision'])
        self.assertIn('Catalog candidates', package['package']['data_label'])
        self.runtime.drafts.approve_package('tts-sample', 2, package['fingerprint'])
        exported = self.runtime.drafts.export_setup('tts-sample', 2, package['fingerprint'])
        self.assertTrue(all(row['label'].startswith('Catalog candidate') for group in exported['groups'] for row in group['placements']))
        saved = self.runtime.drafts.read()['placements']
        expected = {'SAMPLE00001': 'license:fixture-0', 'SAMPLE00002': 'license:fixture-1'}
        self.assertEqual({row['id']: row.get('source_reference') for row in saved}, expected)
        self.assertEqual({row['demo_id']: row.get('source_reference') for group in exported['groups']
                          for row in group['placements']}, expected)
        reopened = self.reopen()
        self.assertEqual(reopened.drafts.read_approved_package('tts-sample', 2,
            package['fingerprint'])['package'], package['package'])
        with self.assertRaises(ValueError):
            self.runtime.drafts.save({'campaign_id': 'tts-sample', 'revision': 2,
                'placements': [{**saved[0], 'source_reference': 'license:forged'}, saved[1]]})
        bad = [{**saved[0], 'title': 'Model invented title'}, saved[1]]
        with self.assertRaises(ValueError):
            self.runtime.drafts.save({'campaign_id': 'tts-sample', 'revision': 2, 'placements': bad})
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('UPDATE placement_catalog_entries SET brand_id=? WHERE ref=?', ('other-brand', saved[0]['catalog_ref']))
        with self.assertRaises(ValueError):
            self.runtime.drafts.save({'campaign_id': 'tts-sample', 'revision': 2, 'placements': saved})
        self.assertIsNone(self.runtime.drafts.read(3))
        self.assertEqual(self.runtime.drafts.read_approved_package('tts-sample', 2,
            package['fingerprint'])['package'], package['package'])

    def test_pre_reference_catalog_schema_recovers_provenance_without_rewriting_drafts(self):
        rows = [{**row, 'source': 'licensed', 'source_reference': 'license:fixture-123'} for row in CATALOG]
        catalog = self.runtime.planner.catalogs.register('Pre-reference catalog', rows)
        self.finish(self.start(catalog=catalog))
        legacy = self.runtime.drafts.read()
        for row in legacy['placements']:
            del row['source_reference']
        old_package = sample_package(legacy, self.media)
        old_fingerprint = package_fingerprint(old_package)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('UPDATE campaign_revisions SET snapshot=? WHERE campaign_id=? AND revision=2',
                       (json.dumps(legacy), 'tts-sample'))
            db.execute('ALTER TABLE placement_catalog_entries RENAME TO old_entries')
            db.execute('''CREATE TABLE placement_catalog_entries AS
                          SELECT ref,client_id,brand_id,campaign_id,video_id,title,source FROM old_entries''')
            db.execute('DROP TABLE old_entries')
            db.execute('INSERT INTO campaign_package_approvals VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                       (LOCAL_BRAND.client_id, LOCAL_BRAND.brand_id, 'tts-sample', 2, old_fingerprint,
                        LOCAL_OPERATOR.id, '2026-11-08T00:00:00+00:00', json.dumps(old_package)))
        reopened = self.reopen()
        self.assertEqual(reopened.drafts.read(), legacy)
        package = reopened.drafts.review_package('tts-sample', 2)
        self.assertNotEqual(package['fingerprint'], old_fingerprint)
        self.assertIsNone(package['approval'])
        self.assertEqual(reopened.drafts.read_approved_package('tts-sample', 2, old_fingerprint)['package'], old_package)
        with self.assertRaises(PackageConflict):
            reopened.drafts.export_setup('tts-sample', 2, old_fingerprint)
        reopened.drafts.approve_package('tts-sample', 2, package['fingerprint'])
        exported = reopened.drafts.export_setup('tts-sample', 2, package['fingerprint'])
        self.assertEqual([row['source_reference'] for group in exported['groups'] for row in group['placements']],
                         ['license:fixture-123', 'license:fixture-123'])
        self.assertEqual(reopened.drafts.read(), legacy)
