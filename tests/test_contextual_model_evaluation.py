"""Offline native admission, strict ranking outputs and independently grounded grades."""
from contextlib import closing, redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import sqlite3
import socket
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from campaign_agent.adapters.authored_ranking import AuthoredRankingTransport
from campaign_agent.adapters.fixture_access import AuthoredProviderMetadata
from campaign_agent.adapters.sqlite_agent_runs import _UnitRuns
from campaign_agent.ports.inference import ProviderError
from scripts import contextual_model_evaluation as evaluation
from scripts import evaluate_live_capability as cli
from scripts.capability_grading import contextual_relevance_grade


class ContextualModelEvaluationTests(unittest.TestCase):
    def setUp(self):
        root = evaluation.ROOT / '.local'
        root.mkdir(exist_ok=True)
        self.root = Path(self.enterContext(TemporaryDirectory(dir=root, prefix='test-ranking-')))
        self.plan = evaluation.make_plan(cases=['YTMR142-001', 'YTMR142-002'])

    def run_batch(self, transport=None, plan=None, name='run'):
        return evaluation.rehearse(plan or self.plan, self.root / name, transport=transport)

    def argument_filter(self, mutate):
        def change(response):
            call = response['choices'][0]['message']['tool_calls'][0]['function']
            arguments = json.loads(call['arguments'])
            mutate(arguments)
            call['arguments'] = json.dumps(arguments)
            return response
        return change

    def native_rows(self, directory):
        with closing(sqlite3.connect(directory / 'authored.sqlite3')) as db:
            return {table: db.execute('SELECT * FROM ' + table).fetchall()
                    for table in ('campaign_revisions', 'campaign_package_approvals')}

    def test_plan_is_keyless_exact_and_withholds_ground_truth_from_requests(self):
        with patch.object(cli, 'getpass', side_effect=AssertionError('No key')), \
             patch.object(AuthoredRankingTransport, '__call__', side_effect=AssertionError('No inference')):
            plan = evaluation.make_plan(split='all')
        self.assertEqual(len(plan['cases']), 8)
        self.assertEqual(len([c for c in plan['cases'] if c['split'] == 'holdout']), 4)
        for case in plan['cases']:
            visible = json.dumps(case['request_body'])
            for forbidden in ('positive_pairs', 'rules_relevance', 'native_rules_fit', 'pricing',
                              'arrival_probability', 'matched_audiobook', 'rubric'):
                self.assertNotIn(forbidden, visible)
            self.assertEqual(case['request_body_sha256'], evaluation.digest(case['request_body']))
        self.assertEqual(evaluation.make_plan(cases=['YTMR142-001', 'YTMR142-002']), self.plan)
        for cases in ([], ['bad'], ['YTMR142-001'] * 2):
            with self.subTest(cases=cases), self.assertRaises(ValueError):
                evaluation.make_plan(cases=cases)

    def test_actual_foreground_ledger_and_native_records_preserve_campaign_and_replay(self):
        transport = AuthoredRankingTransport()
        report = self.run_batch(transport)
        self.assertTrue(report['complete'], report['error'])
        self.assertEqual(report['fixture_inference_records'], 2)
        self.assertEqual(report['real_model_calls'], 0)
        self.assertEqual(report['model_quality'], 'not_evaluated_authored_responses_only')
        self.assertFalse(any(report['outbound_attempts'].values()))
        self.assertEqual(len(transport.requests), 2)
        for row in report['cases']:
            result = row['evidence']
            self.assertEqual(result['settings']['prompt_version'], 'contextual-model-ranking/v1')
            self.assertEqual(result['observation']['state'], 'settled')
            self.assertEqual(result['observation']['actual_cost'], '0')
            self.assertEqual(result['source']['request_sha256'], result['observation']['request_hash'])
            self.assertEqual(result['result']['ranking']['requested_model'], evaluation.FIXTURE_MODEL)
            self.assertEqual(result['result']['ranking']['resolved_model'], evaluation.FIXTURE_MODEL)
            directory = self.root / 'run' / row['case_id']
            before = self.native_rows(directory)
            with closing(sqlite3.connect(directory / 'authored.sqlite3')) as db:
                self.assertEqual(db.execute('SELECT COUNT(*) FROM campaign_revisions').fetchone()[0], 1)
                self.assertEqual(db.execute('SELECT COUNT(*) FROM campaign_package_approvals').fetchone()[0], 0)
                self.assertEqual(db.execute('SELECT COUNT(*) FROM inference_ledger').fetchone()[0], 1)
            saved = evaluation.read_json(self.root / 'run' / 'report.json')['cases']
            meta = next(c for c in saved if c['case_id'] == row['case_id'])
            with evaluation.open_case(directory, meta, transport, key=False) as (_, _, _, app, _):
                self.assertEqual(app.execute(meta['run_id'])['status'], 'answered')
            self.assertEqual(self.native_rows(directory), before)
        calls = len(transport.requests)
        with patch.object(AuthoredRankingTransport, '__call__', side_effect=AssertionError('Inspect cannot dispatch')):
            inspected = evaluation.inspect_sample(self.root / 'run')
        self.assertEqual(inspected, report)
        self.assertEqual(len(transport.requests), calls)

    def test_missing_foreign_duplicate_boolean_and_extra_scores_stop_later_calls(self):
        mutations = [lambda a: a['scores'].pop(),
                     lambda a: a['scores'][0].update(cell_id='foreign'),
                     lambda a: a['scores'].append(deepcopy(a['scores'][0])),
                     lambda a: a['scores'][0].update(fit=True),
                     lambda a: a.update(input_id='foreign'),
                     lambda a: a['scores'][0].update(authority='approved')]
        for index, mutate in enumerate(mutations):
            transport = AuthoredRankingTransport(response_filter=self.argument_filter(mutate))
            report = self.run_batch(transport, name='invalid-' + str(index))
            with self.subTest(index=index):
                self.assertEqual([r['status'] for r in report['cases']], ['invalid_ranking', 'not_run'])
                self.assertFalse(report['complete'])
                self.assertEqual(len(transport.requests), 1)
                self.assertIsNotNone(report['cases'][0]['evidence']['observation']['receipt'])
                self.assertTrue(all(r['mean_ndcg_at_3'] is None for r in report['summary']))

    def test_valid_poor_ranking_is_a_low_grade_and_not_an_execution_failure(self):
        def poor(arguments):
            for row in arguments['scores']:
                row['fit'] = 100 if row['fit'] == 0 else 0
        transport = AuthoredRankingTransport(response_filter=self.argument_filter(poor))
        report = self.run_batch(transport)
        self.assertTrue(report['complete'])
        self.assertEqual(len(transport.requests), 2)
        self.assertTrue(all(r['relevance']['precision_at_1'] == 0 for r in report['cases']))
        self.assertTrue(all(r['status'] == 'answered' for r in report['cases']))

    def test_unknown_billing_and_over_budget_usage_keep_receipts_and_stop(self):
        for name, change in [('unknown', lambda r: r['usage'].pop('cost')),
                             ('cost', lambda r: r['usage'].update(cost=1)),
                             ('tokens', lambda r: r['usage'].update(completion_tokens=513))]:
            def response(value):
                change(value)
                return value
            transport = AuthoredRankingTransport(response_filter=response)
            report = self.run_batch(transport, name=name)
            with self.subTest(name=name):
                self.assertFalse(report['complete'])
                self.assertEqual(len(transport.requests), 1)
                self.assertEqual(report['cases'][1]['status'], 'not_run')
                self.assertIsNotNone(report['cases'][0]['evidence']['observation']['receipt'])

    def test_source_changed_after_response_retains_receipt_but_withholds_grading(self):
        changed = [False]
        original = evaluation.source_state
        def source():
            value = original()
            return value | {'python_sha256': '0' * 64} if changed[0] else value
        def response(value):
            changed[0] = True
            return value
        transport = AuthoredRankingTransport(response_filter=response)
        with patch.object(evaluation, 'source_state', side_effect=source):
            report = self.run_batch(transport)
        self.assertFalse(report['complete'])
        self.assertFalse(report['source_stable'])
        self.assertEqual(len(transport.requests), 1)
        self.assertIsNotNone(report['cases'][0]['evidence']['observation']['receipt'])
        self.assertTrue(all(r['mean_ndcg_at_3'] is None for r in report['summary']))

    def test_interrupted_step_recovers_saved_receipt_keylessly_without_certifying_interval(self):
        def fail(*args, **kwargs):
            raise RuntimeError('Authored receipt-to-step interruption')
        transport = AuthoredRankingTransport()
        with patch.object(_UnitRuns, 'append_step', new=fail):
            report = self.run_batch(transport)
        self.assertFalse(report['complete'])
        saved = evaluation.read_json(self.root / 'run' / 'report.json')['cases'][0]
        with evaluation.open_case(self.root / 'run' / saved['case_id'], saved, transport, key=False) as (_, _, _, app, _):
            result = app.execute(saved['run_id'])
        self.assertEqual(len(transport.requests), 1)
        self.assertEqual(result['status'], 'answered')
        self.assertTrue(result['result']['recovered'])
        self.assertFalse(result['result']['source_validated'])
        self.assertFalse(evaluation.inspect_sample(self.root / 'run')['certified'])

    def test_interruption_before_admission_cannot_trigger_a_fresh_call_on_recovery(self):
        from campaign_agent.bootstrap.contextual_evaluation import _ForegroundEvaluation
        transport = AuthoredRankingTransport()
        with patch.object(_ForegroundEvaluation, 'complete', side_effect=RuntimeError('before admission')):
            report = self.run_batch(transport)
        self.assertEqual(transport.requests, [])
        saved = evaluation.read_json(self.root / 'run' / 'report.json')['cases'][0]
        with evaluation.open_case(self.root / 'run' / saved['case_id'], saved, transport, key=False) as (_, _, _, app, _):
            with self.assertRaises(ProviderError):
                app.execute(saved['run_id'])
        self.assertEqual(transport.requests, [])

    def test_plan_label_and_membership_changes_cannot_be_self_certified_by_rehashing(self):
        for change in (lambda p: p['cases'][0]['positive_pairs'].clear(),
                       lambda p: p['cases'][0]['native_input']['placements'].pop(),
                       lambda p: p['cases'][0]['rules_relevance'].update(ndcg_at_3=0),
                       lambda p: p['cases'].append(deepcopy(p['cases'][0]))):
            plan = deepcopy(self.plan)
            change(plan)
            plan['id'] = 'ranking_plan_' + evaluation.digest({k: v for k, v in plan.items() if k != 'id'})
            with self.assertRaises(ValueError):
                evaluation.validate_plan(plan, current=False)

    def test_default_cli_contract_and_live_paths_stay_separate(self):
        with redirect_stdout(io.StringIO()) as output, patch.object(cli, 'getpass', side_effect=AssertionError('No key')):
            self.assertEqual(cli.main(['ranking-plan', '--case', 'YTMR142-001']), 0)
        self.assertEqual(json.loads(output.getvalue())['live_execution'], 'not_installed')
        from scripts import capability_grading
        self.assertEqual(len(capability_grading.load_corpus()['tasks']), 20)
        with self.assertRaises(ValueError):
            evaluation.rehearse(evaluation.make_plan(model='provider/real-model', cases=['YTMR142-001']), self.root / 'live')
        self.assertFalse((self.root / 'live').exists())

    def test_comparison_rejects_different_cases_prompt_or_source(self):
        report = self.run_batch()
        for change in ({'prompt_version': 'other'}, {'case_ids': []}, {'code': {}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                evaluation.compare([report, report | change])
        self.assertEqual(evaluation.compare([report, report])['model_quality'],
                         'not_evaluated_authored_responses_only')

    def test_independent_grader_rejects_coordinated_positive_deletion(self):
        case = self.plan['cases'][0]
        native = deepcopy(case['native_input'])
        native['placements'] = [r for r in native['placements'] if r['video_id'] != 'RANK0000001']
        native['id'] = 'contextual_input_' + evaluation.digest({k: v for k, v in native.items() if k != 'id'})
        from campaign_agent.domain.contextual_model_ranking import candidates
        ranking = {'scores': [c | {'fit': 100} for c in candidates(native)]}
        with self.assertRaises(ValueError):
            contextual_relevance_grade(native, ranking, case['positive_pairs'])

    def test_native_change_and_authority_denial_prevent_fixture_dispatch(self):
        from campaign_agent.bootstrap.runtime import create_runtime
        for failure in ('revision', 'authority'):
            directory = self.root / failure
            directory.mkdir()
            task = evaluation.load_corpus()['tasks'][0]
            evaluation.seed_native_campaign(directory, task['catalog_rows'])
            saved = {'session_digest': evaluation.digest(uuid4().hex), 'expires_at': evaluation.time() + 3600}
            transport = AuthoredRankingTransport()
            with evaluation.open_case(directory, saved, transport) as (runtime, providers, foreground, app, context):
                selection = evaluation._selection(providers, context, foreground.access)
                case = self.plan['cases'][0]
                run = app.start(case['native_input']['catalog_id'], 1, selection, evaluation.FIXTURE_MODEL,
                                uuid4().hex, self.plan['code'])
                if failure == 'revision':
                    other = create_runtime(directory / 'authored.sqlite3', media_dir=directory / 'media', initialize=False)
                    other.drafts.save({'campaign_id': other.drafts.campaign_id, 'revision': 1,
                        'placements': [{'id': 'RANK0000001', 'title': 'Authored test',
                                        'creative': 'video-editing', 'source': 'synthetic'}]})
                    with self.assertRaises((ValueError, PermissionError, ProviderError)):
                        app.execute(run)
                else:
                    with patch.object(app.source, 'require', side_effect=PermissionError('Authored revoked grant')):
                        with self.assertRaises(PermissionError):
                            app.execute(run)
            self.assertEqual(transport.requests, [])

    def test_history_inspection_needs_read_access_without_a_run_grant(self):
        report = self.run_batch()
        saved = evaluation.read_json(self.root / 'run' / 'report.json')['cases'][0]
        transport = AuthoredRankingTransport()
        with evaluation.open_case(self.root / 'run' / saved['case_id'], saved, transport,
                                  attach=False, key=False) as (runtime, _, _, app, _):
            original = runtime.drafts.access.decide
            def read_only(request):
                return 'deny' if request.capability == 'youtube:agent.run' else original(request)
            with patch.object(runtime.drafts.access, 'decide', side_effect=read_only):
                self.assertEqual(app.read(saved['run_id'])['status'], 'answered')
                with self.assertRaises(PermissionError):
                    app.execute(saved['run_id'])
        self.assertEqual(transport.requests, [])

    def test_duplicate_json_fields_wrong_tools_and_missing_provenance_are_invalid(self):
        def repeated(response):
            call = response['choices'][0]['message']['tool_calls'][0]['function']
            raw = call['arguments']
            call['arguments'] = raw[:-1] + ', "input_id":"foreign"}'
            return response
        def wrong_tool(response):
            response['choices'][0]['message']['tool_calls'][0]['function']['name'] = 'save_placement_draft'
            return response
        def missing_model(response):
            response.pop('model')
            return response
        def foreign_model(response):
            response['model'] = 'fixture/unselected-model'
            return response
        for index, change in enumerate((repeated, wrong_tool, missing_model, foreign_model)):
            transport = AuthoredRankingTransport(response_filter=change)
            report = self.run_batch(transport, name='wire-' + str(index))
            self.assertEqual(report['cases'][0]['status'], 'invalid_ranking')
            self.assertFalse(report['complete'])
            self.assertEqual(len(transport.requests), 1)

    def test_saved_ranking_cannot_disagree_with_the_retained_wire_receipt(self):
        self.run_batch()
        saved = evaluation.read_json(self.root / 'run' / 'report.json')['cases'][0]
        path = self.root / 'run' / saved['case_id'] / 'authored.sqlite3'
        with closing(sqlite3.connect(path)) as db, db:
            value = json.loads(db.execute('SELECT result FROM agent_steps WHERE run_id=?', (saved['run_id'],)).fetchone()[0])
            value['ranking']['scores'][0]['fit'] = 99
            db.execute('UPDATE agent_steps SET result=? WHERE run_id=?', (json.dumps(value), saved['run_id']))
        with self.assertRaisesRegex(ValueError, 'evidence_changed'):
            evaluation.inspect_sample(self.root / 'run')

    def test_changed_finalization_or_source_never_upgrades_aggregate_completeness(self):
        self.run_batch()
        directory = self.root / 'run'
        manifest = evaluation.read_json(directory / 'report.json')
        manifest['finalized'] = False
        (directory / 'report.json').write_text(json.dumps(manifest))
        report = evaluation.inspect_sample(directory)
        self.assertFalse(report['complete'])
        self.assertTrue(all(s['mean_ndcg_at_3'] is None for s in report['summary']))

    def test_live_transport_cannot_be_installed_in_the_private_composition(self):
        from campaign_agent.bootstrap.contextual_evaluation import create_contextual_evaluation
        self.run_batch()
        saved = evaluation.read_json(self.root / 'run' / 'report.json')['cases'][0]
        with evaluation.open_case(self.root / 'run' / saved['case_id'], saved, AuthoredRankingTransport(),
                                  attach=False, key=False) as (runtime, _, foreground, _, _):
            foreground.completion_transport = lambda *_a, **_k: (_ for _ in ()).throw(AssertionError('Live'))
            with self.assertRaisesRegex(ValueError, 'live_execution_not_installed'):
                create_contextual_evaluation(runtime, foreground, validate_code=evaluation.validate_code)

    def test_missing_or_malformed_outbound_counters_cannot_erase_blocked_attempts(self):
        identity = evaluation.source_state() | {'dirty': False}
        def attempted(response):
            try:
                socket.create_connection(('example.invalid', 443))
            except Exception:
                pass
            return response
        transport = AuthoredRankingTransport(response_filter=attempted)
        with patch.object(evaluation, 'source_state', return_value=identity), \
             patch.object(evaluation, 'IMPORTED_SOURCE', identity):
            plan = evaluation.make_plan(cases=['YTMR142-001'])
            report = self.run_batch(transport, plan=plan)
            self.assertEqual(report['outbound_attempts']['external_transport_calls'], 1)
            self.assertFalse(report['certified'])
            path = self.root / 'run' / 'report.json'
            original = evaluation.read_json(path)
            zero = {'external_transport_calls': 0, 'effect_provider_calls': 0}
            missing = object()
            variants = [missing, None, {}, {'external_transport_calls': 0}, {'effect_provider_calls': 0},
                        zero | {'external_transport_calls': -1}, zero | {'external_transport_calls': False},
                        zero | {'effect_provider_calls': 0.0}, zero | {'effect_provider_calls': '0'},
                        zero | {'unsupported_channel': 0}]
            with patch.object(AuthoredRankingTransport, '__call__', side_effect=AssertionError('Inspection cannot infer')):
                for counters in variants:
                    changed = deepcopy(original)
                    if counters is missing:
                        changed.pop('outbound_attempts')
                    else:
                        changed['outbound_attempts'] = counters
                    path.write_text(json.dumps(changed))
                    with self.subTest(counters='missing' if counters is missing else counters):
                        observed = evaluation.inspect_sample(self.root / 'run')
                        self.assertFalse(observed['complete'])
                        self.assertFalse(observed['certified'])
                        self.assertTrue(all(s['mean_ndcg_at_3'] is None for s in observed['summary']))
            self.assertEqual(len(transport.requests), 1)

    def test_single_answered_case_requires_a_validated_and_graded_ranking(self):
        identity = evaluation.source_state() | {'dirty': False}
        with patch.object(evaluation, 'source_state', return_value=identity), \
             patch.object(evaluation, 'IMPORTED_SOURCE', identity):
            plan = evaluation.make_plan(cases=['YTMR142-001'])
            report = self.run_batch(plan=plan)
            self.assertTrue(report['certified'])
            saved = evaluation.read_json(self.root / 'run' / 'report.json')['cases'][0]
            path = self.root / 'run' / saved['case_id'] / 'authored.sqlite3'
            with closing(sqlite3.connect(path)) as db, db:
                original = json.loads(db.execute('SELECT result FROM agent_steps WHERE run_id=?',
                                                 (saved['run_id'],)).fetchone()[0])
            variants = [original | {'ranking': None}, {k: v for k, v in original.items() if k != 'ranking'}]
            with patch.object(AuthoredRankingTransport, '__call__', side_effect=AssertionError('Inspection cannot infer')):
                for result in variants:
                    with closing(sqlite3.connect(path)) as db, db:
                        db.execute('UPDATE agent_steps SET result=? WHERE run_id=?',
                                   (json.dumps(result), saved['run_id']))
                    with self.subTest(ranking='null' if 'ranking' in result else 'missing'):
                        observed = evaluation.inspect_sample(self.root / 'run')
                        self.assertIsNone(observed['cases'][0]['relevance'])
                        self.assertFalse(observed['complete'])
                        self.assertFalse(observed['certified'])
                        self.assertTrue(all(s['mean_ndcg_at_3'] is None for s in observed['summary']))


if __name__ == '__main__':
    unittest.main()
